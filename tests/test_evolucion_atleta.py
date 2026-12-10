"""Regresiones del flujo diario con bases sintéticas aisladas."""
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app import tiempo
from app.database import Base
from app.models.parte_diaria import ParteDiaria
from conftest import con_csrf, crear_parte, crear_usuario, entrar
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


def diario(db, atleta, fecha, *, historico=False, entreno=True, rpe=6, minutos=60, **campos):
    if historico:
        bienestar = dict(version_cuestionario="historico_1_10", sueno_calidad=9,
                         fatiga=8, dolor_muscular=7, estres=6, animo=5)
    else:
        bienestar = dict(version_cuestionario="mclean_1_5", mclean_sueno=4,
                         mclean_fatiga=3, mclean_dolor_muscular=5, mclean_estres=4, mclean_animo=4)
    db.add(ParteDiaria(atleta_id=atleta.id, fecha=fecha, **bienestar,
                       entreno_hoy=entreno, rpe_diario=rpe, duracion_total_min=minutos,
                       **({"horas_sueno": 7.5} | campos)))
    db.commit()


@pytest.mark.parametrize(("semanal", "parte_diario"), [(False, False), (True, False), (False, True), (True, True)])
def test_estado_de_hoy_y_navegacion(client, db, semanal, parte_diario):
    athlete = crear_usuario(db)
    if semanal:
        crear_parte(db, athlete.id, tiempo.lunes_actual(), comentarios="SOLO_SEMANAL")
    if parte_diario:
        diario(db, athlete, tiempo.hoy())
    entrar(client, athlete)

    for path in ("/inicio?parte=1", "/mis-datos", "/cuenta"):
        respuesta = client.get(path)
        assert respuesta.status_code == 200
        assert respuesta.context["parte_pendiente"] is not parte_diario
        assert "SOLO_SEMANAL" not in respuesta.text
        assert "parte?semana" not in respuesta.text
        assert "esta semana quedó guardado" not in respuesta.text
    assert ("No hay partes diarios en este período" in client.get("/mis-datos").text) is not parte_diario
    assert client.get("/parte").status_code == 200

    csrf = con_csrf(client, "/cuenta")
    error = client.post("/cuenta", data={"csrf_token": csrf, "actual": "incorrecta"})
    assert error.status_code == 422
    assert error.context["parte_pendiente"] is not parte_diario


def test_periodos_escalas_carga_y_fechas_reales(client, db):
    athlete = crear_usuario(db)
    hoy = tiempo.hoy()
    diario(db, athlete, hoy - timedelta(days=8))
    diario(db, athlete, hoy - timedelta(days=40))
    diario(db, athlete, hoy - timedelta(days=5), historico=True, minutos=None)
    diario(db, athlete, hoy - timedelta(days=3), entreno=False, rpe=None, minutos=None, horas_sueno=0)
    diario(db, athlete, hoy - timedelta(days=2), rpe=None, hay_molestia=True, molestia_zona=["rodillas"])
    diario(db, athlete, hoy)
    entrar(client, athlete)

    resp = client.get("/mis-datos?dias=7")
    assert resp.status_code == 200
    periodo = resp.context["periodo"]
    assert periodo["mclean_promedio"] == 20
    assert periodo["sueno_promedio"] == Decimal("5.6")
    assert periodo["entrenaron"] == 3
    assert periodo["con_molestia"] == 1
    assert [fila["carga"] for fila in periodo["historial"]] == [None, 0, None, 360]
    assert "Diario histórico · escala 1–10" in resp.text
    assert "McLean · 20/25" in resp.text
    assert "0 UA" in resp.text and "No calculada" in resp.text and "rodillas" in resp.text
    assert "0.0 h" in resp.text
    puntos = periodo["graficos"]["carga"]["puntos"]
    assert [p and p["valor"] for p in puntos] == [None, None, None, 0, None, None, 360]
    assert puntos[3]["fecha"] == hoy - timedelta(days=3)
    assert puntos[3]["x"] == (puntos[6]["x"] + 8) / 2
    assert periodo["graficos"]["carga"]["segmentos"] == []
    assert periodo["graficos"]["mclean"]["puntos"][1] is None

    for qs, esperados in (("", 5), ("?dias=30", 5), ("?dias=90", 6)):
        assert len(client.get("/mis-datos" + qs).context["periodo"]["historial"]) == esperados
    assert client.get("/mis-datos?dias=15").status_code == 422


def test_medianoche_local_y_aislamiento_entre_atletas(client, db, monkeypatch):
    justo_antes = datetime(2026, 12, 10, 3, 59, tzinfo=UTC)
    ahora_utc = justo_antes
    monkeypatch.setattr(tiempo, "ahora", lambda: ahora_utc.astimezone(tiempo.TZ))
    atleta = crear_usuario(db)
    otro = crear_usuario(db, username="otro_" + uuid4().hex[:8])
    fecha_anterior = tiempo.hoy()
    diario(db, atleta, fecha_anterior, molestia_zona=["rodillas"], hay_molestia=True)
    diario(db, otro, fecha_anterior + timedelta(days=1), molestia_zona=["hombro"], hay_molestia=True)
    entrar(client, atleta)

    assert fecha_anterior.isoformat() == "2026-12-09"
    for path in ("/inicio", "/mis-datos", "/cuenta"):
        assert not client.get(path).context["parte_pendiente"]
    ahora_utc += timedelta(minutes=1)
    assert tiempo.hoy().isoformat() == "2026-12-10"
    for path in ("/inicio", "/mis-datos", "/cuenta"):
        assert client.get(path).context["parte_pendiente"]
    historial = client.get("/mis-datos?atleta_id=" + str(otro.id)).context["periodo"]["historial"]
    assert [fila["parte"].atleta_id for fila in historial] == [atleta.id]
    assert client.get("/parte?fecha=2026-12-09").context["parte"].atleta_id == atleta.id
    assert client.get("/parte").context["parte"] is None
