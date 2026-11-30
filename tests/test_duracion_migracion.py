import pytest
from sqlalchemy import MetaData, create_engine, inspect, text
from sqlalchemy.exc import IntegrityError

from test_mclean_migracion_pg import CHAIN, _upgrade, isolated_connection


def _check_upgrade(conn, monkeypatch):
    if conn.dialect.name == 'postgresql':
        for revision in (*CHAIN, 'a82d51f4c930', 'b395c7281e4a', 'c6d8e9f102ab'):
            _upgrade(revision, conn, monkeypatch)
    else:
        from app.database import Base
        metadata = MetaData()
        for table in Base.metadata.sorted_tables:
            table.to_metadata(metadata)
        daily = metadata.tables['partes_diarios']
        daily.constraints.remove(next(c for c in daily.constraints if c.name == 'ck_partes_duracion_total_min'))
        daily._columns.remove(daily.c.duracion_total_min)
        metadata.create_all(conn)
    conn.execute(text("INSERT INTO users (id,username,hashed_password) VALUES (1,'duration_migration','synthetic')"))
    conn.execute(text("""INSERT INTO partes_diarios
        (id,atleta_id,fecha,sueno_calidad,fatiga,dolor_muscular,estres,animo,horas_sueno,entreno_hoy)
        VALUES (1,1,'2026-11-23',10,9,8,7,6,8,true)"""))
    conn.execute(text("""INSERT INTO partes_diarios
        (id,atleta_id,fecha,version_cuestionario,mclean_sueno,mclean_fatiga,mclean_dolor_muscular,mclean_estres,mclean_animo,horas_sueno,entreno_hoy,rpe_diario)
        VALUES (2,1,'2026-11-24','mclean_1_5',1,2,3,4,5,8,true,6)"""))
    conn.execute(text("""INSERT INTO sesiones_entrenamiento
        (id,parte_diaria_id,orden,tipo_entrenamiento,duracion_min,rpe,carga_sesion,tipo_duracion)
        VALUES (1,1,1,'fuerza',45,4,999,'no_especificada'),(2,2,1,'fuerza',20,5,777,'trabajo_principal')"""))
    before = [dict(r) for r in conn.execute(text('SELECT * FROM partes_diarios ORDER BY id')).mappings()]
    sessions = conn.execute(text('SELECT * FROM sesiones_entrenamiento ORDER BY id')).all()
    migration = _upgrade('d7e9f103bc24', conn, monkeypatch)
    assert migration.down_revision == 'c6d8e9f102ab'
    for old, new in zip(before, conn.execute(text('SELECT * FROM partes_diarios ORDER BY id')).mappings(), strict=True):
        assert new['duracion_total_min'] is None
        assert all(new[k] == v for k, v in old.items())
    assert sessions == conn.execute(text('SELECT * FROM sesiones_entrenamiento ORDER BY id')).all()
    assert not any(c['name'].startswith('carga') for c in inspect(conn).get_columns('partes_diarios'))
    for value in (1, 1440, None):
        conn.execute(text('UPDATE partes_diarios SET duracion_total_min=:v WHERE id=2'), {'v': value})
    for value in (0, -1, 1441):
        with pytest.raises(IntegrityError):
            with conn.begin_nested():
                conn.execute(text('UPDATE partes_diarios SET duracion_total_min=:v WHERE id=2'), {'v': value})
    with pytest.raises(RuntimeError, match='Downgrade bloqueado'):
        migration.downgrade()


def test_duracion_migracion_sqlite(monkeypatch):
    engine = create_engine('sqlite://')
    try:
        with engine.begin() as conn:
            _check_upgrade(conn, monkeypatch)
    finally:
        engine.dispose()


@pytest.mark.pg
def test_duracion_migracion_pg(isolated_connection, monkeypatch):
    _check_upgrade(isolated_connection, monkeypatch)
