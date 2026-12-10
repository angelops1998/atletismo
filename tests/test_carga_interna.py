from datetime import date, timedelta
import re

import pytest

from app.models import ParteDiaria, SesionEntrenamiento
from app.services import parte_diaria as svc, seguimiento_diario as seguimiento
from app.services.carga_interna import resumen_carga
from conftest import crear_usuario, entrar
from test_formulario_mclean import data, token


@pytest.mark.parametrize('duracion', ['1', '1440'])
def test_limites_y_carga_servidor(client, db, duracion):
    entrar(client, crear_usuario(db, username='duracion_limites'))
    response = client.post('/parte', data=data(client, rpe_diario='10', duracion_total_min=duracion, carga_diaria='999999'), follow_redirects=False)
    assert response.status_code == 302
    p = db.query(ParteDiaria).one()
    assert p.duracion_total_min == int(duracion)
    assert svc.carga_diaria(p) == int(duracion) * 10 and not p.sesiones


@pytest.mark.parametrize('duracion', ['', '0', '-1', '1441', '1.5', 'NaN', 'Infinity', 'abc'])
def test_duracion_invalida_y_token_original(client, db, duracion):
    entrar(client, crear_usuario(db, username='duracion_invalid'))
    assert client.post('/parte', data=data(client, duracion_total_min=duracion), follow_redirects=False).status_code == 422
    assert db.query(ParteDiaria).count() == 0
    assert client.post('/parte', data=data(client), follow_redirects=False).status_code == 302
    original = token(client)
    response = client.post('/parte', data=data(client, duracion_total_min=duracion, edit_state_token=original), follow_redirects=False)
    assert response.status_code == 422
    assert f'name="edit_state_token" value="{original}"' in response.text
    db.expire_all()
    assert db.query(ParteDiaria).one().duracion_total_min == 60


def test_edicion_descanso_sin_js_y_preservacion(client, db):
    entrar(client, crear_usuario(db, username='duracion_editar'))
    assert client.post('/parte', data=data(client), follow_redirects=False).status_code == 302
    p = db.query(ParteDiaria).one()
    p.sesiones.append(SesionEntrenamiento(orden=1, tipo_entrenamiento='fuerza', duracion_min=30,
        rpe=4, carga_sesion=999, tipo_duracion='trabajo_principal'))
    db.commit()
    sid = p.sesiones[0].id
    assert client.post('/parte', data=data(client, rpe_diario='8', duracion_total_min='30', edit_state_token=token(client)), follow_redirects=False).status_code == 302
    db.refresh(p)
    assert svc.carga_diaria(p) == 240
    html = client.get('/parte').text
    assert '<noscript>' in html and 'vuelta a la calma' in html
    for campo in ('tipo_entrenamiento_diario', 'rpe_diario', 'duracion_total_min'):
        control = re.search(r'<(?:input|select)[^>]*name="' + campo + r'"[^>]*>', html).group()
        assert ' required' not in control and 'disabled' not in control
    assert client.post('/parte', data=data(client, entreno_hoy='no', rpe_diario='manipulado',
        duracion_total_min='manipulado', tipo_entrenamiento_diario='manipulado', edit_state_token=token(client)), follow_redirects=False).status_code == 302
    db.refresh(p)
    assert (p.rpe_diario, p.duracion_total_min, p.tipo_entrenamiento_diario) == (None, None, None)
    assert svc.carga_diaria(p) == 0
    s = db.query(SesionEntrenamiento).one()
    assert (s.id, s.rpe, s.duracion_min, s.carga_sesion, s.tipo_duracion) == (sid, 4, 30, 999, 'trabajo_principal')


def test_historico_sin_duracion_no_calculado_y_vistas_independientes(client, db):
    athlete = crear_usuario(db, username='duracion_old')
    teacher = crear_usuario(db, username='duracion_teacher', role='profesor')
    entrar(client, athlete)
    assert client.post('/parte', data=data(client), follow_redirects=False).status_code == 302
    p = db.query(ParteDiaria).one()
    p.duracion_total_min = None
    p.sesiones.append(SesionEntrenamiento(orden=1, tipo_entrenamiento='fuerza', duracion_min=30,
        rpe=4, carga_sesion=999, tipo_duracion='no_especificada'))
    db.commit()
    assert svc.carga_diaria(p) is None
    assert client.post('/parte', data=data(client, duracion_total_min='', edit_state_token=token(client)), follow_redirects=False).status_code == 422
    entrar(client, teacher)
    assert 'Carga diaria (UA): No calculada' in client.get(f'/atletas/{athlete.id}').text
    assert 'No calculada' in client.get('/estadisticas').text
    entrar(client, athlete)
    assert client.post('/parte', data=data(client, rpe_diario='8', duracion_total_min='30', edit_state_token=token(client)), follow_redirects=False).status_code == 302
    entrar(client, teacher)
    ficha = client.get(f'/atletas/{athlete.id}').text
    assert 'RPE diario: 8' in ficha and 'Duración total registrada: 30 min' in ficha
    assert 'Carga diaria (UA): 240' in ficha and 'RPE 4/10' in ficha and 'carga almacenada 999' in ficha
    stats = client.get('/estadisticas').text
    assert 'Evolución de la carga diaria (UA)' in stats and 'Carga semanal acumulada' in stats
    assert 'Incompleta' in stats and 'RPE promedio 4.0' in stats and '<td>240</td>' in stats


def test_duracion_invalida_token_previo_y_409(client, db):
    entrar(client, crear_usuario(db, username='duracion_conflict'))
    assert client.post('/parte', data=data(client), follow_redirects=False).status_code == 302
    original = token(client)
    p = db.query(ParteDiaria).one()
    p.duracion_total_min = 90
    db.commit()
    response = client.post('/parte', data=data(client, duracion_total_min='30', edit_state_token=original), follow_redirects=False)
    assert response.status_code == 409 and '>90</div>' in response.text
    db.refresh(p)
    assert p.duracion_total_min == 90


def test_semana_completa_incompleta_y_sin_doble_conteo(db):
    athlete = crear_usuario(db, username='semana_carga')
    lunes = date(2026, 11, 23)
    rows = [ParteDiaria(atleta_id=athlete.id, fecha=lunes + timedelta(days=i),
        sueno_calidad=5, fatiga=5, dolor_muscular=5, estres=5, animo=5, horas_sueno=8,
        entreno_hoy=i < 2, rpe_diario=5 if i < 2 else None, duracion_total_min=60 if i < 2 else None)
        for i in range(7)]
    rows[0].sesiones.append(SesionEntrenamiento(orden=1, tipo_entrenamiento='fuerza',
        duracion_min=20, rpe=4, carga_sesion=999, tipo_duracion='no_especificada'))
    db.add_all(rows)
    db.commit()
    assert svc.aggregate_week_reported(db, athlete.id, lunes).carga_semanal == 600
    individual = seguimiento.resumen_diario_atleta(db, athlete.id)
    group = seguimiento.resumen_reportes(rows, [athlete], lunes, lunes + timedelta(days=6))
    assert individual['cargas']['semanas'][0]['total'] == group['cargas']['semanas'][0]['total'] == 600
    rows[1].duracion_total_min = None
    db.commit()
    assert svc.aggregate_week_reported(db, athlete.id, lunes).carga_semanal is None
    assert seguimiento.resumen_diario_atleta(db, athlete.id)['cargas']['semanas'][0]['total'] is None
    db.delete(rows[1])
    db.commit()
    assert svc.aggregate_week_reported(db, athlete.id, lunes).carga_semanal is None
    assert seguimiento.resumen_diario_atleta(db, athlete.id)['cargas']['serie'][:3] == [300, None, 0]


def test_agregado_no_publica_suma_parcial_ni_semana_recortada():
    lunes = date(2026, 11, 23)
    rows = [dict(atleta_id=1, fecha=lunes + timedelta(days=i), entreno_hoy=False,
                 rpe_diario=None, duracion_total_min=None) for i in range(7)]
    assert resumen_carga(rows, [1, 2], lunes, lunes + timedelta(days=6))['semanas'][0]['total'] is None
    assert resumen_carga(rows, [1, 2], lunes, lunes + timedelta(days=6))['serie'] == [None] * 7
    assert resumen_carga(rows[:3], [1], lunes, lunes + timedelta(days=2))['semanas'][0]['total'] is None
    assert resumen_carga(rows, [1], lunes, lunes + timedelta(days=6))['semanas'][0]['total'] == 0


def test_desglose_semanal_limita_el_intervalo_inclusivo_sin_perder_metrica_diaria():
    inicio = date.min
    fin = inicio + timedelta(days=365)
    assert len(resumen_carga([], [1], inicio, fin)['semanas']) == 53
    mayor = resumen_carga([], [1], inicio, fin + timedelta(days=1))
    assert mayor['semanas_omitidas'] and mayor['semanas'] == []

    fechas = [inicio, date.max]
    registros = [dict(atleta_id=1, fecha=fecha, entreno_hoy=True,
                      rpe_diario=5, duracion_total_min=60) for fecha in fechas]
    extremo = resumen_carga(registros, [1], inicio, date.max)
    assert extremo['semanas_omitidas'] and extremo['semanas'] == []
    assert extremo['registrada'] == 600 and extremo['serie'] == [300, None, 300]


def test_ficha_con_historial_extremo_conserva_paginacion_detalle_y_filtros(client, db):
    atleta = crear_usuario(db, username='historial_extremo')
    docente = crear_usuario(db, username='docente_extremo', role='profesor')
    bienestar = dict(sueno_calidad=5, fatiga=5, dolor_muscular=5, estres=5, animo=5, horas_sueno=8)
    antiguo = ParteDiaria(atleta_id=atleta.id, fecha=date.min, entreno_hoy=False,
                          comentarios='Comentario de la fecha extrema', **bienestar)
    reciente = date(2026, 12, 1)
    db.add(antiguo)
    db.add_all(ParteDiaria(atleta_id=atleta.id, fecha=reciente - timedelta(days=dias),
                          entreno_hoy=False, **bienestar) for dias in range(20))
    db.commit()
    entrar(client, docente)
    ficha = f'/atletas/{atleta.id}'

    respuesta = client.get(ficha)
    assert respuesta.status_code == 200
    assert 'Elegí un período de hasta 366 días' in respuesta.text
    assert '21 partes · página 1 de 2' in respuesta.text
    segunda = client.get(f'{ficha}?pagina=2&detalle={antiguo.id}')
    assert segunda.status_code == 200
    assert 'Comentario de la fecha extrema' in segunda.text
    filtrada = client.get(f'{ficha}?desde=0001-01-01&hasta=0001-01-07')
    assert filtrada.status_code == 200
    assert 'Elegí un período de hasta 366 días' not in filtrada.text
    assert '1 partes · página 1 de 1' in filtrada.text
