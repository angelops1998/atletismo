import pytest
from sqlalchemy import MetaData, create_engine, text
from sqlalchemy.exc import IntegrityError

from test_mclean_migracion_pg import CHAIN, _upgrade, isolated_connection


def _check_upgrade(conn, monkeypatch):
    if conn.dialect.name == 'postgresql':
        for revision in (*CHAIN, "a82d51f4c930", "b395c7281e4a"):
            _upgrade(revision, conn, monkeypatch)
    else:
        # Earlier migrations contain PostgreSQL-specific ALTER statements.
        from app.database import Base
        metadata = MetaData()
        for table in Base.metadata.sorted_tables:
            table.to_metadata(metadata)
        daily = metadata.tables['partes_diarios']
        daily.constraints.remove(next(c for c in daily.constraints if c.name == 'ck_partes_rpe_diario'))
        daily._columns.remove(daily.c.rpe_diario)
        metadata.create_all(conn)
    conn.execute(text("INSERT INTO users (id,username,hashed_password) VALUES (1,'rpe_migration','x')"))
    conn.execute(text("""INSERT INTO partes_diarios
        (id,atleta_id,fecha,sueno_calidad,fatiga,dolor_muscular,estres,animo,horas_sueno,entreno_hoy)
        VALUES (1,1,'2026-11-23',10,9,8,7,6,8,true)"""))
    conn.execute(text("""INSERT INTO partes_diarios
        (id,atleta_id,fecha,version_cuestionario,mclean_sueno,mclean_fatiga,mclean_dolor_muscular,mclean_estres,mclean_animo,horas_sueno,entreno_hoy)
        VALUES (2,1,'2026-11-24','mclean_1_5',1,2,3,4,5,8,true)"""))
    conn.execute(text("""INSERT INTO sesiones_entrenamiento
        (id,parte_diaria_id,orden,tipo_entrenamiento,duracion_min,rpe,carga_sesion)
        VALUES (1,1,1,'fuerza',45,4,999)"""))
    before = [dict(r) for r in conn.execute(text("SELECT * FROM partes_diarios ORDER BY id")).mappings()]
    sessions = conn.execute(text("SELECT * FROM sesiones_entrenamiento")).all()
    migration = _upgrade("c6d8e9f102ab", conn, monkeypatch)
    for old, new in zip(before, conn.execute(text("SELECT * FROM partes_diarios ORDER BY id")).mappings(), strict=True):
        assert new['rpe_diario'] is None
        assert all(new[k] == v for k, v in old.items())
    assert sessions == conn.execute(text("SELECT * FROM sesiones_entrenamiento")).all()
    for value in range(1, 11):
        conn.execute(text("UPDATE partes_diarios SET rpe_diario=:v WHERE id=2"), {'v': value})
    for value in (0, 11, -1):
        with pytest.raises(IntegrityError):
            with conn.begin_nested():
                conn.execute(text("UPDATE partes_diarios SET rpe_diario=:v WHERE id=2"), {'v': value})
    conn.execute(text("UPDATE partes_diarios SET rpe_diario=NULL WHERE id=2"))
    with pytest.raises(RuntimeError, match="Downgrade bloqueado"):
        migration.downgrade()


def test_rpe_migration_sqlite(monkeypatch):
    engine = create_engine('sqlite://')
    try:
        with engine.begin() as conn:
            _check_upgrade(conn, monkeypatch)
    finally:
        engine.dispose()


@pytest.mark.pg
def test_rpe_migration_postgresql(isolated_connection, monkeypatch):
    _check_upgrade(isolated_connection, monkeypatch)
