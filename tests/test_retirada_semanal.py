"""Regresiones ATL-IMP-07: retirada operativa semanal, aislamiento histórico y correcciones."""
from datetime import date, datetime, timedelta
from decimal import Decimal
import importlib
import pytest
from sqlalchemy import event, text
from sqlalchemy.orm import Session

from app import tiempo
from app.database import Base
from app.models.parte import ParteSemanal
from app.models.parte_diaria import ParteDiaria
from app.services import carga_interna, evolucion_atleta, parte_diaria as pd_svc, pruebas, rpe, seguimiento_diario
from app.templates_config import templates
from conftest import formulario_parte, crear_usuario, entrar
from test_mclean_migracion_pg import isolated_connection  # noqa: F401


@pytest.fixture(params=["sqlite", pytest.param("postgres", marks=pytest.mark.pg)])
def db(request):
    if request.param == "sqlite":
        yield request.getfixturevalue("db")
        return
    conn = request.getfixturevalue("isolated_connection")
    Base.metadata.create_all(conn)
    with Session(bind=conn, join_transaction_mode="create_savepoint") as session:
        yield session


def test_modulos_y_utilidades_semanales_obsoletos_retirados(client, db):
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("app.services.bienestar")
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("app.services.alertas")

    assert "semana" not in templates.env.filters
    assert "color_bienestar" not in templates.env.globals
    assert len(rpe.RPE_ESCALA) == 10
    assert [n for n, _txt, _cls in rpe.RPE_ESCALA] == list(range(1, 11))
    assert len(rpe.RPE_FRANJAS) == 5

    atleta = crear_usuario(db, username="rpe_indep")
    entrar(client, atleta)
    resp = client.get("/parte")
    assert resp.status_code == 200
    assert "Muy vigoroso · máximo" in resp.text
    assert "Algo duro" in resp.text


def test_precision_texto_y_metadatos_corrigen_decimales():
    assert pruebas.precision_texto("100m") == "0.01 s"
    assert pruebas.precision_texto("1500m") == "0.01 s"
    assert pruebas.precision_texto("largo") == "0.01 m"
    assert pruebas.precision_texto("bala") == "0.01 m"
    assert pruebas.precision_texto("21kmarcha") == "1 s (h:mm:ss)"
    assert pruebas.precision_texto("decatlon") == "1 pt (entero)"
    assert pruebas.precision_texto("inexistente") == ""

    meta = pruebas.metadatos()
    assert meta["100m"]["precision"] == "0.01 s"
    assert meta["largo"]["precision"] == "0.01 m"
    assert meta["21kmarcha"]["precision"] == "1 s (h:mm:ss)"
    assert meta["decatlon"]["precision"] == "1 pt (entero)"


def test_formulario_historico_normaliza_zonas_multiples_y_mayusculas(client, db):
    atleta = crear_usuario(db, username="hist_zonas")
    hoy = tiempo.hoy()
    db.add(ParteDiaria(
        atleta_id=atleta.id,
        fecha=hoy,
        version_cuestionario="historico_1_10",
        sueno_calidad=7,
        fatiga=4,
        dolor_muscular=3,
        estres=4,
        animo=8,
        horas_sueno=Decimal("7.5"),
        entreno_hoy=False,
    ))
    db.commit()
    entrar(client, atleta)

    get_resp = client.get("/parte")
    assert get_resp.status_code == 200
    tok = get_resp.text.split('name="edit_state_token" value="')[1].split('"')[0]

    # Coma con espacios y mayúsculas se normaliza al guardar
    post_csv = client.post("/parte", data={
        **formulario_parte(client),
        "edit_state_token": tok,
        "sueno_calidad": "7", "fatiga": "4", "dolor_muscular": "3", "estres": "4", "animo": "8",
        "horas_sueno": "7.5", "entreno_hoy": "no",
        "hay_molestia": "si",
        "molestia_zona": " Rodillas , PANTORRILLAS ",
        "molestia_dolor": "5",
        "afecta_entrenamiento": "1",
        "sintomas_enfermedad": "no",
    }, follow_redirects=False)
    assert post_csv.status_code == 302
    db.expire_all()
    parte = db.query(ParteDiaria).one()
    assert parte.molestia_zona == ["pantorrillas", "rodillas"]

    # Campos repetidos + error 422 preservan todas las zonas enviadas
    tok2 = client.get("/parte").text.split('name="edit_state_token" value="')[1].split('"')[0]
    bad = client.post("/parte", data={
        **formulario_parte(client),
        "edit_state_token": tok2,
        "sueno_calidad": "7", "fatiga": "4", "dolor_muscular": "3", "estres": "4", "animo": "abc",
        "horas_sueno": "7.5", "entreno_hoy": "no",
        "hay_molestia": "si",
        "molestia_zona": ["cuello", "otro"],
        "molestia_zona_otra": "trapecio",
        "molestia_dolor": "4",
        "afecta_entrenamiento": "1",
        "sintomas_enfermedad": "no",
    }, follow_redirects=False)
    assert bad.status_code == 422
    assert 'value="cuello, otro"' in bad.text

    # Envío válido con campos repetidos en formulario histórico
    ok = client.post("/parte", data={
        **formulario_parte(client),
        "edit_state_token": tok2,
        "sueno_calidad": "7", "fatiga": "4", "dolor_muscular": "3", "estres": "4", "animo": "8",
        "horas_sueno": "7.5", "entreno_hoy": "no",
        "hay_molestia": "si",
        "molestia_zona": ["cuello", "otro"],
        "molestia_zona_otra": "trapecio",
        "molestia_dolor": "4",
        "afecta_entrenamiento": "1",
        "sintomas_enfermedad": "no",
    }, follow_redirects=False)
    assert ok.status_code == 302
    db.expire_all()
    parte = db.query(ParteDiaria).one()
    assert parte.molestia_zona == ["cuello", "otro"]
    assert parte.molestia_zona_otra == "trapecio"


def test_aislamiento_e_integridad_del_historial_semanal(client, db, monkeypatch):
    # Fecha fija (jueves) para que hoy-2..hoy pertenezcan siempre a la misma semana lunes-domingo
    # y el test no dependa del día de la semana del calendario real.
    monkeypatch.setattr(tiempo, "ahora", lambda: datetime(2026, 12, 10, 12, 0, tzinfo=tiempo.TZ))
    hoy = tiempo.hoy()
    lunes = tiempo.lunes_de(hoy)
    profe = crear_usuario(db, username="profe_iso7", role="profesor")
    a1 = crear_usuario(db, username="atleta_iso1", full_name="Ana Aislada", fecha_alta=hoy - timedelta(days=10))
    a2 = crear_usuario(db, username="atleta_iso2", full_name="Luis Aislado", fecha_alta=hoy - timedelta(days=10))

    hist_sem = ParteSemanal(
        id=910,
        atleta_id=a1.id,
        semana=lunes,
        sueno_calidad=1,
        fatiga=2,
        dolor_muscular=1,
        estres=1,
        animo=1,
        horas_sueno=Decimal("4.0"),
        comidas_dia=2,
        alimentacion_calidad=1,
        hidratacion_litros=Decimal("1.0"),
        come_antes_entrenar=False,
        suplementos="magnesio_hist",
        peso_kg=Decimal("64.50"),
        sesiones=3,
        minutos_totales=120,
        rpe=9,
        molestias=True,
        molestia_zona="rodillas",
        molestia_dolor=8,
        comentarios="HISTORIAL_SEMANAL_INTOCAMOS",
    )
    db.add(hist_sem)
    db.add(ParteDiaria(
        atleta_id=a1.id, fecha=hoy - timedelta(days=2),
        version_cuestionario="mclean_1_5",
        mclean_sueno=4, mclean_fatiga=4, mclean_dolor_muscular=5, mclean_estres=4, mclean_animo=5,
        horas_sueno=Decimal("8.0"), entreno_hoy=True, rpe_diario=6, duracion_total_min=50,
        tipo_entrenamiento_diario="velocidad",
    ))
    db.add(ParteDiaria(
        atleta_id=a1.id, fecha=hoy - timedelta(days=1),
        version_cuestionario="mclean_1_5",
        mclean_sueno=4, mclean_fatiga=3, mclean_dolor_muscular=4, mclean_estres=4, mclean_animo=4,
        horas_sueno=Decimal("7.5"), entreno_hoy=False,
    ))
    db.add(ParteDiaria(
        atleta_id=a1.id, fecha=hoy,
        version_cuestionario="historico_1_10",
        sueno_calidad=8, fatiga=4, dolor_muscular=3, estres=4, animo=8,
        horas_sueno=Decimal("7.0"), entreno_hoy=True, rpe_diario=5, duracion_total_min=40,
    ))
    db.add(ParteDiaria(
        atleta_id=a2.id, fecha=hoy,
        version_cuestionario="mclean_1_5",
        mclean_sueno=5, mclean_fatiga=4, mclean_dolor_muscular=5, mclean_estres=5, mclean_animo=5,
        horas_sueno=Decimal("8.5"), entreno_hoy=True, rpe_diario=7, duracion_total_min=60,
        tipo_entrenamiento_diario="aerobico",
    ))
    db.commit()

    sql_ejecutado = []

    def registrar_sql(_conn, _cursor, statement, _parameters, _context, _executemany):
        sql_ejecutado.append(statement)

    motor = db.get_bind().engine
    event.listen(motor, "before_cursor_execute", registrar_sql)
    try:
        # Flujos de atleta (lectura y navegación retroactiva)
        entrar(client, a1)
        for ruta in ("/inicio", "/mis-datos?dias=7", "/cuenta", "/parte", f"/parte?fecha={hoy - timedelta(days=1)}"):
            r = client.get(ruta)
            assert r.status_code == 200
            assert "HISTORIAL_SEMANAL_INTOCAMOS" not in r.text
            assert "magnesio_hist" not in r.text

        # Flujos de profesor
        entrar(client, profe)
        for ruta in ("/panel", "/estadisticas", "/atletas", f"/atletas/{a1.id}", "/asistencia", "/marcas", "/pagos"):
            r = client.get(ruta)
            assert r.status_code == 200
            assert "HISTORIAL_SEMANAL_INTOCAMOS" not in r.text
            assert "magnesio_hist" not in r.text

        # Indicadores diarios y agregaciones semanales desde partes diarios intactos
        desde = hoy - timedelta(days=6)
        evo1 = evolucion_atleta.resumen(db, a1.id, hoy, dias=7)
        assert evo1["mclean_promedio"] == 20.5
        assert evo1["sueno_promedio"] == Decimal("7.5")
        assert [f["carga"] for f in evo1["historial"]] == [300, 0, 200]

        reps = seguimiento_diario.reportes_del_periodo(db, desde, hoy, [a1.id, a2.id])
        est = seguimiento_diario.resumen_reportes(reps, [a1, a2], desde, hoy)
        assert est["cobertura_pct"] == 28.6
        assert est["total_reportes"] == 4
        assert est["cargas"]["registrada"] == 920
        assert est["rpe_diario_promedio"] == 6.0

        agg = pd_svc.aggregate_week_reported(db, a1.id, lunes)
        assert agg.dias_reportados == 3
        assert agg.dias_con_entreno == 2
        assert agg.carga_semanal is None
    finally:
        event.remove(motor, "before_cursor_execute", registrar_sql)

    assert len(sql_ejecutado) > 0
    consultas_semanales = [s for s in sql_ejecutado if "partes_semanales" in s.lower()]
    assert consultas_semanales == []

    # La semana previa (lunes 2026-11-30) queda vacía sin importar el día real del calendario
    agg_previa = pd_svc.aggregate_week_reported(db, a1.id, date(2026, 11, 30))
    assert agg_previa.dias_reportados == 0
    assert agg_previa.dias_con_entreno == 0
    assert agg_previa.carga_semanal is None

    # La tabla y fila histórica semanal permanecen idénticas en la base
    assert "partes_semanales" in Base.metadata.tables
    fila = db.query(ParteSemanal).filter_by(id=910).one()
    assert (fila.atleta_id, fila.semana, fila.sueno_calidad, fila.fatiga,
            fila.dolor_muscular, fila.estres, fila.animo) == (a1.id, lunes, 1, 2, 1, 1, 1)
    assert (fila.horas_sueno, fila.comidas_dia, fila.alimentacion_calidad,
            fila.hidratacion_litros, fila.come_antes_entrenar, fila.suplementos,
            fila.peso_kg, fila.sesiones, fila.minutos_totales, fila.rpe,
            fila.molestias, fila.molestia_zona, fila.molestia_dolor,
            fila.comentarios) == (
        Decimal("4.0"), 2, 1, Decimal("1.0"), False, "magnesio_hist",
        Decimal("64.50"), 3, 120, 9, True, "rodillas", 8, "HISTORIAL_SEMANAL_INTOCAMOS",
    )
    assert fila.enviado is not None
    # Relación con users conservada
    owner_id = db.execute(text("SELECT atleta_id FROM partes_semanales WHERE id = 910")).scalar_one()
    assert owner_id == a1.id


@pytest.mark.pg
def test_pg_cadena_alembic_completa_conserva_historial_semanal(isolated_connection, monkeypatch):
    """Ensaya upgrade desde revisión inicial hasta head en PG 16 conservando partes_semanales."""
    from contextlib import nullcontext
    from pathlib import Path
    from alembic import command
    from alembic.config import Config
    import sqlalchemy

    conn = isolated_connection
    assert conn.execute(text("SHOW server_version_num")).scalar_one().startswith("16")

    class BoundEngine:
        def connect(self):
            return nullcontext(conn)

    monkeypatch.setattr(sqlalchemy, "engine_from_config", lambda *args, **kwargs: BoundEngine())
    root = Path(__file__).resolve().parents[1]
    config = Config(str(root / "alembic.ini"))
    config.set_main_option("script_location", str(root / "alembic"))

    # Revisión inicial: crea users, partes_semanales, marcas, asistencias, pagos
    command.upgrade(config, "d61e48816ec5")
    assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "d61e48816ec5"

    conn.execute(text("INSERT INTO users (id, username, hashed_password, role) VALUES (77, 'hist_pg', 'x', 'atleta')"))
    conn.execute(text("""
        INSERT INTO partes_semanales (
            id, atleta_id, semana, sueno_calidad, fatiga, dolor_muscular, estres, animo,
            horas_sueno, comidas_dia, alimentacion_calidad, hidratacion_litros,
            come_antes_entrenar, suplementos, peso_kg, sesiones, minutos_totales, rpe,
            molestias, molestia_zona, molestia_dolor, comentarios
        ) VALUES (
            501, 77, '2026-08-03', 4, 3, 5, 4, 4,
            7.5, 4, 4, 2.2,
            true, 'creatina', 67.45, 5, 310, 7,
            true, 'tobillo', 4, 'registro_semanal_alembic'
        )
    """))
    antes = dict(conn.execute(text("SELECT * FROM partes_semanales WHERE id = 501")).mappings().one())

    # Migrar cadena completa hasta head
    command.upgrade(config, "head")
    assert conn.execute(text("SELECT version_num FROM alembic_version")).scalar_one() == "d7e9f103bc24"

    despues = dict(conn.execute(text("SELECT * FROM partes_semanales WHERE id = 501")).mappings().one())
    assert despues == antes
    assert conn.execute(text("SELECT count(*) FROM partes_diarios")).scalar_one() == 0

