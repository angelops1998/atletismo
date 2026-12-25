"""Pruebas de regresión para correcciones de sesión, permisos, formularios y navegación (P3)."""
from datetime import date, timedelta
from decimal import Decimal
import re
from urllib.parse import parse_qs, urlsplit

from app import tiempo
from app.models import Marca, Pago, User
from app.urls import ruta_interna
from conftest import con_csrf, crear_usuario, entrar
from test_evolucion_atleta import diario


def test_password_strip_consistente_en_cuenta_y_alta(client, db):
    atleta = crear_usuario(db, username="espacios_usr", full_name="Atleta Espacios")
    entrar(client, atleta)
    csrf = con_csrf(client, "/cuenta")

    # Solo espacios o menos de 8 caracteres tras strip se rechaza
    r_corta = client.post("/cuenta", data={
        "csrf_token": csrf,
        "actual": "claveprueba1",
        "nueva": "   abc123   ",
        "repetir": "   abc123   ",
    }, follow_redirects=False)
    assert r_corta.status_code == 422

    # Contraseña actual y nueva con espacios alrededor se recortan consistentemente
    r_ok = client.post("/cuenta", data={
        "csrf_token": csrf,
        "actual": "  claveprueba1  ",
        "nueva": "  NuevaClave2026  ",
        "repetir": "NuevaClave2026   ",
    }, follow_redirects=False)
    assert r_ok.status_code == 302
    assert r_ok.headers["location"] == "/inicio?password=1"

    # Login posterior funciona con la contraseña recortada
    client.cookies.clear()
    csrf_login = con_csrf(client)
    r_login = client.post("/auth/login", data={
        "csrf_token": csrf_login,
        "identificador": "espacios_usr",
        "password": "  NuevaClave2026  ",
    }, follow_redirects=False)
    assert r_login.status_code == 302
    assert r_login.headers["location"] == "/inicio"

    # Alta de atleta también recorta espacios de la provisoria
    profe = crear_usuario(db, username="profe_strip", role="profesor")
    entrar(client, profe)
    csrf_alta = con_csrf(client, "/atletas/nuevo")
    r_alta_corta = client.post("/atletas/nuevo", data={
        "csrf_token": csrf_alta,
        "full_name": "Nuevo Corto",
        "password": "   12345   ",
    }, follow_redirects=False)
    assert r_alta_corta.status_code == 422


def test_usuario_inactivo_sin_bucle_403_y_logout_en_403(client, db):
    atleta = crear_usuario(db, username="inactivo_loop", full_name="Atleta Baja")
    csrf_login = con_csrf(client)
    r_in = client.post("/auth/login", data={
        "csrf_token": csrf_login,
        "identificador": atleta.username,
        "password": "claveprueba1",
    }, follow_redirects=False)
    assert r_in.status_code == 302
    assert client.cookies.get("access_token")

    # Se desactiva manteniendo la cookie vigente
    atleta.is_active = False
    db.commit()

    # / y /auth/login no redirigen en bucle hacia /inicio -> 403
    r_root = client.get("/", follow_redirects=False)
    assert r_root.status_code == 200
    r_login = client.get("/auth/login", follow_redirects=False)
    assert r_login.status_code == 200

    # Una ruta protegida responde 403 e incluye formulario POST /auth/logout con CSRF
    r_403 = client.get("/inicio", follow_redirects=False)
    assert r_403.status_code == 403
    assert '<form method="post" action="/auth/logout"' in r_403.text
    assert "Cerrar sesión" in r_403.text
    match_csrf = re.search(r'name="csrf_token"\s+value="([^"]+)"', r_403.text)
    assert match_csrf is not None

    r_out = client.post("/auth/logout", data={"csrf_token": match_csrf.group(1)}, follow_redirects=False)
    assert r_out.status_code == 302
    assert r_out.headers["location"] == "/auth/login"
    assert client.cookies.get("access_token") is None


def test_redirect_login_preserva_query_string_sin_open_redirect(client, db):
    profe = crear_usuario(db, username="profe_next", role="profesor")

    r = client.get("/atletas?fecha=2026-08-01&estado=bajas&q=Ana", follow_redirects=False)
    assert r.status_code == 302
    loc = r.headers["location"]
    assert loc.startswith("/auth/login?next=")

    r_login_page = client.get(loc, follow_redirects=False)
    assert r_login_page.status_code == 200
    match_next = re.search(r'name="next"\s+value="([^"]+)"', r_login_page.text)
    assert match_next is not None
    next_val = match_next.group(1).replace("&amp;", "&")
    assert next_val == "/atletas?fecha=2026-08-01&estado=bajas&q=Ana"

    csrf = re.search(r'name="csrf_token"\s+value="([^"]+)"', r_login_page.text).group(1)
    r_post = client.post("/auth/login", data={
        "csrf_token": csrf,
        "identificador": profe.username,
        "password": "claveprueba1",
        "next": next_val,
    }, follow_redirects=False)
    assert r_post.status_code == 302
    assert r_post.headers["location"] == "/atletas?fecha=2026-08-01&estado=bajas&q=Ana"

    # Open redirects con query string siguen bloqueados
    assert ruta_interna("//evil.com/path?a=1&b=2", "/panel") == "/panel"
    assert ruta_interna("/\\evil.com?a=1", "/panel") == "/panel"
    assert ruta_interna("/atletas?fecha=2026-08-01&estado=bajas", "/panel") == "/atletas?fecha=2026-08-01&estado=bajas"


def test_panel_muestra_aviso_password_cambiada(client, db):
    profe = crear_usuario(db, username="profe_pw", role="profesor")
    entrar(client, profe)

    assert "Tu contraseña quedó cambiada." not in client.get("/panel").text
    r_ok = client.get("/panel?password=1")
    assert r_ok.status_code == 200
    assert "Tu contraseña quedó cambiada." in r_ok.text

    # Flujo completo desde /cuenta para profesor
    csrf = con_csrf(client, "/cuenta")
    r_chg = client.post("/cuenta", data={
        "csrf_token": csrf,
        "actual": "claveprueba1",
        "nueva": "ClaveProfe2026",
        "repetir": "ClaveProfe2026",
    }, follow_redirects=True)
    assert r_chg.status_code == 200
    assert "Tu contraseña quedó cambiada." in r_chg.text


def test_atleta_form_preserva_datos_y_valida_fechas_en_alta_y_edicion(client, db):
    profe = crear_usuario(db, username="profe_form", role="profesor")
    otro = crear_usuario(db, username="otro_mail", email="ocupado@club.test")
    atleta = crear_usuario(db, username="editar_atl", full_name="Original Nombre",
                           telefono="+591 70000000", fecha_nacimiento=date(2005, 4, 10))
    entrar(client, profe)

    # 1) Alta con error de fecha inválida conserva la contraseña enviada (no la pisada)
    csrf_alta = con_csrf(client, "/atletas/nuevo")
    r_alta_bad = client.post("/atletas/nuevo", data={
        "csrf_token": csrf_alta,
        "full_name": "Nuevo Fallido",
        "password": "MiClaveElegida99",
        "fecha_nacimiento": "31/02/2008",
        "cobro_desde": "no-es-fecha",
    }, follow_redirects=False)
    assert r_alta_bad.status_code == 422
    assert "MiClaveElegida99" in r_alta_bad.text
    assert "La fecha de nacimiento no es válida" in r_alta_bad.text
    assert "La fecha de inicio de cobro no es válida" in r_alta_bad.text

    # 2) Edición con fecha inválida devuelve 422 y preserva lo escrito
    csrf_ed = con_csrf(client, f"/atletas/{atleta.id}/editar")
    r_ed_bad = client.post(f"/atletas/{atleta.id}/editar", data={
        "csrf_token": csrf_ed,
        "full_name": "Nombre Editado Temporal",
        "telefono": "+591 71112222",
        "fecha_nacimiento": "2005-99-99",
        "cobro_desde": "invalida",
    }, follow_redirects=False)
    assert r_ed_bad.status_code == 422
    assert "Nombre Editado Temporal" in r_ed_bad.text
    assert "+591 71112222" in r_ed_bad.text
    assert "La fecha de nacimiento no es válida" in r_ed_bad.text
    assert "La fecha de inicio de cobro no es válida" in r_ed_bad.text
    db.refresh(atleta)
    assert atleta.fecha_nacimiento == date(2005, 4, 10)

    # 3) Edición con IntegrityError (email duplicado) devuelve 422 y preserva lo escrito
    r_ed_dup = client.post(f"/atletas/{atleta.id}/editar", data={
        "csrf_token": csrf_ed,
        "full_name": "Nombre Con Mail Duplicado",
        "email": otro.email,
        "telefono": "+591 79998888",
    }, follow_redirects=False)
    assert r_ed_dup.status_code == 422
    assert "Ese correo ya está en uso" in r_ed_dup.text
    assert "Nombre Con Mail Duplicado" in r_ed_dup.text
    assert "+591 79998888" in r_ed_dup.text


def test_marcas_volver_filtros_y_fecha_invalida(client, db):
    profe = crear_usuario(db, username="profe_m_p3", role="profesor")
    atleta = crear_usuario(db, username="atl_m_p3", full_name="Corredor Marcas")
    marca = Marca(atleta_id=atleta.id, prueba="100m", fecha=date(2026, 6, 1),
                  valor=Decimal("11.50"), es_competencia=True)
    db.add(marca)
    db.commit()
    entrar(client, profe)

    qs = f"/marcas?prueba=100m&atleta_id={atleta.id}&contexto=competencia"
    page = client.get(qs)
    assert page.status_code == 200
    # Tanto el formulario de alta como el de borrado preservan los 3 filtros en volver
    assert page.text.count(f'name="volver" value="/marcas?prueba=100m&amp;atleta_id={atleta.id}&amp;contexto=competencia"') >= 2

    # POST con fecha inválida devuelve error=fecha respetando volver y NO guarda
    csrf = con_csrf(client, "/marcas")
    r_fecha = client.post("/marcas", data={
        "csrf_token": csrf,
        "atleta_id": atleta.id,
        "prueba": "100m",
        "fecha": "no-es-fecha",
        "valor": "11.20",
        "volver": qs,
    }, follow_redirects=False)
    assert r_fecha.status_code == 302
    partes = urlsplit(r_fecha.headers["location"])
    params = parse_qs(partes.query)
    assert partes.path == "/marcas"
    assert params == {"prueba": ["100m"], "atleta_id": [str(atleta.id)],
                      "contexto": ["competencia"], "error": ["fecha"]}
    assert db.query(Marca).count() == 1

    # El aviso de error de fecha se muestra en HTML
    assert "La fecha de la marca no es válida" in client.get(r_fecha.headers["location"]).text

    # Un volver externo nunca se respeta en errores
    r_ext = client.post("/marcas", data={
        "csrf_token": csrf,
        "atleta_id": atleta.id,
        "prueba": "100m",
        "fecha": "2026-06-02",
        "valor": "abc",
        "volver": "https://evil.example/robar",
    }, follow_redirects=False)
    assert r_ext.status_code == 302
    assert r_ext.headers["location"] == "/marcas?error=valor"


def test_pagos_volver_errores_exito_y_confirmacion_progresiva(client, db):
    profe = crear_usuario(db, username="profe_pag_p3", role="profesor")
    mes = tiempo.hoy().replace(day=1)
    atleta = crear_usuario(db, username="atl_pag_p3", full_name="Atleta Pagos",
                           cuota_mensual=Decimal("150"), cobro_desde=mes)
    entrar(client, profe)

    # Confirmación progresiva en formularios de cobro rápido (sin onclick inline)
    pagos_html = client.get("/pagos").text
    assert 'data-confirmar="¿Confirmar el registro de este pago?"' in pagos_html
    assert "onclick=" not in pagos_html

    ficha_html = client.get(f"/atletas/{atleta.id}").text
    assert 'data-confirmar="¿Confirmar el registro de este pago?"' in ficha_html
    assert "onclick=" not in ficha_html

    csrf = con_csrf(client, "/pagos")
    # Error de validación respeta volver interno con query params
    r_err = client.post("/pagos", data={
        "csrf_token": csrf,
        "atleta_id": atleta.id,
        "periodo": "invalido",
        "volver": f"/atletas/{atleta.id}?fecha={tiempo.hoy().isoformat()}",
    }, follow_redirects=False)
    assert r_err.status_code == 302
    partes_err = urlsplit(r_err.headers["location"])
    assert partes_err.path == f"/atletas/{atleta.id}"
    assert parse_qs(partes_err.query) == {"fecha": [tiempo.hoy().isoformat()], "error": ["periodo"]}

    # Volver externo bloqueado en error
    r_ext = client.post("/pagos", data={
        "csrf_token": csrf,
        "atleta_id": atleta.id,
        "periodo": "invalido",
        "volver": "//evil.example/pagos",
    }, follow_redirects=False)
    assert r_ext.headers["location"] == "/pagos?error=periodo"

    # Pago válido desde ficha redirige con ?ok=1 y muestra confirmación
    r_ok = client.post("/pagos", data={
        "csrf_token": csrf,
        "atleta_id": atleta.id,
        "periodo": mes.strftime("%Y-%m"),
        "volver": f"/atletas/{atleta.id}",
    }, follow_redirects=False)
    assert r_ok.status_code == 302
    assert r_ok.headers["location"] == f"/atletas/{atleta.id}?ok=1"
    assert "Pago registrado correctamente." in client.get(r_ok.headers["location"]).text
    assert "Pago registrado correctamente." in client.get("/pagos?ok=1").text
    assert db.query(Pago).count() == 1


def test_ficha_whatsapp_sanitizado_paginacion_fecha_y_botones_padron(client, db):
    profe = crear_usuario(db, username="profe_ficha_p3", role="profesor")
    hoy = tiempo.hoy()
    atleta = crear_usuario(db, username="atl_wa_p3", full_name="Camila Tel",
                           telefono="(+591) 655-12.345", categoria="Juveniles",
                           fecha_alta=hoy - timedelta(days=30))
    for i in range(22):
        diario(db, atleta, hoy - timedelta(days=i), rpe=6, minutos=40)
    db.commit()
    entrar(client, profe)

    fecha_str = hoy.isoformat()
    ficha = client.get(f"/atletas/{atleta.id}?fecha={fecha_str}")
    assert ficha.status_code == 200
    assert 'href="https://wa.me/59165512345"' in ficha.text
    assert f"fecha={fecha_str}&pagina=1&detalle=" in ficha.text
    assert f"?pagina=2&fecha={fecha_str}" in ficha.text

    ficha_p2 = client.get(f"/atletas/{atleta.id}?pagina=2&fecha={fecha_str}")
    assert f"?pagina=1&fecha={fecha_str}" in ficha_p2.text

    # En /atletas los botones Solo activos / Dados de baja preservan búsqueda/fecha/categoría
    # y usan estilo secundario sin btn-primario
    padron = client.get("/atletas", params={"fecha": fecha_str, "q": "Camila", "categoria": "Juveniles"})
    assert padron.status_code == 200
    m_activos = re.search(r'<a href="([^"]+)" class="([^"]+)"[^>]*>Solo activos</a>', padron.text)
    m_bajas = re.search(r'<a href="([^"]+)" class="([^"]+)"[^>]*>Dados de baja</a>', padron.text)
    assert m_activos and m_bajas
    assert "btn-primario" not in m_activos.group(2)
    assert "btn-primario" not in m_bajas.group(2)
    for href in (m_activos.group(1), m_bajas.group(1)):
        url_limpia = href.replace("&amp;", "&")
        assert f"fecha={fecha_str}" in url_limpia
        assert "q=Camila" in url_limpia
        assert "categoria=Juveniles" in url_limpia


def test_cuenta_texto_por_rol_y_panel_activo_en_inicio(client, db):
    profe = crear_usuario(db, username="profe_nav_p3", role="profesor")
    atleta = crear_usuario(db, username="atl_nav_p3", full_name="Atleta Cuenta")

    entrar(client, atleta)
    cuenta_atl = client.get("/cuenta").text
    assert "Si algún dato del padrón necesita corrección, avisale al profesor." in cuenta_atl

    entrar(client, profe)
    cuenta_profe = client.get("/cuenta").text
    assert "Si algún dato del padrón necesita corrección, avisale al profesor." not in cuenta_profe
    assert "Cuenta docente" in cuenta_profe

    # Profesor en /inicio marca Panel como activo en rail y tabbar
    inicio_profe = client.get("/inicio")
    assert inicio_profe.status_code == 200
    assert inicio_profe.text.count('href="/panel" class="activo" aria-current="page"') == 2


def test_estadisticas_enlaces_historicos_y_aviso_conflicto_categoria_atleta(client, db):
    profe = crear_usuario(db, username="profe_est_p3", role="profesor")
    hoy = tiempo.hoy()
    a_juv = crear_usuario(db, username="juv_p3", full_name="Sofía Juvenil", categoria="Juveniles",
                          fecha_alta=hoy - timedelta(days=5))
    a_may = crear_usuario(db, username="may_p3", full_name="Carlos Mayor", categoria="Mayores",
                          fecha_alta=hoy - timedelta(days=5))
    diario(db, a_juv, hoy - timedelta(days=1), historico=True, rpe=6, minutos=40)
    db.commit()
    entrar(client, profe)

    # Tablas históricas incluyen enlaces /atletas/{id}
    r_all = client.get("/estadisticas", params={"desde": (hoy - timedelta(days=3)).isoformat(),
                                                "hasta": hoy.isoformat()})
    assert r_all.status_code == 200
    bloque_hist = r_all.text.split("Datos históricos por atleta", 1)[1]
    assert bloque_hist.count(f'href="/atletas/{a_juv.id}?') >= 3

    # Conflicto categoría/atleta muestra aviso explícito
    r_conf = client.get("/estadisticas", params={
        "desde": (hoy - timedelta(days=3)).isoformat(),
        "hasta": hoy.isoformat(),
        "categoria": "Juveniles",
        "atleta_id": str(a_may.id),
    })
    assert r_conf.status_code == 200
    assert "Conflicto de filtros" in r_conf.text
    assert "Carlos Mayor" in r_conf.text
    assert "Juveniles" in r_conf.text


def test_pagos_y_edicion_atleta_rechazan_fechas_fuera_de_rango_y_csrf_en_403(client, db):
    from app.models.pago import Pago
    from app.urls import ruta_interna

    profe = crear_usuario(db, username="profe_rev_p5", role="profesor")
    atleta = crear_usuario(
        db,
        username="atl_rev_p5",
        full_name="Diego Fecha",
        cuota_mensual=Decimal("100"),
        fecha_nacimiento=date(2005, 4, 10),
    )
    entrar(client, profe)

    # POST /pagos con fecha_pago inválida NO debe guardar con hoy()
    tok = con_csrf(client, "/pagos")
    r_pago = client.post("/pagos", data={
        "csrf_token": tok,
        "atleta_id": str(atleta.id),
        "periodo": "2026-12",
        "fecha_pago": "no-es-fecha",
        "monto": "100",
        "volver": f"/atletas/{atleta.id}",
    }, follow_redirects=False)
    assert r_pago.status_code == 302
    assert r_pago.headers["location"] == f"/atletas/{atleta.id}?error=fecha_pago"
    assert db.query(Pago).filter(Pago.atleta_id == atleta.id).count() == 0

    # POST /atletas/{id}/editar con año absurdo en fecha_nacimiento NO borra el valor previo
    tok_ed = con_csrf(client, f"/atletas/{atleta.id}/editar")
    r_ed = client.post(f"/atletas/{atleta.id}/editar", data={
        "csrf_token": tok_ed,
        "full_name": "Diego Fecha Editado",
        "fecha_nacimiento": "2206-04-10",
    })
    assert r_ed.status_code == 422
    assert "Diego Fecha Editado" in r_ed.text
    db.refresh(atleta)
    assert atleta.fecha_nacimiento == date(2005, 4, 10)

    # ruta_interna rechaza caracteres de control y admite query codificada segura
    assert ruta_interna("/\r\n/evil.com", "/panel") == "/panel"
    assert ruta_interna("/\t/evil.com", "/panel") == "/panel"
    assert ruta_interna("/estadisticas?categoria=Sub%2018", "/panel") == "/estadisticas?categoria=Sub%2018"

    # POST fallido por CSRF sin cookie previa devuelve 403 CON Set-Cookie csrf_token
    client.cookies.clear()
    r_csrf = client.post("/auth/logout", data={"csrf_token": "invalido"})
    assert r_csrf.status_code == 403
    assert "csrf_token=" in r_csrf.headers.get("set-cookie", "")
