import re

import pytest

from app.models import ParteDiaria, SesionEntrenamiento
from conftest import crear_usuario, entrar
from test_formulario_mclean import data, token


@pytest.mark.parametrize("rpe", range(1, 11))
def test_crear_rpe_sin_sesiones(client, db, rpe):
    entrar(client, crear_usuario(db, username="rpe"))
    page = client.get("/parte")
    escala = re.search(r'<div class="escala escala-10 escala-rpe">.*?</div>', page.text, re.S).group()
    assert f'name="rpe_diario" value="{rpe}"' in escala
    assert 'checked' not in escala and 'data-requerido-condicional' in escala
    assert client.post("/parte", data=data(client, rpe_diario=str(rpe)), follow_redirects=False).status_code == 302
    p = db.query(ParteDiaria).one()
    assert p.rpe_diario == rpe and not p.sesiones


@pytest.mark.parametrize("rpe", ["", "0", "11", "-1", "1.5", "abc", "NaN", "Infinity", "-Infinity", "true"])
def test_rpe_invalido_preserva_token_y_datos(client, db, rpe):
    entrar(client, crear_usuario(db, username="rpe_invalid"))
    assert client.post("/parte", data=data(client), follow_redirects=False).status_code == 302
    old_token = token(client)
    response = client.post("/parte", data=data(client, rpe_diario=rpe, edit_state_token=old_token), follow_redirects=False)
    assert response.status_code == 422
    assert f'name="edit_state_token" value="{old_token}"' in response.text
    db.expire_all()
    assert db.query(ParteDiaria).one().rpe_diario == 6


def test_editar_descanso_y_sesiones_conservadas(client, db):
    entrar(client, crear_usuario(db, username="rpe_edit"))
    assert client.post("/parte", data=data(client), follow_redirects=False).status_code == 302
    p = db.query(ParteDiaria).one()
    p.sesiones.append(SesionEntrenamiento(orden=1, tipo_entrenamiento="fuerza", duracion_min=30,
                                        rpe=4, carga_sesion=999, tipo_duracion="no_especificada"))
    db.commit()
    sid = p.sesiones[0].id
    assert client.post("/parte", data=data(client, rpe_diario="10", edit_state_token=token(client)), follow_redirects=False).status_code == 302
    db.refresh(p)
    assert p.rpe_diario == 10
    assert client.post("/parte", data=data(client, entreno_hoy="no", rpe_diario="manipulado", edit_state_token=token(client)), follow_redirects=False).status_code == 302
    db.refresh(p)
    assert p.rpe_diario is None and not p.entreno_hoy
    session = db.query(SesionEntrenamiento).one()
    assert (session.id, session.rpe, session.carga_sesion, session.duracion_min, session.tipo_duracion) == (sid, 4, 999, 30, "no_especificada")


def test_mclean_anterior_null_exige_rpe_al_editar_y_vistas(client, db):
    athlete = crear_usuario(db, username="rpe_old")
    teacher = crear_usuario(db, username="rpe_teacher", role="profesor")
    entrar(client, athlete)
    assert client.post("/parte", data=data(client), follow_redirects=False).status_code == 302
    p = db.query(ParteDiaria).one()
    p.rpe_diario = None
    db.commit()
    assert "RPE diario: No registrado" in client.get("/parte").text
    assert client.post("/parte", data=data(client, rpe_diario="", edit_state_token=token(client)), follow_redirects=False).status_code == 422
    entrar(client, teacher)
    assert "RPE diario: No registrado" in client.get(f"/atletas/{athlete.id}").text
    stats = client.get("/estadisticas").text
    assert "RPE diario (1–10)" in stats and "1 entrenamientos sin RPE registrado" in stats
    db.refresh(p)
    assert p.rpe_diario is None
    entrar(client, athlete)
    assert client.post("/parte", data=data(client, rpe_diario="7", edit_state_token=token(client)), follow_redirects=False).status_code == 302
    entrar(client, teacher)
    assert "RPE diario: 7" in client.get(f"/atletas/{athlete.id}").text
    assert "7.0 · promedio de 1 partes con RPE" in client.get("/estadisticas").text


def test_rpe_cambio_simultaneo_y_revision_explicita(client, db):
    entrar(client, crear_usuario(db, username="rpe_conflict"))
    assert client.post("/parte", data=data(client), follow_redirects=False).status_code == 302
    stale = token(client)
    p = db.query(ParteDiaria).one()
    p.rpe_diario = 9
    db.commit()
    draft = data(client, rpe_diario="2", edit_state_token=stale)
    conflict = client.post("/parte", data=draft, follow_redirects=False)
    assert conflict.status_code == 409 and '>9</div>' in conflict.text
    review = re.search(r'name="review_token" value="([^"]+)"', conflict.text).group(1)
    draft['review_token'] = review
    assert client.post("/parte", data=draft, follow_redirects=False).status_code == 409
    draft['confirmar_revision'] = 'si'
    p.rpe_diario = 8
    db.commit()
    assert client.post("/parte", data=draft, follow_redirects=False).status_code == 409
    db.refresh(p)
    assert p.rpe_diario == 8
    current = client.post("/parte", data=draft, follow_redirects=False)
    draft['review_token'] = re.search(r'name="review_token" value="([^"]+)"', current.text).group(1)
    assert client.post("/parte", data=draft, follow_redirects=False).status_code == 302
    db.refresh(p)
    assert p.rpe_diario == 2


def test_crear_descanso_sin_rpe_y_alta_invalida(client, db):
    entrar(client, crear_usuario(db, username="rpe_rest"))
    draft = data(client, rpe_diario="11")
    assert client.post("/parte", data=draft, follow_redirects=False).status_code == 422
    assert db.query(ParteDiaria).count() == 0
    draft.update(entreno_hoy="no")
    draft.pop('rpe_diario')
    assert client.post("/parte", data=draft, follow_redirects=False).status_code == 302
    assert db.query(ParteDiaria).one().rpe_diario is None


def test_rpe_csrf(client, db):
    entrar(client, crear_usuario(db, username="rpe_csrf"))
    draft = data(client)
    draft.pop('csrf_token')
    assert client.post("/parte", data=draft, follow_redirects=False).status_code == 403
    assert db.query(ParteDiaria).count() == 0
