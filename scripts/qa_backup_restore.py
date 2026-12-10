"""Ensayo reproducible de pg_dump y pg_restore con datos sintéticos en PG 16."""

import os
import re
import subprocess
import sys
import time
from secrets import token_hex

from sqlalchemy import MetaData, create_engine, inspect, select, text
from sqlalchemy.orm import Session

from scripts.demo_db_identity import DatabaseIdentityError, validate_before_write
from scripts.qa_oracle_check import cargar_escenario

ORIGEN = "atletismo_demo"
DESTINO = "atletismo_qa_restaurada"
ARCHIVO = "/tmp/atl-qa-sintetico.dump"


def docker(*argumentos, env=None, capture=False):
    return subprocess.run(
        ["docker", *argumentos], check=True, env=env,
        stdout=subprocess.PIPE if capture else None, text=True, timeout=120,
    ).stdout


def iniciar_contenedor():
    if any(os.getenv(var) for var in ("DOCKER_HOST", "DOCKER_CONTEXT", "PGHOSTADDR", "PGSERVICE")):
        raise SystemExit("Quita las anulaciones de destino de Docker y libpq antes del ensayo.")
    endpoint = docker("context", "inspect", "--format", "{{.Endpoints.docker.Host}}", capture=True).strip()
    if endpoint not in ("npipe:////./pipe/dockerDesktopLinuxEngine", "unix:///var/run/docker.sock"):
        raise SystemExit("El ensayo requiere un motor Docker local.")
    clave = token_hex(24)
    cid = docker(
        "run", "--pull", "never", "--rm", "-d", "--tmpfs", "/var/lib/postgresql/data",
        "--publish", "127.0.0.1::5432", "--label", "atletismo.purpose=qa-backup-sintetico",
        "--env", "POSTGRES_PASSWORD", "--env", f"POSTGRES_DB={ORIGEN}", "postgres:16",
        env={**os.environ, "POSTGRES_PASSWORD": clave}, capture=True,
    ).strip()
    if not re.fullmatch(r"[0-9a-f]{64}", cid):
        raise RuntimeError("Docker no devolvió el ID del contenedor efímero.")
    return cid, clave


def inventario(conn):
    metadata = MetaData()
    metadata.reflect(bind=conn, schema="public")
    tablas = {t.name: t for t in metadata.tables.values()}
    nombres = set(tablas)
    from app.database import Base

    assert nombres == set(Base.metadata.tables) | {"alembic_version"}, nombres
    inspector = inspect(conn)
    resultado = {}
    for nombre, tabla in sorted(tablas.items()):
        filas = conn.execute(select(tabla).order_by(*tabla.primary_key.columns)).all()
        assert filas, f"Escenario sin filas en {nombre}"
        resultado[nombre] = {
            "columnas": [(c.name, str(c.type), c.nullable, str(c.server_default.arg) if c.server_default else None)
                         for c in tabla.columns],
            "clave primaria": inspector.get_pk_constraint(nombre, schema="public"),
            "claves foráneas": sorted(inspector.get_foreign_keys(nombre, schema="public"), key=lambda c: c["name"]),
            "unicidad": sorted(inspector.get_unique_constraints(nombre, schema="public"), key=lambda c: c["name"]),
            # pg_restore puede mover el cast de un array de literales a cada
            # literal. El inventario compara nombres y validación, y la suite
            # PostgreSQL comprueba las restricciones de datos por separado.
            "restricciones": conn.execute(text("""
                SELECT c.conname, c.convalidated
                FROM pg_catalog.pg_constraint c
                JOIN pg_catalog.pg_class t ON t.oid = c.conrelid
                JOIN pg_catalog.pg_namespace n ON n.oid = t.relnamespace
                WHERE n.nspname = 'public' AND t.relname = :tabla AND c.contype = 'c'
                ORDER BY c.conname
            """), {"tabla": nombre}).all(),
            "índices": sorted(inspector.get_indexes(nombre, schema="public"), key=lambda c: c["name"]),
            "filas": filas,
        }
    return resultado


def secuencias(conn):
    catalogo = conn.execute(text("""
        SELECT table_name, column_name, pg_get_serial_sequence(
            format('%I.%I', table_schema, table_name), column_name
        ) AS secuencia
        FROM information_schema.columns
        WHERE table_schema = 'public' AND column_name = 'id'
        ORDER BY table_name
    """))
    estados = {}
    quote = conn.dialect.identifier_preparer.quote_identifier
    for tabla, columna, secuencia in catalogo:
        assert secuencia == f"public.{tabla}_id_seq", tabla
        nombre_sql = f'public.{quote(tabla + "_id_seq")}'
        ultimo, usada = conn.exec_driver_sql(f"SELECT last_value, is_called FROM {nombre_sql}").one()
        maximo = conn.exec_driver_sql(f"SELECT max({quote(columna)}) FROM public.{quote(tabla)}").scalar_one()
        estados[secuencia] = (ultimo, usada, maximo)
    return estados


def ensayar(cid, clave):
    for _ in range(30):
        listo = subprocess.run(
            ["docker", "exec", cid, "pg_isready", "-q", "-h", "127.0.0.1", "-U", "postgres", "-d", ORIGEN],
            timeout=10,
        )
        if listo.returncode == 0:
            break
        time.sleep(0.5)
    else:
        raise RuntimeError("No inició PostgreSQL en el contenedor efímero.")

    publicado = docker("port", cid, "5432/tcp", capture=True).strip()
    puerto = re.fullmatch(r"127\.0\.0\.1:(\d+)", publicado)
    if puerto is None:
        raise RuntimeError("PostgreSQL de ensayo requiere un puerto publicado exclusivamente en loopback.")
    local = f"postgresql://postgres:{clave}@127.0.0.1:{puerto[1]}"
    os.environ.update(DATABASE_URL=f"{local}/{ORIGEN}", SECRET_KEY=token_hex(32))
    from app.database import engine as origen, verificar_revision_esquema

    subprocess.run([sys.executable, "-m", "alembic", "upgrade", "head"], check=True, timeout=120)
    with Session(origen) as db:
        cargar_escenario(db)
        # Una base con nombre y motor correctos sigue bloqueada sin la marca.
        try:
            validate_before_write(db, os.environ["DATABASE_URL"])
        except DatabaseIdentityError as exc:
            assert "marca de base demo descartable" in str(exc)
        else:
            raise AssertionError("Se aceptó una base sin marca")
        db.execute(text("COMMENT ON DATABASE atletismo_demo IS 'atletismo:demo-descartable:v1'"))
        validate_before_write(db, os.environ["DATABASE_URL"])
        db.commit()

    docker("exec", cid, "createdb", "-U", "postgres", "--template=template0", DESTINO)
    docker("exec", cid, "pg_dump", "-U", "postgres", "-Fc", "--file", ARCHIVO, ORIGEN)
    docker("exec", cid, "pg_restore", "--list", ARCHIVO, capture=True)
    docker("exec", cid, "pg_restore", "-U", "postgres", "--single-transaction", "--exit-on-error",
           "--no-owner", "--no-acl", "-d", DESTINO, ARCHIVO)

    destino = create_engine(f"{local}/{DESTINO}")
    try:
        verificar_revision_esquema(origen)
        verificar_revision_esquema(destino)
        with origen.connect() as antes, destino.connect() as despues:
            original, restaurado = inventario(antes), inventario(despues)
            for tabla, datos in original.items():
                for tipo, valor in datos.items():
                    assert valor == restaurado[tabla][tipo], f"Diferencia en {tipo} de {tabla}"
            estados = secuencias(antes)
            assert estados == secuencias(despues)
            assert len(estados) == len(original) - 1  # Alembic lleva clave de texto.
            for secuencia, (ultimo, usada, maximo) in estados.items():
                siguiente = despues.execute(text("SELECT nextval(:sec)"), {"sec": secuencia}).scalar_one()
                assert usada and siguiente == ultimo + 1 and siguiente > maximo, secuencia
    finally:
        destino.dispose()
        origen.dispose()
    return len(original), len(estados)


def main():
    if not __debug__:
        raise SystemExit("Ejecuta el ensayo con las aserciones activas.")
    cid, clave = iniciar_contenedor()
    try:
        tablas, total_secuencias = ensayar(cid, clave)
    finally:
        docker("stop", "--time", "3", cid, capture=True)
    print(f"RESPALDO_Y_RESTAURACION_PG16_OK ({tablas} tablas, {total_secuencias} secuencias)")


if __name__ == "__main__":
    main()
