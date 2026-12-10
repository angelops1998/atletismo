"""Oráculos de ATL-QA-01 sobre un escenario sintético en SQLite en memoria."""

import os
import re
from datetime import date, timedelta
from decimal import Decimal
from secrets import token_hex
from unittest.mock import patch

DIA = date(2026, 12, 10)
INICIO = DIA - timedelta(days=2)
PERIODO = DIA.replace(day=1)
PROVISORIA = "qa-provisoria-sintetica"
NUEVA = "qa-clave-nueva-sintetica"


def cargar_escenario(db):
    """Carga el mismo conjunto sintético para el oráculo y el ensayo PG."""
    from app.auth import hash_password
    from app.models import (
        Asistencia, EntrenamientoPrincipal, Marca, Pago, ParteDiaria,
        ParteSemanal, SesionEntrenamiento, User,
    )

    clave = hash_password(PROVISORIA)
    docente = User(username="qa_docente", role="profesor", hashed_password=clave)
    ana = User(username="qa_ana", role="atleta", hashed_password=clave,
               fecha_alta=INICIO, cuota_mensual=150, cobro_desde=PERIODO,
               debe_cambiar_password=True)
    leo = User(username="qa_leo", role="atleta", hashed_password=clave,
               fecha_alta=INICIO, cuota_mensual=100, cobro_desde=date(2027, 1, 1))
    sol = User(username="qa_sol", role="atleta", hashed_password=clave)
    baja = User(username="qa_baja", role="atleta", hashed_password=clave, is_active=False)
    db.add_all([docente, ana, leo, sol, baja])
    db.flush()

    mclean = dict(version_cuestionario="mclean_1_5", mclean_sueno=4,
                  mclean_fatiga=3, mclean_dolor_muscular=4, mclean_estres=3, mclean_animo=5)
    historico = dict(sueno_calidad=7, fatiga=6, dolor_muscular=8, estres=4, animo=8)
    medido = ParteDiaria(atleta_id=ana.id, fecha=DIA, entreno_hoy=True,
                        horas_sueno=Decimal("7.8"), rpe_diario=5, duracion_total_min=60,
                        tipo_entrenamiento_diario="aerobico", hay_molestia=True,
                        molestia_zona=["rodillas"], molestia_dolor=2, **mclean)
    medido.entrenamiento_principal = EntrenamientoPrincipal(
        estructura_tipo="aerobico", series=2, repeticiones_por_serie=3, distancia_m=200,
        descanso_micro_min_s=30, descanso_micro_max_s=40, descanso_macro_min_s=60,
        descanso_macro_max_s=90, tiempo_rep_min_s=50, tiempo_rep_max_s=55,
    )
    previo = ParteDiaria(atleta_id=ana.id, fecha=INICIO, entreno_hoy=True,
                        horas_sueno=Decimal("7.0"), **historico)
    previo.sesiones.append(SesionEntrenamiento(
        orden=1, tipo_entrenamiento="fuerza", duracion_min=30, rpe=4,
        carga_sesion=999, tipo_duracion="no_especificada",
    ))
    db.add_all([
        medido, previo,
        ParteDiaria(atleta_id=leo.id, fecha=DIA - timedelta(days=1), entreno_hoy=False,
                    horas_sueno=Decimal("7.6"), **mclean),
        ParteDiaria(atleta_id=sol.id, fecha=DIA, entreno_hoy=True,
                    horas_sueno=Decimal("7.2"), **historico),
        ParteSemanal(atleta_id=ana.id, semana=INICIO - timedelta(days=1), sueno_calidad=5,
                     dolor_muscular=4, estres=3, animo=2),
        Asistencia(atleta_id=ana.id, fecha=DIA, estado="presente", nota="Asistencia sintética"),
        Pago(atleta_id=ana.id, periodo=PERIODO, fecha_pago=DIA, monto=50),
        Pago(atleta_id=baja.id, periodo=PERIODO, fecha_pago=DIA, monto=30),
        Marca(atleta_id=ana.id, prueba="100m", fecha=INICIO, valor=Decimal("20")),
        Marca(atleta_id=ana.id, prueba="100m", fecha=DIA, valor=Decimal("19")),
        Marca(atleta_id=ana.id, prueba="largo", fecha=INICIO, valor=Decimal("5")),
        Marca(atleta_id=ana.id, prueba="largo", fecha=DIA, valor=Decimal("5.5")),
    ])
    db.commit()
    return docente, ana, leo, sol, baja


def comprobar_indicadores(db, ana, atletas):
    from app.models import Marca
    from app.services import cobranza, evolucion_atleta, resumen_marcas, seguimiento_diario

    reportes = seguimiento_diario.reportes_del_periodo(db, INICIO, DIA, [a.id for a in atletas])
    with patch.object(seguimiento_diario, "hoy", return_value=DIA):
        grupo = seguimiento_diario.resumen_reportes(reportes, atletas, INICIO, DIA)
    # Dos altas conocidas por tres días, con dos partes de Ana y uno de Leo.
    assert (grupo["cobertura_registrados"], grupo["atletas_dia_posibles"]) == (3, 6)
    assert grupo["cobertura_pct"] == 50.0 and grupo["atletas_sin_denominador"] == 1
    assert grupo["promedios_mclean"]["suma"] == 19.0
    assert grupo["promedios"]["horas_sueno"] == 7.4
    assert grupo["cargas"]["registrada"] == 300
    assert grupo["cargas"]["total_periodo"] is None
    assert grupo["sesiones"]["por_tipo"]["no_especificada"]["carga"] == 999

    individual = evolucion_atleta.resumen(db, ana.id, DIA, dias=3, atleta=ana)
    assert (individual["mclean_promedio"], individual["sueno_promedio"]) == (19.0, Decimal("7.4"))
    assert [fila["carga"] for fila in individual["historial"]] == [None, 300]
    marcas = db.query(Marca).filter_by(atleta_id=ana.id).all()
    assert {m["clave"]: m["progreso"] for m in resumen_marcas.por_prueba(marcas)} == {
        "100m": 5.0, "largo": 10.0,
    }

    # Contrato M07 vigente: 50 de 150 cubre el período y se cobran 30 de la baja.
    cuenta = cobranza.estado_cuenta(db, ana, DIA)
    assert cuenta["estado"] == "al_dia" and cuenta["deuda"] == 0
    club = cobranza.resumen_club(db, DIA)
    assert (club["cobrado_mes"], club["esperado_mes"], club["pendiente_mes"]) == (80, 250, 170)


def token_csrf(cliente, ruta):
    html = cliente.get(ruta).text
    campo = re.search(r'name="csrf_token" value="([^"]+)"', html)
    assert campo is not None, ruta
    return campo.group(1)


def login(cliente, usuario):
    return cliente.post("/auth/login", data={
        "identificador": usuario, "password": PROVISORIA,
        "csrf_token": token_csrf(cliente, "/auth/login"),
    })


def comprobar_sesiones(app, ana, leo, docente, baja):
    from fastapi.testclient import TestClient

    def cliente():
        return TestClient(app, base_url="https://qa.invalid", follow_redirects=False)

    with cliente() as atleta, cliente() as sesion_anterior:
        assert atleta.post("/auth/login").status_code == 403
        respuesta = login(atleta, ana.username)
        assert respuesta.status_code == 302
        cookie = respuesta.headers["set-cookie"]
        assert all(flag in cookie for flag in ("HttpOnly", "Secure", "SameSite=lax"))
        assert login(sesion_anterior, ana.username).status_code == 302
        assert atleta.get("/inicio").headers["location"] == "/cuenta?cambiar=1"
        respuesta = atleta.post("/cuenta", data={
            "actual": PROVISORIA, "nueva": NUEVA, "repetir": NUEVA,
            "csrf_token": token_csrf(atleta, "/cuenta"),
        })
        assert respuesta.headers["location"] == "/inicio?password=1"
        assert sesion_anterior.get("/inicio").headers["location"].startswith("/auth/login")
        inicio = atleta.get("/inicio")
        assert inicio.status_code == 200 and inicio.headers["cache-control"] == "private, no-store"
        for ruta in ("/panel", "/estadisticas", "/atletas", f"/atletas/{leo.id}", "/pagos"):
            assert atleta.get(ruta).status_code == 403, ruta
        assert atleta.post("/auth/logout").status_code == 403
        assert atleta.post("/auth/logout", data={"csrf_token": token_csrf(atleta, "/cuenta")}).status_code == 302
        assert atleta.cookies.get("access_token") is None
        assert atleta.get("/inicio").headers["location"].startswith("/auth/login")

    with cliente() as profesor, cliente() as inactivo:
        assert login(inactivo, baja.username).status_code == 401
        assert login(profesor, docente.username).status_code == 302
        ficha = profesor.get(f"/atletas/{leo.id}")
        assert ficha.status_code == 200 and ficha.headers["cache-control"] == "private, no-store"


def main():
    if not __debug__:
        raise SystemExit("Ejecuta el oráculo con las aserciones activas.")
    os.environ.update(DATABASE_URL="sqlite://", SECRET_KEY=token_hex(32),
                      HTTPS_ONLY="true", ALGORITHM="HS256", ACCESS_TOKEN_EXPIRE_MINUTES="86400")
    from sqlalchemy import create_engine, event
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool
    from app.database import Base, get_db
    from app.main import app

    motor = create_engine("sqlite://", poolclass=StaticPool, connect_args={"check_same_thread": False})
    try:
        Base.metadata.create_all(motor)
        sesiones = sessionmaker(motor, expire_on_commit=False)

        def sesion_http():
            with sesiones() as db:
                yield db

        with sesiones() as db:
            docente, ana, leo, sol, baja = cargar_escenario(db)
            consultas = []

            def registrar(_conn, _cursor, sql, _parametros, _contexto, _varias):
                consultas.append(sql.lower())

            event.listen(motor, "before_cursor_execute", registrar)
            app.dependency_overrides[get_db] = sesion_http
            try:
                comprobar_indicadores(db, ana, [ana, leo, sol])
                comprobar_sesiones(app, ana, leo, docente, baja)
                assert consultas and all("partes_semanales" not in sql for sql in consultas)
            finally:
                app.dependency_overrides.pop(get_db, None)
                event.remove(motor, "before_cursor_execute", registrar)
    finally:
        motor.dispose()
    print("ORACULO_Y_FLUJOS_OK")


if __name__ == "__main__":
    main()
