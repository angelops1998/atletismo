"""Pruebas de mejoras visuales, accesibilidad y comodidad UX (P4)."""
from datetime import date, timedelta
from pathlib import Path
import re

from sqlalchemy import event

from app import tiempo
from app.models import Asistencia
from conftest import crear_usuario, entrar
from test_evolucion_atleta import diario

RAIZ = Path(__file__).resolve().parent.parent
CSS_PATH = RAIZ / "app" / "static" / "css" / "main.css"
JS_PATH = RAIZ / "app" / "static" / "js" / "main.js"


def _sin_eventos_inline(html: str) -> None:
    assert re.search(r"\son[a-z]+\s*=", html, re.I) is None


def test_toggle_password_accesible_sin_js_inline_en_login_cuenta_y_alta(client, db):
    # 1) Login
    r_login = client.get("/auth/login")
    assert r_login.status_code == 200
    _sin_eventos_inline(r_login.text)
    assert 'data-toggle-password="password"' in r_login.text
    assert 'type="button"' in r_login.text
    assert 'aria-pressed="false"' in r_login.text
    assert 'aria-label="Mostrar contraseña"' in r_login.text

    # 2) Cuenta (los tres campos de contraseña)
    atleta = crear_usuario(db, username="atl_ux_pw", full_name="Atleta Password")
    entrar(client, atleta)
    r_cuenta = client.get("/cuenta")
    assert r_cuenta.status_code == 200
    _sin_eventos_inline(r_cuenta.text)
    for campo in ("actual", "nueva", "repetir"):
        assert f'data-toggle-password="{campo}"' in r_cuenta.text
    assert r_cuenta.text.count('aria-pressed="false"') >= 3

    # 3) Alta de atleta (contraseña provisoria)
    profe = crear_usuario(db, username="profe_ux_pw", role="profesor")
    entrar(client, profe)
    r_alta = client.get("/atletas/nuevo")
    assert r_alta.status_code == 200
    _sin_eventos_inline(r_alta.text)
    assert 'data-toggle-password="password"' in r_alta.text
    assert 'aria-pressed="false"' in r_alta.text
    assert 'aria-label="Mostrar contraseña provisoria"' in r_alta.text

    js = JS_PATH.read_text(encoding="utf-8")
    assert "[data-toggle-password]" in js
    assert "aria-pressed" in js


def test_mis_datos_historial_descendente_graficos_ascendentes_y_asistencia_por_periodo(client, db):
    atleta = crear_usuario(db, username="atl_ux_datos", full_name="Lucía Evolución")
    hoy = tiempo.hoy()
    d_viejo = hoy - timedelta(days=20)
    d_medio = hoy - timedelta(days=4)
    d_reciente = hoy - timedelta(days=1)

    diario(db, atleta, d_viejo, rpe=5, minutos=30)
    diario(db, atleta, d_medio, rpe=6, minutos=40)
    diario(db, atleta, d_reciente, rpe=8, minutos=50)

    # Asistencias: 2 en los últimos 7 días (1 presente, 1 ausente -> 50%) + 2 más antiguas (2 presentes -> total 3/4 = 75%)
    db.add_all([
        Asistencia(atleta_id=atleta.id, fecha=hoy - timedelta(days=25), estado="presente"),
        Asistencia(atleta_id=atleta.id, fecha=hoy - timedelta(days=15), estado="presente"),
        Asistencia(atleta_id=atleta.id, fecha=hoy - timedelta(days=3), estado="presente"),
        Asistencia(atleta_id=atleta.id, fecha=hoy - timedelta(days=1), estado="ausente"),
    ])
    db.commit()
    entrar(client, atleta)

    sql_ejecutado: list[str] = []

    def registrar_sql(_conn, _cursor, statement, _parameters, _context, _executemany):
        sql_ejecutado.append(statement)

    motor = db.get_bind().engine
    event.listen(motor, "before_cursor_execute", registrar_sql)
    try:
        r7 = client.get("/mis-datos?dias=7")
        r30 = client.get("/mis-datos?dias=30")
    finally:
        event.remove(motor, "before_cursor_execute", registrar_sql)

    assert r7.status_code == 200 and r30.status_code == 200
    assert [s for s in sql_ejecutado if "partes_semanales" in s.lower()] == []

    # Gráficos siguen en orden cronológico ascendente
    puntos_mclean = [p for p in r30.context["periodo"]["graficos"]["mclean"]["puntos"] if p is not None]
    assert [p["fecha"] for p in puntos_mclean] == [d_viejo, d_medio, d_reciente]

    # Historial renderizado en HTML va en orden descendente (más reciente primero)
    fechas_html = re.findall(r'<time datetime="(\d{4}-\d{2}-\d{2})">', r30.text)
    assert fechas_html == [d_reciente.isoformat(), d_medio.isoformat(), d_viejo.isoformat()]

    # Clases móviles y data-label para tarjetas responsivas sin perder tabla-sticky-primera
    assert "tabla-historial-movil" in r30.text
    assert "tabla-sticky-primera" in r30.text
    assert 'data-label="Bienestar"' in r30.text
    assert 'data-label="Carga diaria"' in r30.text

    # Asistencia por período 7 días vs 30 días + total histórico
    assert r7.context["asistencia_periodo"] == {
        "presentes": 1, "ausentes": 1, "justificados": 0, "tomadas": 2, "pct": 50,
    }
    assert "Últimos 7 días" in r7.text
    assert "50%" in r7.text
    assert "1 de 2 listas" in r7.text
    assert "Total histórico" in r7.text
    assert "75%" in r7.text

    assert r30.context["asistencia_periodo"]["pct"] == 75
    assert r30.context["asistencia_periodo"]["tomadas"] == 4
    assert "Últimos 30 días" in r30.text


def test_ficha_atleta_oculta_bloque_historico_1_10_cuando_esta_vacio(client, db):
    profe = crear_usuario(db, username="profe_ux_ficha", role="profesor")
    a_mclean = crear_usuario(db, username="atl_solo_mclean", full_name="Solo McLean")
    a_hist = crear_usuario(db, username="atl_con_hist", full_name="Con Histórico")
    hoy = tiempo.hoy()

    diario(db, a_mclean, hoy, rpe=6, minutos=45)
    diario(db, a_hist, hoy, historico=True, rpe=5, minutos=35)
    db.commit()
    entrar(client, profe)

    r_mclean = client.get(f"/atletas/{a_mclean.id}")
    assert r_mclean.status_code == 200
    assert "Registros diarios previos · escala 1–10" not in r_mclean.text

    r_hist = client.get(f"/atletas/{a_hist.id}")
    assert r_hist.status_code == 200
    assert "Registros diarios previos · escala 1–10" in r_hist.text


def test_estadisticas_tabla_unificada_nota_desplegable_y_separacion_historica(client, db):
    profe = crear_usuario(db, username="profe_ux_est", role="profesor")
    inicio = date(2026, 11, 10)
    fin = date(2026, 11, 14)
    a1 = crear_usuario(db, username="est_u1", full_name="Valentina Unificada", fecha_alta=inicio)
    diario(db, a1, inicio, rpe=7, minutos=50, hay_molestia=True, molestia_zona=["rodillas"], molestia_dolor=4)
    diario(db, a1, fin, entreno=False, rpe=None, minutos=None, sintomas_enfermedad=True)
    db.commit()
    entrar(client, profe)

    r_solo_mclean = client.get("/estadisticas", params={"desde": inicio.isoformat(), "hasta": fin.isoformat()})
    assert r_solo_mclean.status_code == 200
    html = r_solo_mclean.text
    _sin_eventos_inline(html)

    # Nota metodológica colapsada en <details class="nota-desplegable">
    assert re.search(r'<details class="nota-desplegable[^"]*">', html) is not None
    # Tabla unificada con cobertura, McLean, sueño, RPE, carga UA e incidencias en la misma fila
    assert "Resumen unificado por atleta" in html
    assert f'href="/atletas/{a1.id}?desde={inicio.isoformat()}&amp;hasta={fin.isoformat()}"' in html or (
        f'href="/atletas/{a1.id}?desde={inicio.isoformat()}&hasta={fin.isoformat()}"' in html
    )
    assert "Molestias: 1" in html
    assert "Síntomas: 1" in html
    # Sin partes históricos 1-10 -> oculta bloques históricos vacíos
    assert "Datos históricos por atleta (escala 1–10 y sesiones históricas)" not in html
    assert "Bienestar histórico promedio · escala 1–10" not in html

    # Al agregar un parte histórico 1-10, aparecen separados
    diario(db, a1, inicio + timedelta(days=2), historico=True, rpe=5, minutos=30)
    r_con_hist = client.get("/estadisticas", params={"desde": inicio.isoformat(), "hasta": fin.isoformat()})
    assert r_con_hist.status_code == 200
    assert "Datos históricos por atleta (escala 1–10 y sesiones históricas)" in r_con_hist.text
    assert "Bienestar histórico promedio · escala 1–10" in r_con_hist.text


def test_atletas_filtros_avanzados_colapsables_y_contador(client, db):
    profe = crear_usuario(db, username="profe_ux_atl", role="profesor")
    crear_usuario(db, username="atl_ux_1", full_name="Tomás Padrón", categoria="Juveniles")
    db.commit()
    entrar(client, profe)

    # Sin filtros secundarios: <details class="filtros-avanzados"> cerrado y búsqueda/fecha visibles
    r_base = client.get("/atletas")
    assert r_base.status_code == 200
    _sin_eventos_inline(r_base.text)
    assert '<details class="filtros-avanzados">' in r_base.text
    assert 'id="buscar-atleta"' in r_base.text
    assert 'id="fecha-atletas"' in r_base.text

    # Con 2 filtros secundarios: abierto automáticamente con badge "2 activos"
    r_filt = client.get("/atletas", params={"categoria": "Juveniles", "cuota": "sin_cuota"})
    assert r_filt.status_code == 200
    assert '<details class="filtros-avanzados" open>' in r_filt.text
    assert "2 activos" in r_filt.text


def test_asistencia_kpis_con_atributos_actualizacion_viva_sin_js_inline(client, db):
    profe = crear_usuario(db, username="profe_ux_asist", role="profesor")
    crear_usuario(db, username="atl_ux_asist", full_name="Martina Lista")
    db.commit()
    entrar(client, profe)

    r = client.get("/asistencia")
    assert r.status_code == 200
    html = r.text
    _sin_eventos_inline(html)
    assert 'data-asistencia-kpis' in html
    assert 'aria-live="polite"' in html
    assert 'data-asistencia-form' in html
    for clave in ("presente", "ausente", "justificado", "sin_marcar"):
        assert f'data-asistencia-kpi="{clave}"' in html
    assert html.count("data-kpi-valor") == 4
    assert "data-todos-presentes" in html

    js = JS_PATH.read_text(encoding="utf-8")
    assert "data-asistencia-kpis" in js
    assert "actualizarKpisAsistencia" in js


def test_css_contraste_globo_escalas_moviles_y_reglas_impresion():
    css = CSS_PATH.read_text(encoding="utf-8")

    # 1) Contraste WCAG AA en .rail nav a .globo usa var(--brand-crimson) y no var(--mal)
    m_globo = re.search(r"\.rail\s+nav\s+a\s+\.globo\s*\{[^}]*\}", css, re.S)
    assert m_globo is not None
    assert "var(--brand-crimson)" in m_globo.group(0)
    assert "var(--mal)" not in m_globo.group(0)

    # 2) Escalas legibles en móvil (>= 11px)
    m_escala_txt = re.search(r"\.escala\s+label\s+\.txt\s*\{[^}]*font-size:\s*([0-9.]+)px", css, re.S)
    assert m_escala_txt is not None and float(m_escala_txt.group(1)) >= 11.0
    m_rpe_txt = re.search(r"\.escala-rpe\s+label\s+\.txt\s*\{[^}]*font-size:\s*([0-9.]+)px", css, re.S)
    assert m_rpe_txt is not None and float(m_rpe_txt.group(1)) >= 11.0

    # 3) Reglas @media print ocultan controles de navegación/filtros/impresión
    m_print = re.search(r"@media\s+print\s*\{.*?\n\}", css, re.S)
    assert m_print is not None
    bloque_print = m_print.group(0)
    for selector in (
        ".filtros-panel",
        ".ficha-indice",
        ".comparar-selector",
        ".barra-acciones",
        "[data-imprimir]",
        ".filtros-avanzados",
    ):
        assert selector in bloque_print

    # 4) Regla móvil <700px para historial de /mis-datos desactiva sticky invasivo
    assert "@media (max-width: 699px)" in css
    assert ".tabla-historial-movil" in css

    # 5) Elementos ocultos progresivamente respetan el atributo [hidden]
    assert ".item[hidden]" in css
    assert ".filtro-lista-dia[hidden]" in css


def test_parte_presets_tiempos_entrenamiento_sueno_y_progreso_sin_js_inline(client, db):
    atleta = crear_usuario(db, username="atl_ux_presets", full_name="Camila Presets")
    hoy = tiempo.hoy()
    # Registro previo con duración no estándar (105 min) para comprobar sugerencia dinámica "Último"
    diario(db, atleta, hoy - timedelta(days=1), rpe=7, minutos=105, tipo_entrenamiento_diario="velocidad")
    db.commit()
    entrar(client, atleta)

    r = client.get("/parte")
    assert r.status_code == 200
    html = r.text
    _sin_eventos_inline(html)

    # Presets de duración incluyendo 60 min y 90 min + ajustes +/-15 y botón "Último: 105 min"
    for mins in (30, 45, 60, 75, 90, 120):
        assert f'data-preset-target="duracion_total_min" data-preset-valor="{mins}"' in html
        assert f">{mins} min</button>" in html
    assert 'data-preset-target="duracion_total_min" data-preset-valor="105"' in html
    assert "Último: 105 min" in html
    assert "Velocidad · 105 min" in html
    assert 'data-preset-target="duracion_total_min" data-preset-delta="-15"' in html
    assert 'data-preset-target="duracion_total_min" data-preset-delta="15"' in html

    # Presets de horas de sueño + ajustes +/-0.5
    for horas in ("6", "7", "7.5", "8", "9"):
        assert f'data-preset-target="horas_sueno" data-preset-valor="{horas}"' in html
    assert 'data-preset-target="horas_sueno" data-preset-delta="-0.5"' in html
    assert 'data-preset-target="horas_sueno" data-preset-delta="0.5"' in html

    # Tipo de entrenamiento como radios táctiles de un toque
    for codigo in ("aerobico", "lactico", "velocidad", "fuerza"):
        assert f'type="radio" id="tipo_entrenamiento_{codigo}" name="tipo_entrenamiento_diario"' in html

    # Indicador de avance progresivo
    assert "data-progreso-parte" in html
    assert "data-progreso-barra" in html

    js = JS_PATH.read_text(encoding="utf-8")
    assert "[data-preset-target]" in js
    assert "[data-progreso-parte]" in js


def test_inicio_atleta_muestra_tira_semanal_y_acceso_pendiente(client, db):
    hoy = tiempo.hoy()
    atleta = crear_usuario(
        db,
        username="atl_ux_inicio",
        full_name="Mateo Constancia",
        fecha_alta=hoy - timedelta(days=10),
    )
    # Carga hoy pero deja pendiente ayer
    diario(db, atleta, hoy, rpe=6, minutos=60, tipo_entrenamiento_diario="aerobico")
    db.commit()
    entrar(client, atleta)

    r = client.get("/inicio")
    assert r.status_code == 200
    html = r.text
    _sin_eventos_inline(html)
    assert "Constancia semanal" in html
    assert "1/7" in html
    assert 'class="tira-semana"' in html
    ayer = hoy - timedelta(days=1)
    assert f'/parte?fecha={ayer.isoformat()}' in html
    assert "Completar día pendiente" in html


def test_panel_pulso_del_dia_filtro_instantaneo_y_recordatorio_entrenador(client, db):
    profe = crear_usuario(db, username="profe_ux_panel", role="profesor")
    hoy = tiempo.hoy()
    a1 = crear_usuario(db, username="atl_p1", full_name="Sofía Entreno", fecha_alta=hoy - timedelta(days=5))
    a2 = crear_usuario(db, username="atl_p2", full_name="Bruno Descanso", fecha_alta=hoy - timedelta(days=5))
    a3 = crear_usuario(db, username="atl_p3", full_name="Elena Pendiente", fecha_alta=hoy - timedelta(days=5))
    diario(db, a1, hoy, rpe=8, minutos=90, tipo_entrenamiento_diario="fuerza")
    diario(db, a2, hoy, entreno=False, rpe=None, minutos=None)
    db.commit()
    entrar(client, profe)

    r = client.get("/panel", params={"fecha": hoy.isoformat()})
    assert r.status_code == 200
    html = r.text
    _sin_eventos_inline(html)

    # Pulso del entrenamiento del día (90 min, RPE 8.0/10, Carga 720 UA)
    assert "Pulso del entrenamiento del día" in html
    assert "Duración media: 90 min" in html
    assert "RPE medio: 8.0/10" in html
    assert "Carga media: 720 UA" in html

    # Controles progresivos de filtro instantáneo en /panel
    assert 'data-lista-filtrable="reportes-dia"' in html
    assert 'data-filtro-estado="entreno"' in html
    assert 'data-filtro-estado="descanso"' in html
    assert 'data-filtro-estado="incidencia"' in html
    assert "data-filtro-buscar" in html

    # Botón para copiar recordatorio de pendientes
    assert "Copiar recordatorio" in html
    assert "data-copiar-texto=" in html
    assert "Elena Pendiente" in html

    js = JS_PATH.read_text(encoding="utf-8")
    assert "[data-lista-filtrable]" in js
    assert "[data-copiar-texto]" in js


def test_atletas_atajos_rapidos_y_asistencia_acciones_masivas(client, db):
    profe = crear_usuario(db, username="profe_ux_atajos", role="profesor")
    crear_usuario(db, username="atl_ux_atajo", full_name="Diego Rápido")
    db.commit()
    entrar(client, profe)

    r_atl = client.get("/atletas")
    assert r_atl.status_code == 200
    _sin_eventos_inline(r_atl.text)
    assert 'class="atajos-rapidos-atletas"' in r_atl.text
    for filtro in ("estado_parte=pendiente", "molestia=si", "sintomas=si", "cuota=debe"):
        assert filtro in r_atl.text

    r_asist = client.get("/asistencia")
    assert r_asist.status_code == 200
    _sin_eventos_inline(r_asist.text)
    assert "data-todos-presentes" in r_asist.text
    assert "data-resto-ausente" in r_asist.text
    assert "data-limpiar-asistencia" in r_asist.text

    js = JS_PATH.read_text(encoding="utf-8")
    assert "[data-resto-ausente]" in js
    assert "[data-limpiar-asistencia]" in js
