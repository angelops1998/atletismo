"""Verificaciones de componentes UI compartidos, navegación y gráficos (ATL-IMP-02)."""
from datetime import date, timedelta
import re

from app import tiempo
from app.models.parte_diaria import ParteDiaria
from app.services import grafico
from conftest import crear_usuario, entrar


def test_navegacion_profesor_consistente_escritorio_y_movil(client, db):
    profe = crear_usuario(db, username="profe_ui", role="profesor")
    entrar(client, profe)

    for ruta in ("/panel", "/atletas", "/asistencia", "/marcas", "/pagos", "/estadisticas", "/cuenta"):
        resp = client.get(ruta)
        assert resp.status_code == 200
        html = resp.text
        assert 'class="skip-link"' in html
        assert 'id="contenido-principal"' in html
        assert 'class="menu-movil"' not in html

        rail = re.search(r'<aside class="rail">.*?</aside>', html, re.S)
        tabbar = re.search(r'<nav class="tabbar"[^>]*>.*?</nav>', html, re.S)
        assert rail and tabbar
        rail_html = rail.group(0)
        tabbar_html = tabbar.group(0)

        for etiqueta in ("Panel", "Atletas", "Asistencia", "Marcas", "Pagos", "Estadísticas", "Cuenta"):
            assert etiqueta in rail_html
        for etiqueta in ("Panel", "Atletas", "Asistencia", "Marcas", "Más", "Estadísticas", "Pagos", "Cuenta", "Ver la página del club", "Cerrar sesión"):
            assert etiqueta in tabbar_html
        assert ">Lista<" not in tabbar_html
        assert ">Datos<" not in tabbar_html


def test_navegacion_atleta_consistente_y_acceso_club_en_cuenta(client, db):
    atleta = crear_usuario(db, username="atleta_ui", role="atleta")
    entrar(client, atleta)

    for ruta in ("/inicio", "/parte", "/mis-datos", "/cuenta"):
        resp = client.get(ruta)
        assert resp.status_code == 200
        html = resp.text
        assert 'class="menu-movil"' not in html

        rail = re.search(r'<aside class="rail">.*?</aside>', html, re.S)
        tabbar = re.search(r'<nav class="tabbar"[^>]*>.*?</nav>', html, re.S)
        assert rail and tabbar
        for etiqueta in ("Inicio", "Mi parte", "Evolución", "Cuenta"):
            assert etiqueta in rail.group(0)
            assert etiqueta in tabbar.group(0)
        assert ">Mi evolución<" not in rail.group(0)

    cuenta_html = client.get("/cuenta").text
    assert "Ver la página del club" in cuenta_html
    assert "Cerrar sesión" in cuenta_html


def test_graficos_sin_deformacion_con_ceros_ausencias_y_sin_fechas_inventadas(client, db):
    atleta = crear_usuario(db, username="atleta_graf", role="atleta")
    hoy = tiempo.hoy()
    db.add(ParteDiaria(
        atleta_id=atleta.id, fecha=hoy - timedelta(days=2),
        version_cuestionario="mclean_1_5", mclean_sueno=4, mclean_fatiga=4,
        mclean_dolor_muscular=4, mclean_estres=4, mclean_animo=4,
        horas_sueno=8, entreno_hoy=False,
    ))
    db.add(ParteDiaria(
        atleta_id=atleta.id, fecha=hoy,
        version_cuestionario="mclean_1_5", mclean_sueno=3, mclean_fatiga=3,
        mclean_dolor_muscular=4, mclean_estres=3, mclean_animo=4,
        horas_sueno=7, entreno_hoy=True, rpe_diario=5, duracion_total_min=40,
        tipo_entrenamiento_diario="aerobico",
    ))
    db.commit()
    entrar(client, atleta)

    html = client.get("/mis-datos?dias=7").text
    assert 'preserveAspectRatio="none"' not in html
    assert "grafico-eje-y" in html
    assert "g-punto-cero" in html
    assert "aria-label=" in html
    assert "tabla-responsiva" in html
    assert "tabla-sticky-primera" in html

    serie_barras = grafico.barras([0, None, 120], etiquetas=["Ene", "Feb", "Mar"])
    assert serie_barras["tiene_datos"] is True
    assert serie_barras["barras"][0]["es_cero"] is True
    assert serie_barras["barras"][0]["vacia"] is False
    assert serie_barras["barras"][1]["vacia"] is True
    assert serie_barras["barras"][1]["es_cero"] is False

    sin_fechas = grafico.linea([10, None, 0], minimo=0, maximo=20)
    assert sin_fechas["tiene_fechas"] is False
    assert sin_fechas["fecha_min"] is None
    assert sin_fechas["puntos"][2]["es_cero"] is True

    vacio = grafico.linea([None, None])
    assert vacio["tiene_datos"] is False


def test_estadisticas_muestra_fechas_reales_del_grafico(client, db):
    profe = crear_usuario(db, username="profe_stat", role="profesor")
    atleta = crear_usuario(db, username="atleta_stat")
    dia = date(2026, 11, 14)
    db.add(ParteDiaria(
        atleta_id=atleta.id, fecha=dia,
        version_cuestionario="mclean_1_5", mclean_sueno=4, mclean_fatiga=3,
        mclean_dolor_muscular=4, mclean_estres=4, mclean_animo=5,
        horas_sueno=8, entreno_hoy=True, rpe_diario=6, duracion_total_min=45,
        tipo_entrenamiento_diario="velocidad",
    ))
    db.commit()
    entrar(client, profe)

    html = client.get("/estadisticas", params={"desde": dia.isoformat(), "hasta": dia.isoformat()}).text
    assert 'preserveAspectRatio="none"' not in html
    assert "Orden cronológico" not in html
    assert "14 de noviembre" in html


def test_formularios_parte_sin_mojibake_y_con_labels(client, db):
    atleta_mclean = crear_usuario(db, username="atleta_mclean")
    entrar(client, atleta_mclean)
    html_mclean = client.get("/parte").text
    assert 'for="molestia_zona_otra"' in html_mclean
    assert 'for="comentarios"' in html_mclean

    atleta_hist = crear_usuario(db, username="atleta_hist")
    db.add(ParteDiaria(
        atleta_id=atleta_hist.id, fecha=tiempo.hoy(),
        version_cuestionario="historico_1_10", sueno_calidad=7, fatiga=4,
        dolor_muscular=3, estres=4, animo=8, horas_sueno=7.5, entreno_hoy=False,
    ))
    db.commit()
    entrar(client, atleta_hist)
    html_hist = client.get("/parte").text
    assert "Â¿" not in html_hist
    assert "Ã©" not in html_hist
    assert "¿Entrenaste ese día?" in html_hist
