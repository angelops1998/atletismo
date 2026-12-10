"""Contrato HTTP de selección, guardado y revisión de fechas en /parte."""
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import select

from app import tiempo
from app.models import ParteDiaria, SesionEntrenamiento
from conftest import crear_usuario, entrar
from test_formulario_mclean import _hidden, data
from test_parte import completo


def test_crear_y_editar_actualiza_indicadores_de_la_fecha(client, db):
    hoy = tiempo.hoy()
    dia = hoy - timedelta(days=3)
    atleta = crear_usuario(db, fecha_alta=hoy - timedelta(days=4))
    entrar(client, atleta)

    url = f"/parte?fecha={dia}"
    vacio = client.get(url)
    assert vacio.context["parte"] is None
    recientes = dict(vacio.context["fechas_recientes"])
    assert len(recientes) == 7 and recientes[dia] == "Pendiente"
    assert recientes[hoy - timedelta(days=5)] == "Anterior al alta"
    assert vacio.context["fecha_anterior"] == dia - timedelta(days=1)
    assert vacio.context["fecha_siguiente"] == dia + timedelta(days=1)
    assert client.get("/parte").context["fecha_siguiente"] is None
    assert client.get(f"/parte?fecha={atleta.fecha_alta}").context["fecha_anterior"] is None

    body = data(client, fecha=dia)
    sin_respuesta = dict(body)
    del sin_respuesta["entreno_hoy"]
    assert client.post("/parte", data=sin_respuesta).status_code == 422
    assert db.scalar(select(ParteDiaria)) is None

    creado = client.post("/parte", data=body)
    assert dict(creado.url.params) == {"fecha": dia.isoformat(), "ok": "1"}
    assert "guardado." in creado.text and dict(creado.context["fechas_recientes"])[dia] == "Registrado"
    registro = db.scalar(select(ParteDiaria))
    assert registro.fecha == dia and registro.version_cuestionario == "mclean_1_5"
    original = registro.enviado

    evolucion = client.get("/mis-datos")
    assert f'href="{url}"' in evolucion.text and "Editar parte del" in evolucion.text
    assert evolucion.context["periodo"]["graficos"]["carga"]["puntos"][-4]["valor"] == 360
    for pagina in ("/inicio", "/cuenta", "/mis-datos"):
        assert client.get(pagina).context["parte_pendiente"]

    edicion = data(client, fecha=dia, edit_state_token=_hidden(creado, "edit_state_token"),
                   rpe_diario="8", comentarios="registro corregido")
    guardado = client.post("/parte", data=edicion)
    assert guardado.status_code == 200 and guardado.context["fecha"] == dia
    assert guardado.context["parte"].comentarios == "registro corregido"
    db.refresh(registro)
    assert registro.enviado == original and registro.actualizado is not None
    assert db.scalars(select(ParteDiaria)).all() == [registro]
    evolucion = client.get("/mis-datos").context["periodo"]
    assert evolucion["graficos"]["carga"]["puntos"][-4]["valor"] == 480
    assert evolucion["graficos"]["carga"]["puntos"][-1] is None


def test_registro_sin_alta_conocida_y_sin_limite_de_antiguedad(client, db):
    atleta = crear_usuario(db)
    entrar(client, atleta)
    dia = date(1899, 12, 31)
    assert client.post("/parte", data=data(client, fecha=dia), follow_redirects=False).status_code == 302
    assert db.scalar(select(ParteDiaria)).fecha == dia
    assert atleta.fecha_alta is None
    assert client.get("/parte?fecha=0001-01-01").context["fecha_anterior"] is None


@pytest.mark.parametrize("fecha", ["", "20261209", "2026-2-09", "2026-02-30", "0000-01-01"])
def test_rechaza_fechas_de_calendario_invalidas(client, db, fecha):
    entrar(client, crear_usuario(db))
    assert client.get("/parte", params={"fecha": fecha}).status_code == 422
    body = {**data(client), "fecha": fecha}
    assert client.post("/parte", data=body).status_code == 422
    assert db.scalar(select(ParteDiaria)) is None


def test_revalida_los_limites_y_la_autorizacion_al_guardar(client, db):
    hoy = tiempo.hoy()
    dia = hoy - timedelta(days=2)
    atleta = crear_usuario(db, fecha_alta=dia)
    entrar(client, atleta)
    body = data(client, fecha=dia)
    assert client.get(f"/parte?fecha={hoy + timedelta(days=1)}").status_code == 422
    assert client.get(f"/parte?fecha={dia - timedelta(days=1)}").status_code == 403

    atleta.fecha_alta = dia + timedelta(days=1)
    db.commit()
    bloqueado = client.post("/parte", data=body)
    assert bloqueado.status_code == 403 and bloqueado.context["fecha"] == dia

    atleta.fecha_alta = dia
    atleta.is_active = False
    db.commit()
    assert client.post("/parte", data=body, follow_redirects=False).status_code == 403

    entrar(client, crear_usuario(db, username="profe", role="profesor"))
    assert client.post("/parte", data=body, follow_redirects=False).status_code == 403
    assert db.scalar(select(ParteDiaria)) is None


def test_contexto_no_se_puede_reusar_en_otra_fecha_o_atleta(client, db):
    dia = tiempo.hoy() - timedelta(days=2)
    otro_dia = dia - timedelta(days=1)
    atleta = crear_usuario(db)
    otro = crear_usuario(db, username="otro")
    entrar(client, atleta)
    alta = data(client, fecha=dia)
    for variantes, status in (
        ({"fecha": otro_dia.isoformat()}, 409),
        ({"fecha": [dia.isoformat(), otro_dia.isoformat()]}, 422),
        ({"contexto_formulario": ""}, 409),
        ({"contexto_formulario": alta["contexto_formulario"] + "é"}, 409),
    ):
        respuesta = client.post("/parte", data={**alta, **variantes})
        assert respuesta.status_code == status
        if variantes.get("contexto_formulario") is None:
            assert respuesta.context["fecha"] == dia
    assert client.get(f"/parte?fecha={dia}&fecha={otro_dia}").status_code == 422
    assert client.post(f"/parte?fecha={otro_dia}", data=alta).status_code == 409
    assert client.post("/parte", data=alta).status_code == 200

    edicion = data(client, fecha=dia, edit_state_token=_hidden(client.get(f"/parte?fecha={dia}"),
                   "edit_state_token"), comentarios="edición")
    assert client.post("/parte", data={**edicion, "fecha": otro_dia.isoformat()}).status_code == 409
    entrar(client, otro)
    assert client.get(f"/parte?fecha={dia}&atleta_id={atleta.id}").context["parte"] is None
    assert client.post("/parte", data=alta).status_code == 409
    assert client.post("/parte", data=edicion).status_code == 409
    registro = db.scalars(select(ParteDiaria)).one()
    assert (registro.atleta_id, registro.fecha, registro.comentarios) == (atleta.id, dia, "algo")


def test_guardar_formulario_abierto_antes_de_medianoche_conserva_fecha(client, db, monkeypatch):
    reloj_utc = datetime(2026, 12, 10, 3, 59, tzinfo=UTC)
    monkeypatch.setattr(tiempo, "ahora", lambda: reloj_utc.astimezone(tiempo.TZ))
    entrar(client, crear_usuario(db))
    body = data(client)
    assert body["fecha"] == "2026-12-09"
    assert client.get("/parte?fecha=2026-12-10").status_code == 422
    reloj_utc += timedelta(minutes=1)

    guardado = client.post("/parte", data=body)
    assert dict(guardado.url.params) == {"fecha": "2026-12-09", "ok": "1"}
    assert db.scalar(select(ParteDiaria)).fecha == date(2026, 12, 9)
    assert client.get("/parte").context["fecha"] == date(2026, 12, 10)
    assert client.get("/inicio").context["parte_pendiente"]
    assert client.get("/cuenta").context["parte_pendiente"]


def test_conflictos_y_validacion_conservan_fecha_y_borrador(client, db):
    dia = tiempo.hoy() - timedelta(days=3)
    entrar(client, crear_usuario(db))
    url = f"/parte?fecha={dia}"
    inicial = data(client, fecha=dia)
    assert client.post("/parte", data={**inicial, "comentarios": "ganador"}).status_code == 200
    borrador = {**inicial, "comentarios": "borrador concurrente"}
    conflicto = client.post("/parte", data=borrador)
    assert conflicto.status_code == 409 and conflicto.context["fecha"] == dia
    assert "ganador" in conflicto.text and "borrador concurrente" in conflicto.text

    revisado = {**borrador, "review_token": _hidden(conflicto, "review_token"), "confirmar_revision": "si"}
    invalido = client.post("/parte", data={**revisado, "rpe_diario": "0"})
    assert invalido.status_code == 422 and invalido.context["fecha"] == dia
    assert _hidden(invalido, "review_token") == revisado["review_token"]
    assert _hidden(invalido, "contexto_formulario") == inicial["contexto_formulario"]
    assert client.get(url).context["parte"].comentarios == "ganador"
    assert client.post("/parte", data=revisado).status_code == 200
    assert db.scalars(select(ParteDiaria)).one().comentarios == "borrador concurrente"


def test_historico_conserva_sesion_version_y_confirmacion_en_fecha_pasada(client, db):
    atleta = crear_usuario(db)
    dia = tiempo.hoy() - timedelta(days=2)
    historico = ParteDiaria(atleta_id=atleta.id, fecha=dia, sueno_calidad=7, fatiga=4,
                            dolor_muscular=3, estres=4, animo=8, horas_sueno=7.5, entreno_hoy=True)
    historico.sesiones.append(SesionEntrenamiento(orden=1, tipo_entrenamiento="resistencia",
                               duracion_min=45, rpe=6, carga_sesion=270))
    db.add(historico)
    db.commit()
    entrar(client, atleta)
    url = f"/parte?fecha={dia}"
    form = client.get(url)
    assert "Escala 1 a 10" in form.text and "Escala 1 a 5" not in form.text
    datos = completo(client, fecha=dia, sessions="", animo="9",
                     edit_state_token=_hidden(form, "edit_state_token"))
    for campo in ("estructura_tipo", "series", "repeticiones_por_serie", "distancia_m",
                  "descanso_micro_min", "descanso_micro_max", "descanso_macro_min", "descanso_macro_max",
                  "tiempo_rep_min", "tiempo_rep_max"):
        datos[campo] = ""
    assert client.post("/parte", data=datos).status_code == 200
    db.refresh(historico)
    assert historico.animo == 9 and historico.version_cuestionario == "historico_1_10"
    assert len(historico.sesiones) == 1
    assert historico.entrenamiento_principal is None
    datos.update(entreno_hoy="no", edit_state_token=_hidden(client.get(url), "edit_state_token"))
    confirmar = client.post("/parte", data=datos)
    assert confirmar.status_code == 422 and confirmar.context["fecha"] == dia
    assert len(historico.sesiones) == 1 and historico.entreno_hoy
    datos.update(confirm_discard_sessions="si", discard_token=_hidden(confirmar, "discard_token"))
    assert client.post("/parte", data=datos).status_code == 200
    db.refresh(historico)
    assert not historico.sesiones and not historico.entreno_hoy


@pytest.mark.parametrize("hora_utc,retroactivo", [(3, False), (4, True)])
def test_detalle_docente_usa_timestamps_de_la_paz(client, db, hora_utc, retroactivo):
    atleta = crear_usuario(db)
    profe = crear_usuario(db, username="profe", role="profesor")
    dia = date(2026, 10, 9)
    registro = ParteDiaria(atleta_id=atleta.id, fecha=dia, sueno_calidad=7, fatiga=4,
                           dolor_muscular=3, estres=4, animo=8, horas_sueno=7.5, entreno_hoy=False,
                           enviado=datetime(2026, 10, 10, hora_utc, 30, tzinfo=UTC),
                           actualizado=datetime(2026, 10, 11, 3, 5, tzinfo=UTC))
    db.add(registro)
    db.commit()
    entrar(client, profe)
    respuesta = client.get(f"/atletas/{atleta.id}?detalle={registro.id}")
    assert respuesta.status_code == 200
    assert ("Registro retroactivo" in respuesta.text) is retroactivo
    assert 'datetime="2026-10-10T23:05:00-04:00"' in respuesta.text
    assert "Última actualización" in respuesta.text


def test_historico_incompleto_se_edita_sin_inventar_mediciones_sesiones_ni_plan(client, db):
    atleta = crear_usuario(db)
    dia = tiempo.hoy() - timedelta(days=5)
    incompleto = ParteDiaria(
        atleta_id=atleta.id, fecha=dia, version_cuestionario="historico_1_10",
        sueno_calidad=7, fatiga=4, dolor_muscular=3, estres=4, animo=6,
        horas_sueno=7.5, entreno_hoy=True, comentarios="original incompleto",
    )
    db.add(incompleto)
    db.commit()
    entrar(client, atleta)
    url = f"/parte?fecha={dia}"
    form = client.get(url)
    assert form.status_code == 200 and "Escala 1 a 10" in form.text
    datos = completo(client, fecha=dia, sessions="", animo="8", comentarios="corregido sin inventar",
                     edit_state_token=_hidden(form, "edit_state_token"))
    for campo in ("estructura_tipo", "series", "repeticiones_por_serie", "distancia_m",
                  "descanso_micro_min", "descanso_micro_max", "descanso_macro_min", "descanso_macro_max",
                  "tiempo_rep_min", "tiempo_rep_max"):
        datos[campo] = ""
    guardado = client.post("/parte", data=datos, follow_redirects=False)
    assert guardado.status_code == 302
    db.refresh(incompleto)
    assert incompleto.animo == 8 and incompleto.comentarios == "corregido sin inventar"
    assert incompleto.entreno_hoy is True
    assert incompleto.rpe_diario is None and incompleto.duracion_total_min is None
    assert incompleto.tipo_entrenamiento_diario is None
    assert not incompleto.sesiones and incompleto.entrenamiento_principal is None


def test_filtros_docentes_consistentes_con_fechas_retroactivas_sin_limite_movil(client, db):
    atleta = crear_usuario(db, username="retro_antiguo", full_name="Atleta Antiguo")
    profe = crear_usuario(db, username="profe_retro", role="profesor")
    antigua = date(1899, 12, 31)
    muy_antigua = date(1850, 5, 1)
    entrar(client, atleta)
    for dia in (antigua, muy_antigua):
        resp = client.post("/parte", data=data(client, fecha=dia, comentarios=f"parte {dia.isoformat()}"),
                           follow_redirects=False)
        assert resp.status_code == 302
    assert db.query(ParteDiaria).count() == 2

    entrar(client, profe)
    assert client.get(f"/panel?fecha={antigua.isoformat()}").status_code == 200
    assert client.get(f"/atletas?fecha={antigua.isoformat()}").status_code == 200
    assert client.get(f"/asistencia?fecha={antigua.isoformat()}").status_code == 200
    assert client.get(f"/asistencia?fecha=0001-01-01").status_code == 200
    assert client.get(f"/panel?fecha=0001-01-01").status_code == 200
    ficha = client.get(f"/atletas/{atleta.id}?desde={antigua.isoformat()}&hasta={antigua.isoformat()}&fecha={antigua.isoformat()}")
    assert ficha.status_code == 200 and "parte 1899-12-31" in ficha.text
    ficha_hasta = client.get(f"/atletas/{atleta.id}?hasta={antigua.isoformat()}")
    assert ficha_hasta.status_code == 200 and "parte 1899-12-31" in ficha_hasta.text
    est = client.get(f"/estadisticas?desde={antigua.isoformat()}&hasta={antigua.isoformat()}")
    assert est.status_code == 200 and "Atleta Antiguo" in est.text
    # Límite superior y creación de alta siguen protegidos
    assert client.get("/panel?fecha=9999-12-31").status_code == 422


def test_no_muestra_enlaces_de_edicion_para_registros_o_dias_no_elegibles(client, db):
    hoy = tiempo.hoy()
    pre_alta = hoy - timedelta(days=3)
    alta = hoy - timedelta(days=1)
    atleta = crear_usuario(db, username="enlaces_alta", fecha_alta=alta)
    db.add(ParteDiaria(
        atleta_id=atleta.id, fecha=pre_alta, version_cuestionario="mclean_1_5",
        mclean_sueno=4, mclean_fatiga=4, mclean_dolor_muscular=4, mclean_estres=4, mclean_animo=4,
        horas_sueno=7.5, entreno_hoy=False,
    ))
    db.add(ParteDiaria(
        atleta_id=atleta.id, fecha=alta, version_cuestionario="mclean_1_5",
        mclean_sueno=5, mclean_fatiga=4, mclean_dolor_muscular=4, mclean_estres=4, mclean_animo=5,
        horas_sueno=8.0, entreno_hoy=False,
    ))
    db.commit()
    entrar(client, atleta)
    evo = client.get("/mis-datos?dias=30")
    assert evo.status_code == 200
    assert f'/parte?fecha={pre_alta.isoformat()}' not in evo.text
    assert f'/parte?fecha={alta.isoformat()}' in evo.text

    futuro = crear_usuario(db, username="futuro_enlaces", fecha_alta=hoy + timedelta(days=2))
    entrar(client, futuro)
    assert "Cargar el parte de hoy" not in client.get("/inicio").text
    assert "Cargar el parte de hoy" not in client.get("/mis-datos?dias=30").text


def test_periodos_contienen_la_fecha_elegida_y_respetan_el_alta(client, db):
    hoy = tiempo.hoy()
    alta = hoy - timedelta(days=10)
    entrar(client, crear_usuario(db, fecha_alta=alta))
    reciente = client.get("/parte")
    anterior = hoy - timedelta(days=7)
    assert reciente.context["periodo_anterior"] == anterior
    assert reciente.context["periodo_siguiente"] is None
    assert reciente.context["ultimo_pendiente"] == hoy

    pagina = client.get("/parte", params={"fecha": alta})
    dias = dict(pagina.context["fechas_recientes"])
    assert len(dias) == 7 and dias[alta] == "Pendiente"
    assert dias[alta - timedelta(days=1)] == "Anterior al alta"
    assert pagina.context["periodo_anterior"] is None
    assert pagina.context["periodo_siguiente"] == hoy
    assert f'href="/parte?fecha={alta}" aria-current="date"' in pagina.text


def test_guardar_y_continuar_salta_registros_y_conserva_errores(client, db):
    hoy = tiempo.hoy()
    ayer = hoy - timedelta(days=1)
    alta = hoy - timedelta(days=2)
    entrar(client, crear_usuario(db, fecha_alta=alta))
    assert client.post("/parte", data=data(client, fecha=ayer)).status_code == 200

    body = {**data(client), "accion": "continuar"}
    invalido = client.post("/parte", data={**body, "rpe_diario": "0"})
    assert invalido.status_code == 422 and invalido.context["fecha"] == hoy

    continuado = client.post("/parte", data=body)
    assert continuado.context["fecha"] == alta and continuado.context["parte"] is None
    assert continuado.context["ultimo_pendiente"] == alta
    assert continuado.context["guardado"] == hoy
    assert "guardado." in continuado.text

    completado = client.post("/parte", data={**data(client, fecha=alta), "accion": "continuar"})
    assert completado.context["fecha"] == alta
    assert completado.context["ultimo_pendiente"] is None
    assert "Resumen del parte registrado" in completado.text
    assert "360 UA" in completado.text
    assert db.scalars(select(ParteDiaria.fecha).order_by(ParteDiaria.fecha)).all() == [alta, ayer, hoy]



def test_celebra_la_semana_solo_cuando_incluye_los_siete_partes(client, db):
    hoy = tiempo.hoy()
    lunes = tiempo.lunes_de(hoy) - timedelta(days=7)
    atleta = crear_usuario(db, fecha_alta=lunes)
    entrar(client, atleta)
    domingo = lunes + timedelta(days=6)
    dias = [lunes + timedelta(days=d) for d in range(7)]
    for dia in dias[:-1]:
        assert client.post("/parte", data=data(client, fecha=dia, entreno_hoy="no")).status_code == 200

    assert client.get(f"/parte?fecha={domingo}").context["semana_completa"] is None
    guardado = client.post("/parte", data=data(client, fecha=domingo, entreno_hoy="no"))
    assert guardado.context["semana_completa"] == lunes
    assert "incluido el descanso" in guardado.text
    assert "data-delta-domingo" in guardado.text
    assert "data-delta-domingo" not in client.get(f"/parte?fecha={lunes}").text


@pytest.mark.parametrize(("dia", "primera", "fecha_breve"), [
    ("2027-01-10", "¿Entrenaste hoy?", "10 de enero"),
    ("2027-01-03", "¿Entrenaste el 3 de enero?", "3 de enero"),
    ("2026-12-27", "¿Entrenaste el 27 de diciembre de 2026?", "27 de diciembre de 2026"),
])
def test_preguntas_dominicales_usan_la_fecha_local(client, db, monkeypatch, dia, primera, fecha_breve):
    reloj = datetime(2027, 1, 10, 14, tzinfo=tiempo.TZ)
    monkeypatch.setattr(tiempo, "ahora", lambda: reloj)
    entrar(client, crear_usuario(db))

    parte = client.get("/parte", params={"fecha": dia})
    assert 'aria-live="polite">' + primera + "</h2>" in parte.text
    assert (
        f"<template data-delta-pregunta-final>¿Un domingo {fecha_breve} por la tarde? "
        "¿Y el entrenador aprobó esa decisión?</template>"
    ) in parte.text


def test_rechazo_de_fechas_futuras_en_get_y_post_firmado(client, db):
    from app.services.parte_diaria_tokens import issue_daily_form_token

    atleta = crear_usuario(db)
    entrar(client, atleta)
    hoy = tiempo.hoy()
    manana = hoy + timedelta(days=1)
    body = data(client)
    body.update(fecha=manana.isoformat(), contexto_formulario=issue_daily_form_token(
        atleta_id=atleta.id, fecha=manana, registro_id=None,
    ))

    vigente = client.get("/parte")
    assert f'max="{hoy.isoformat()}"' in vigente.text
    assert 'data-abrir-temporal disabled>Siguiente</button>' in vigente.text
    assert "data-manana-temporal disabled" in vigente.text
    assert f'href="/parte?fecha={manana.isoformat()}"' not in vigente.text
    for respuesta in (client.get("/parte", params={"fecha": manana}), client.post("/parte", data=body)):
        assert respuesta.status_code == 422
        assert "data-parte-edicion" not in respuesta.text
        assert "data-delta-temporal" not in respuesta.text
    assert db.scalar(select(ParteDiaria)) is None
