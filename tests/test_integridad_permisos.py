"""Regresiones de integridad con datos sintéticos en SQLite y PostgreSQL."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient

from app import tiempo
from app.auth import create_access_token, huella_password
from app.database import get_db
from app.main import app
from app.models import Asistencia, ParteDiaria, User
from conftest import con_csrf, crear_usuario, entrar
from test_evolucion_atleta import db, diario  # noqa: F401
from test_formulario_mclean import data, token
from test_mclean_migracion_pg import isolated_connection  # noqa: F401
from test_parte_diaria_concurrency_pg import _create_user, pg_engine, pg_session_factory, tracked  # noqa: F401


def test_asistencia_valida_todo_antes_de_aplicar(client, db):
    dia = tiempo.hoy()
    profesor = crear_usuario(db, username="docente_asistencia", role="profesor")
    atleta = crear_usuario(db, username="primero")
    otro = crear_usuario(db, username="segundo")
    prealta = crear_usuario(db, username="prealta", fecha_alta=dia + timedelta(days=1))
    entrar(client, profesor)
    base = {"csrf_token": con_csrf(client, "/asistencia"), "fecha": str(dia)}
    llave, segunda = f"estado_{atleta.id}", f"estado_{otro.id}"
    assert client.post("/asistencia", data={**base, llave: "presente"}, follow_redirects=False).status_code == 302

    casos = [
        {**base, "fecha": "incorrecta", llave: ""},
        {**base, "fecha": [str(dia), str(dia)], llave: ""},
        {**base, "fecha": str(dia + timedelta(days=1)), llave: ""},
        {**base, llave: ["", "presente"]},
        {**base, llave: "", segunda: "inventado"},
        {**base, llave: "", f"estado_{prealta.id}": "ausente"},
    ]
    for invalido in casos:
        assert client.post("/asistencia", data=invalido, follow_redirects=False).status_code == 422
        assert [(a.atleta_id, a.estado) for a in db.query(Asistencia).all()] == [(atleta.id, "presente")]
    assert client.post("/asistencia", data={**base, llave: "", segunda: "justificado"},
                       follow_redirects=False).status_code == 302
    assert [(a.atleta_id, a.estado) for a in db.query(Asistencia).all()] == [(otro.id, "justificado")]


def test_validacion_diaria_conserva_parte_y_decimas(client, db):
    atleta = crear_usuario(db)
    entrar(client, atleta)
    assert client.post("/parte", data=data(client, horas_sueno="7.3"), follow_redirects=False).status_code == 302
    parte = db.query(ParteDiaria).one()
    for invalido in (
        {"horas_sueno": "7.31"}, {"entreno_hoy": "inválido"}, {"mclean_animo": "6"},
        {"rpe_diario": "11"}, {"duracion_total_min": "1441"},
        {"hay_molestia": "si", "molestia_zona": "otro", "molestia_zona_otra": ""},
        {"sintomas_enfermedad": "si", "detalle_sintomas": "x" * 1001},
    ):
        respuesta = client.post("/parte", data=data(client, **invalido, edit_state_token=token(client)),
                                 follow_redirects=False)
        assert respuesta.status_code == 422
        db.refresh(parte)
        assert parte.horas_sueno == Decimal("7.3")
        assert parte.entreno_hoy and parte.rpe_diario == 6 and parte.duracion_total_min == 60


def test_fechas_y_limites_no_ocultan_observaciones(client, db):
    hoy = tiempo.hoy()
    profe = crear_usuario(db, username="docente_estados", role="profesor")
    futuro = crear_usuario(db, username="inscrito", fecha_alta=hoy + timedelta(days=1))
    desconocido = crear_usuario(db, username="sin_alta")
    actual = crear_usuario(db, username="aplicable", fecha_alta=hoy - timedelta(days=1))
    baja = crear_usuario(db, username="baja_actual", is_active=False)
    diario(db, baja, hoy - timedelta(days=1))
    entrar(client, profe)
    assert client.get("/panel").context["sin_cargar_alta_desconocida"] == 1
    assert [a.id for a in client.get("/panel").context["sin_cargar"]] == [actual.id]
    filas = client.get("/atletas?estado=todos").context["filas"]
    assert {f["atleta"].id: f["estado_diario"] for f in filas} == {
        futuro.id: "pre_alta", desconocido.id: "alta_desconocida", actual.id: "pendiente", baja.id: "baja",
    }
    assert client.get(f"/atletas/{baja.id}").context["total_reportes_diarios"] == 1
    assert client.get("/panel?fecha=9999-12-31").status_code == 422
    assert client.get("/estadisticas?desde=2000-01-01&hasta=2001-02-01").status_code == 422
    assert client.get("/estadisticas?atleta_id=" + "9" * 50).status_code == 422
    assert client.get(f"/atletas/{baja.id}?pagina=" + "9" * 50).status_code == 422
    assert client.get("/atletas?q=" + "x" * 8193).status_code == 414
    entrar(client, futuro)
    assert client.get("/parte").status_code == 403
    assert client.get("/inicio").context["parte_pendiente"] is False


def test_matriz_docente_aislamiento_y_cache(client, db):
    profe = crear_usuario(db, username="docente_privado", role="profesor")
    atleta = crear_usuario(db, username="propio")
    otro = crear_usuario(db, username="otro")
    diario(db, otro, tiempo.hoy(), comentarios="COMENTARIO_SINTETICO")
    ficha = f"/atletas/{otro.id}"
    lectores = ["/panel", "/estadisticas", "/atletas", "/atletas/nuevo", ficha, ficha + "/editar",
                "/asistencia", "/marcas", "/pagos"]
    escritores = ["/atletas/nuevo", ficha + "/editar", ficha + "/password", ficha + "/estado",
                 "/asistencia", "/marcas", "/marcas/1/borrar", "/pagos", "/pagos/1/borrar"]
    entrar(client, atleta)
    csrf = con_csrf(client, "/cuenta")
    for ruta in lectores:
        r = client.get(ruta, follow_redirects=False)
        assert r.status_code == 403 and "COMENTARIO_SINTETICO" not in r.text
    for ruta in escritores:
        assert client.post(ruta, data={"csrf_token": csrf, "atleta_id": otro.id}, follow_redirects=False).status_code == 403
    assert "COMENTARIO_SINTETICO" not in client.get(f"/mis-datos?atleta_id={otro.id}").text
    entrar(client, profe)
    for ruta in lectores:
        r = client.get(ruta)
        assert r.status_code == 200 and "no-store" in r.headers["cache-control"]
    for ruta in escritores:
        assert client.post(ruta, data={"csrf_token": "inválido"}, follow_redirects=False).status_code == 403
    assert db.query(ParteDiaria).count() == 1 and otro.is_active


@pytest.mark.pg
def test_postgres_asistencia_concurrente_actualiza_una_sola_fila(pg_engine, pg_session_factory, tracked):
    Asistencia.__table__.create(pg_engine, checkfirst=True)
    docente_id = _create_user(pg_session_factory, "docente_concurrente", tracked)
    atleta_id = _create_user(pg_session_factory, "atleta_concurrente", tracked)
    with pg_session_factory() as db:
        docente = db.get(User, docente_id)
        docente.role = "profesor"
        db.commit()
        sesion = create_access_token({"sub": docente.username, "pv": huella_password(docente.hashed_password)})

    def sesion_db():
        with pg_session_factory() as db:
            yield db

    barrera = Barrier(2)
    fecha = tiempo.hoy()

    def escribir(estado):
        with TestClient(app) as navegador:
            navegador.cookies.set("access_token", sesion)
            csrf = con_csrf(navegador, "/asistencia")
            barrera.wait(timeout=10)
            return navegador.post("/asistencia", follow_redirects=False, data={
                "csrf_token": csrf, "fecha": str(fecha), f"estado_{atleta_id}": estado,
            }).status_code

    app.dependency_overrides[get_db] = sesion_db
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            resultados = list(pool.map(escribir, ("presente", "justificado")))
    finally:
        app.dependency_overrides.pop(get_db, None)
    assert resultados == [302, 302]
    with pg_session_factory() as db:
        fila = db.query(Asistencia).filter_by(atleta_id=atleta_id, fecha=fecha).one()
        assert fila.estado in ("presente", "justificado")


def test_csrf_formato_y_cambio_de_sesion(client, db):
    atleta = crear_usuario(db)
    sesion = create_access_token(
        {"sub": atleta.username, "pv": huella_password(atleta.hashed_password)},
        expires_delta=timedelta(minutes=10),
    )
    csrf = con_csrf(client)
    client.cookies.set("access_token", sesion, domain="testserver.local")
    assert client.post("/cuenta", data={"csrf_token": [csrf, csrf]}).status_code == 403
    respuesta = client.post("/cuenta", files={
        "csrf_token": (None, csrf), "actual": (None, "claveprueba1"),
        "nueva": (None, "clave-sintetica-nueva"), "repetir": (None, "clave-sintetica-nueva"),
    }, follow_redirects=False)
    assert respuesta.status_code == 302
    assert sum(c.startswith("access_token=") for c in respuesta.headers.get_list("set-cookie")) == 1
    assert client.get("/cuenta", follow_redirects=False).status_code == 200


def test_servicio_no_escribe_para_titular_o_fecha_no_habilitados(db):
    from app.services.parte_diaria import save_daily_record

    hoy = tiempo.hoy()
    docente = crear_usuario(db, username="solo_docente", role="profesor")
    atleta = crear_usuario(db, username="alta_posterior", fecha_alta=hoy + timedelta(days=1))
    datos = {"sueno_calidad": 8, "horas_sueno": "7.3", "fatiga": 4,
             "dolor_muscular": 3, "estres": 4, "animo": 8, "entreno_hoy": False}
    for titular, fecha in ((docente, hoy), (atleta, hoy), (atleta, hoy + timedelta(days=1))):
        resultado = save_daily_record(db, atleta_id=titular.id, fecha=fecha, payload=datos)
        assert resultado.status == 422
    assert db.query(ParteDiaria).count() == 0
