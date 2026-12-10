"""Regresiones ATL-IMP-06: vistas complementarias, página pública y flujos sin JS."""
from datetime import date, timedelta
from decimal import Decimal

from app import tiempo
from app.models import Asistencia, Marca, Pago, ParteDiaria
from app.services import pruebas
from conftest import formulario_parte, con_csrf, crear_usuario, entrar
from test_evolucion_atleta import db, diario  # noqa: F401
from test_formulario_mclean import data, token
from test_mclean_migracion_pg import isolated_connection  # noqa: F401


def test_parte_diario_escala_rpe_zonas_multiples_y_condicionales(client, db):
    atleta = crear_usuario(db, username="mclean_multi")
    entrar(client, atleta)

    get_resp = client.get("/parte")
    assert get_resp.status_code == 200
    html = get_resp.text
    assert 'class="escala escala-10 escala-rpe"' in html
    assert 'class="rpe-franjas"' in html
    assert 'type="checkbox" name="molestia_zona"' in html
    assert 'id="bloque-molestia-otra"' in html
    assert 'step="0.1"' in html

    # Envío múltiple por checkboxes (incluyendo "otro") y decimales de sueño 7.3
    payload = {
        **formulario_parte(client),
        "edit_state_token": token(client),
        "mclean_fatiga": "4",
        "mclean_sueno": "4",
        "mclean_dolor_muscular": "3",
        "mclean_estres": "3",
        "mclean_animo": "4",
        "horas_sueno": "7.3",
        "entreno_hoy": "si",
        "tipo_entrenamiento_diario": "velocidad",
        "rpe_diario": "7",
        "duracion_total_min": "55",
        "hay_molestia": "si",
        "molestia_zona": ["rodillas", "pantorrillas", "otro"],
        "molestia_zona_otra": "tendón aquiliano",
        "molestia_dolor": "5",
        "afecta_entrenamiento": "2",
        "sintomas_enfermedad": "no",
        "comentarios": "Carga tolerada",
    }
    post_resp = client.post("/parte", data=payload, follow_redirects=False)
    assert post_resp.status_code == 302
    parte = db.query(ParteDiaria).one()
    assert parte.horas_sueno == Decimal("7.3")
    assert parte.rpe_diario == 7
    assert sorted(parte.molestia_zona) == ["otro", "pantorrillas", "rodillas"]
    assert parte.molestia_zona_otra == "tendón aquiliano"


def test_asistencia_filtro_categoria_resumen_y_atomicidad(client, db):
    hoy = tiempo.hoy()
    profe = crear_usuario(db, username="profe_asist6", role="profesor")
    a1 = crear_usuario(db, username="juv1", full_name="Carla Juvenil", categoria="Juveniles", fecha_alta=hoy - timedelta(days=5))
    a2 = crear_usuario(db, username="may1", full_name="Pablo Mayor", categoria="Mayores", fecha_alta=hoy - timedelta(days=5))
    pre = crear_usuario(db, username="pre1", full_name="Nora PreAlta", categoria="Juveniles", fecha_alta=hoy + timedelta(days=1))
    entrar(client, profe)

    r_cat = client.get("/asistencia", params={"fecha": hoy.isoformat(), "categoria": "Juveniles"})
    assert r_cat.status_code == 200
    assert "Carla Juvenil" in r_cat.text
    assert "Pablo Mayor" not in r_cat.text
    assert "Nora PreAlta" in r_cat.text and "Anterior al alta" in r_cat.text

    # POST conserva atomicidad ante entrada inválida dentro del filtro
    csrf = con_csrf(client, "/asistencia")
    r_bad = client.post(
        f"/asistencia?categoria=Juveniles",
        data={"csrf_token": csrf, "fecha": hoy.isoformat(), f"estado_{a1.id}": "presente", f"estado_{pre.id}": "presente"},
        follow_redirects=False,
    )
    assert r_bad.status_code == 422
    assert db.query(Asistencia).count() == 0

    # POST válido mantiene query de filtro
    r_ok = client.post(
        "/asistencia?categoria=Juveniles",
        data={"csrf_token": csrf, "fecha": hoy.isoformat(), f"estado_{a1.id}": "presente"},
        follow_redirects=False,
    )
    assert r_ok.status_code == 302
    assert "categoria=Juveniles" in r_ok.headers["location"] and "ok=1" in r_ok.headers["location"]


def test_marcas_unidades_filtros_nota_e_intentos_mismo_dia(client, db):
    profe = crear_usuario(db, username="profe_marcas6", role="profesor")
    a1 = crear_usuario(db, username="vel1", full_name="Martín Velocista", categoria="Mayores")
    a2 = crear_usuario(db, username="sal1", full_name="Sofía Saltadora", categoria="Juveniles")
    hoy = tiempo.hoy()
    entrar(client, profe)

    csrf = con_csrf(client, "/marcas")
    for val, nota, wind in (("11.20", "Serie 1", "0.0"), ("11.05", "Final", "1.4")):
        r = client.post("/marcas", data={
            "csrf_token": csrf, "atleta_id": a1.id, "prueba": "100m",
            "fecha": hoy.isoformat(), "valor": val, "viento": wind,
            "es_competencia": "si", "competencia": "Evaluativo", "nota": nota,
        }, follow_redirects=False)
        assert r.status_code == 302

    db.add(Marca(atleta_id=a2.id, prueba="100m", fecha=hoy, valor=Decimal("12.10"), es_competencia=False))
    db.commit()

    page = client.get("/marcas", params={"prueba": "100m", "atleta_id": a1.id, "contexto": "competencia"})
    assert page.status_code == 200
    html = page.text
    assert "Serie 1" in html and "Final" in html
    assert "11.20 s" in html and "11.05 s" in html
    assert "0.0 m/s" in html and "+1.4 m/s" in html
    assert "100 m llanos · 0.01 s" in html
    assert pruebas.precision_texto("100m") == "0.01 s"
    assert pruebas.precision_texto("largo") == "0.01 m"
    assert pruebas.precision_texto("21kmarcha") == "1 s (h:mm:ss)"
    assert pruebas.precision_texto("decatlon") == "1 pt (entero)"


def test_pagos_distinciones_m07_month_y_estados_vacios(client, db):
    profe = crear_usuario(db, username="profe_pagos6", role="profesor")
    hoy = tiempo.hoy()
    mes = hoy.replace(day=1)
    atleta = crear_usuario(db, username="pag1", full_name="Elena Cuota",
                           cuota_mensual=Decimal("200"), cobro_desde=mes)
    entrar(client, profe)

    get_vacio = client.get("/pagos")
    assert get_vacio.status_code == 200
    assert 'type="month"' in get_vacio.text
    assert "M07" in get_vacio.text
    assert "Todavía no se registró ningún pago." in get_vacio.text

    csrf = con_csrf(client, "/pagos")
    r_post = client.post("/pagos", data={
        "csrf_token": csrf,
        "atleta_id": atleta.id,
        "periodo": mes.strftime("%Y-%m"),
        "fecha_pago": hoy.isoformat(),
        "monto": "180",
        "metodo": "transferencia",
        "nota": "Cuota acordada",
    }, follow_redirects=False)
    assert r_post.status_code == 302
    pago = db.query(Pago).one()
    assert pago.periodo == mes and pago.fecha_pago == hoy and pago.monto == Decimal("180")

    get_lleno = client.get("/pagos")
    assert "No hay atletas activos con cuotas adeudadas al mes actual." in get_lleno.text
    assert "Cuota acordada" in get_lleno.text and "Bs 200" in get_lleno.text and "Bs 180" in get_lleno.text


def test_cuenta_ficha_provisoria_y_conservacion_de_fecha_padron(client, db):
    profe = crear_usuario(db, username="profe_ficha6", role="profesor")
    hoy = tiempo.hoy()
    ayer = hoy - timedelta(days=1)
    entrar(client, profe)

    csrf_nuevo = con_csrf(client, "/atletas/nuevo")
    r_alta = client.post("/atletas/nuevo", data={
        "csrf_token": csrf_nuevo, "full_name": "Bruno Nuevo", "username": "bnuevo",
        "password": "clavetemporal1", "fecha_alta": ayer.isoformat(),
    }, follow_redirects=False)
    assert r_alta.status_code == 200
    assert "Contraseña provisoria" in r_alta.text and "bnuevo" in r_alta.text

    atleta = next(u for u in db.query(type(profe)).all() if u.username == "bnuevo")
    diario(db, atleta, ayer, rpe=6, minutos=40)
    db.commit()

    padron = client.get("/atletas", params={"fecha": ayer.isoformat()})
    assert f'/atletas/{atleta.id}?fecha={ayer.isoformat()}' in padron.text

    ficha = client.get(f"/atletas/{atleta.id}", params={"fecha": ayer.isoformat()})
    assert ficha.status_code == 200
    assert f'/atletas?fecha={ayer.isoformat()}' in ficha.text
    assert "Fecha consultada desde el padrón" in ficha.text
    assert "Contraseña provisoria" not in ficha.text

    atleta.debe_cambiar_password = True
    db.commit()
    entrar(client, atleta)
    cuenta = client.get("/cuenta")
    assert cuenta.status_code == 200 and "Cambiá tu contraseña para continuar" in cuenta.text


def test_estadisticas_independencia_comparacion_y_pagina_publica(client, db):
    profe = crear_usuario(db, username="profe_est6", role="profesor")
    a_juv = crear_usuario(db, username="juv_e6", full_name="Ana Juvenil", categoria="Juveniles")
    a_may = crear_usuario(db, username="may_e6", full_name="Luis Mayor", categoria="Mayores")
    entrar(client, profe)

    est = client.get("/estadisticas", params={"categoria": "Juveniles", "comparar": str(a_may.id)})
    assert est.status_code == 200
    assert "independiente del filtro de categoría" in est.text
    assert "limitaciones históricas del padrón" in est.text
    assert "Luis Mayor" in est.text

    # Público anónimo: oculta #metodo y no tiene afirmaciones no verificadas
    client.cookies.clear()
    pub_anon = client.get("/club")
    assert pub_anon.status_code == 200
    assert 'id="metodo"' not in pub_anon.text
    assert "Prevención de lesiones" not in pub_anon.text
    assert "nav-publica-movil" in pub_anon.text

    # Autenticado en /club: ve #metodo con contenido verificado
    entrar(client, a_juv)
    pub_auth = client.get("/club")
    assert pub_auth.status_code == 200
    assert 'id="metodo"' in pub_auth.text
    assert "Molestias y carga diaria" in pub_auth.text
    assert "Prevención de lesiones" not in pub_auth.text
    assert "avisa cuando alguien sube la carga demasiado rápido" not in pub_auth.text
