"""Regresiones del rediseño administrativo ATL-IMP-04 en SQLite y PostgreSQL."""
from datetime import date, timedelta
from decimal import Decimal
import re

import pytest

from app import tiempo
from app.models import Marca, Pago, ParteDiaria
from conftest import crear_usuario, entrar
from test_evolucion_atleta import db, diario  # noqa: F401
from test_mclean_migracion_pg import isolated_connection  # noqa: F401


def test_panel_no_duplica_incidencias_separa_finanzas_y_respeta_fecha_futura(client, db):
    profe = crear_usuario(db, username="profe_p4", role="profesor")
    hoy = tiempo.hoy()
    con_ambas = crear_usuario(db, username="ambas", full_name="Zoe Incidencias", fecha_alta=hoy - timedelta(days=5))
    descanso = crear_usuario(db, username="descanso", full_name="Bruno Descanso", fecha_alta=hoy - timedelta(days=5))
    sin_alta = crear_usuario(db, username="sinalta", full_name="Lucas SinAlta", fecha_alta=None)
    pre_alta = crear_usuario(db, username="prealta", full_name="Ana PreAlta", fecha_alta=hoy + timedelta(days=1))
    baja = crear_usuario(db, username="baja", full_name="Diego Baja", is_active=False, fecha_alta=hoy - timedelta(days=5))

    diario(db, con_ambas, hoy, rpe=6, minutos=40, hay_molestia=True,
           molestia_zona=["rodillas"], molestia_dolor=7, afecta_entrenamiento=2,
           sintomas_enfermedad=True, detalle_sintomas="Fiebre")
    diario(db, descanso, hoy, entreno=False, rpe=None, minutos=None)
    diario(db, baja, hoy, rpe=5, minutos=30)
    db.commit()
    entrar(client, profe)

    resp = client.get("/panel", params={"fecha": hoy.isoformat()})
    assert resp.status_code == 200
    html = resp.text

    # Un solo reporte de incidencia para Zoe aunque tenga molestia + síntomas
    assert len(re.findall(r'class="card reporte-resumen reporte-alerta"', html)) == 1
    assert "Zoe Incidencias" in html
    assert "Molestia · 7/10" in html and "Síntomas" in html
    assert "Descanso registrado (0 UA)" in html
    assert "Alta desconocida" in html
    assert "Ana PreAlta" not in html
    assert "Diego Baja" not in html
    assert "Finanzas del club" in html

    # Fecha futura: no marca atletas activos como partes pendientes
    futura = hoy + timedelta(days=2)
    resp_futura = client.get("/panel", params={"fecha": futura.isoformat()})
    assert resp_futura.status_code == 200
    assert resp_futura.context["es_fecha_futura"] is True
    assert resp_futura.context["sin_cargar"] == []
    assert "Fecha futura" in resp_futura.text
    assert "Sin parte diario para" not in resp_futura.text


def test_padron_filtros_combinables_y_alcance_temporal(client, db):
    profe = crear_usuario(db, username="profe_f4", role="profesor")
    hoy = tiempo.hoy()
    a1 = crear_usuario(db, username="a1_f4", full_name="Lucía Filtro", categoria="Juveniles",
                       fecha_alta=hoy - timedelta(days=10), cuota_mensual=Decimal("150"), cobro_desde=hoy.replace(day=1))
    a2 = crear_usuario(db, username="a2_f4", full_name="Mateo Filtro", categoria="Mayores",
                       fecha_alta=hoy - timedelta(days=10), cuota_mensual=Decimal("150"), cobro_desde=hoy.replace(day=1))
    a3 = crear_usuario(db, username="a3_f4", full_name="Camila PreAlta", categoria="Juveniles",
                       fecha_alta=hoy + timedelta(days=2))
    a4 = crear_usuario(db, username="a4_f4", full_name="Sofía Baja", categoria="Juveniles",
                       is_active=False, fecha_alta=hoy - timedelta(days=10))

    diario(db, a1, hoy, entreno=True, rpe=7, minutos=50, hay_molestia=True, molestia_zona=["tobillo"], molestia_dolor=4)
    diario(db, a2, hoy, entreno=False, rpe=None, minutos=None, sintomas_enfermedad=True)
    db.add(Pago(atleta_id=a1.id, periodo=hoy.replace(day=1), monto=Decimal("150"), fecha_pago=hoy, metodo="efectivo"))
    db.commit()
    entrar(client, profe)

    # Juveniles + al día + con molestia -> solo Lucía
    r1 = client.get("/atletas", params={
        "fecha": hoy.isoformat(), "categoria": "Juveniles", "cuota": "al_dia", "molestia": "si",
    })
    assert r1.status_code == 200
    assert "Lucía Filtro" in r1.text
    assert "Mateo Filtro" not in r1.text and "Camila PreAlta" not in r1.text

    # Descanso + síntomas + con deuda -> solo Mateo
    r2 = client.get("/atletas", params={
        "fecha": hoy.isoformat(), "estado_parte": "descanso", "sintomas": "si", "cuota": "debe",
    })
    assert r2.status_code == 200
    assert "Mateo Filtro" in r2.text and "Lucía Filtro" not in r2.text

    # Camila tiene alta posterior a hoy -> no aparece como pendiente, sí en no_aplica
    r_pend = client.get("/atletas", params={"fecha": hoy.isoformat(), "estado_parte": "pendiente"})
    assert "Camila PreAlta" not in r_pend.text
    r_na = client.get("/atletas", params={"fecha": hoy.isoformat(), "estado_parte": "no_aplica"})
    assert "Camila PreAlta" in r_na.text
    assert "No aplica (alta" in r_na.text

    # Estado todos incluye dados de baja
    r_todos = client.get("/atletas", params={"fecha": hoy.isoformat(), "estado": "todos"})
    assert "Sofía Baja" in r_todos.text and "Lucía Filtro" in r_todos.text

    # Fecha futura -> ningún pendiente
    r_fut = client.get("/atletas", params={"fecha": (hoy + timedelta(days=3)).isoformat(), "estado_parte": "pendiente"})
    assert r_fut.context["filas"] == []


def test_ficha_sin_duplicacion_visual_y_detalle_seleccionado(client, db):
    profe = crear_usuario(db, username="profe_ficha4", role="profesor")
    atleta = crear_usuario(db, username="atl_ficha4", full_name="Valeria Ficha",
                           observaciones_medicas="Control rodilla derecha", contacto_emergencia="Madre 70000001")
    hoy = tiempo.hoy()
    p1 = diario(db, atleta, hoy - timedelta(days=1), rpe=5, minutos=30)
    p2 = diario(db, atleta, hoy, rpe=7, minutos=45)
    db.commit()
    p1_id = db.query(ParteDiaria).filter_by(atleta_id=atleta.id).order_by(ParteDiaria.fecha).first().id
    entrar(client, profe)

    r = client.get(f"/atletas/{atleta.id}", params={"dias": "7", "detalle": str(p1_id)})
    assert r.status_code == 200
    html = r.text
    for sec in ("sec-resumen", "sec-bienestar", "sec-entrenamiento", "sec-historial",
                "sec-marcas", "sec-asistencia", "sec-administracion"):
        assert f'id="{sec}"' in html
    assert "Control rodilla derecha" in html
    assert "solo-escritorio" in html and "solo-movil" in html
    assert html.count("detalle-seleccionado") == 1


def test_estadisticas_tematicas_y_comparacion_multiatleta(client, db):
    profe = crear_usuario(db, username="profe_comp", role="profesor")
    fin = date(2026, 11, 20)
    inicio = fin - timedelta(days=6)
    atletas = []
    for idx, cat in enumerate(("Juveniles", "Juveniles", "Mayores", "Mayores", "Mayores"), start=1):
        a = crear_usuario(db, username=f"comp_{idx}", full_name=f"Atleta Comp {idx}",
                          categoria=cat, fecha_alta=inicio)
        atletas.append(a)
    # 1..4 McLean, 5 con histórico 1-10 para validar separación de escalas
    diario(db, atletas[0], inicio, rpe=6, minutos=40)
    diario(db, atletas[0], fin, entreno=False, rpe=None, minutos=None)
    diario(db, atletas[1], inicio + timedelta(days=2), rpe=8, minutos=50)
    diario(db, atletas[2], fin, historico=True, rpe=5, minutos=30)
    db.commit()
    entrar(client, profe)

    # Presets y filtro por categoría
    r_cat = client.get("/estadisticas", params={"desde": inicio.isoformat(), "hasta": fin.isoformat(), "categoria": "Juveniles"})
    assert r_cat.status_code == 200
    assert r_cat.context["resumen"]["atletas_activos"] == 2
    assert {f["atleta"].nombre for f in r_cat.context["resumen"]["filas_atletas"]} == {"Atleta Comp 1", "Atleta Comp 2"}
    detalles = r_cat.text.split("Datos detallados", 1)[1]
    assert "Atleta Comp 1" in detalles and "Atleta Comp 3" not in detalles
    # Tabla gigante de 28 columnas eliminada: encabezados por vistas temáticas
    assert "Cobertura, actividad e incidencias" in r_cat.text
    assert "Bienestar McLean por atleta" in r_cat.text
    assert "Carga diaria (UA) y RPE por atleta" in r_cat.text

    # Comparación de 5 atletas recorta a 4 con aviso y separa histórico 1-10
    r_comp = client.get("/estadisticas", params=[
        ("desde", inicio.isoformat()),
        ("hasta", fin.isoformat()),
        *[("comparar", str(a.id)) for a in atletas],
    ])
    assert r_comp.status_code == 200
    assert len(r_comp.context["comparar_atletas"]) == 4
    assert r_comp.context["error_comparacion"] is not None
    assert "Comparación de atletas (4/4)" in r_comp.text
    assert "Comparación · Suma McLean" in r_comp.text
    assert "Comparación · Carga diaria (UA)" in r_comp.text
    assert "Comparación · Sueño histórico (separado)" in r_comp.text
    assert r_comp.context["comparacion_series"]["graficos"]["carga"]["tiene_datos"] is True


def test_menu_mas_sin_aria_expanded_estatico(client, db):
    profe = crear_usuario(db, username="profe_menu_sin_js", role="profesor")
    entrar(client, profe)
    html = client.get("/panel").text
    resumen = re.search(r'<details class="tabbar-mas" id="menu-mas">.*?</summary>', html, re.S)
    assert resumen is not None
    assert "aria-expanded=" not in resumen.group(0)


def test_integracion_pg_panel_filtros_y_comparacion(client, db):
    """Ejecuta en SQLite y PostgreSQL descartable (@pytest.mark.pg vía fixture db)."""
    profe = crear_usuario(db, username="profe_pg4", role="profesor")
    fin = tiempo.hoy()
    inicio = fin - timedelta(days=5)
    a1 = crear_usuario(db, username="pg_a1", full_name="Corredor PG 1", categoria="Juveniles", fecha_alta=inicio)
    a2 = crear_usuario(db, username="pg_a2", full_name="Corredor PG 2", categoria="Juveniles", fecha_alta=None)
    diario(db, a1, inicio, rpe=5, minutos=40)
    diario(db, a1, fin, entreno=False, rpe=None, minutos=None)
    diario(db, a2, fin, rpe=7, minutos=None)  # carga incompleta
    db.add(Marca(atleta_id=a1.id, fecha=fin, prueba="100m", valor=Decimal("11.40")))
    db.commit()
    entrar(client, profe)

    assert client.get("/panel", params={"fecha": fin.isoformat()}).status_code == 200
    r_atl = client.get("/atletas", params={"fecha": fin.isoformat(), "categoria": "Juveniles", "estado_parte": "cargado"})
    assert r_atl.status_code == 200 and "Corredor PG 1" in r_atl.text and "Corredor PG 2" in r_atl.text
    r_est = client.get("/estadisticas", params=[
        ("desde", inicio.isoformat()), ("hasta", fin.isoformat()),
        ("categoria", "Juveniles"), ("comparar", str(a1.id)), ("comparar", str(a2.id)),
    ])
    assert r_est.status_code == 200
    assert r_est.context["comparacion_series"]["graficos"]["mclean_suma"]["tiene_datos"] is True
    assert r_est.context["resumen"]["atletas_sin_denominador"] == 1
