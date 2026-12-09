"""Oráculos de cobertura, carga, fechas y marcas en ambos motores."""
from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.models import Marca, SesionEntrenamiento
from app.services import seguimiento_diario as sd
from conftest import crear_usuario, entrar
from test_evolucion_atleta import db, diario  # noqa: F401
from test_mclean_migracion_pg import isolated_connection  # noqa: F401


def test_cobertura_nominal_y_mediciones_en_padron_actual(client, db):
    inicio = date(2026, 10, 1)
    alta = inicio + timedelta(days=2)
    fin = inicio + timedelta(days=4)
    profe = crear_usuario(db, username="profe_nominal", role="profesor")
    atleta = crear_usuario(db, username="alta_conocida", fecha_alta=alta, categoria="U16")
    otro = crear_usuario(db, username="alta_desconocida", categoria="U16")
    inactivo = crear_usuario(db, username="baja", fecha_alta=inicio, is_active=False)
    posterior = crear_usuario(db, username="posterior", fecha_alta=fin + timedelta(days=1))
    diario(db, atleta, inicio, historico=True, rpe=None, minutos=None)
    diario(db, atleta, alta, rpe=5, minutos=40, horas_sueno=8, sintomas_enfermedad=True)
    diario(db, atleta, fin, rpe=7, minutos=None, horas_sueno=6, hay_molestia=True)
    diario(db, otro, inicio, entreno=False, rpe=None, minutos=None)
    diario(db, inactivo, inicio, rpe=8, minutos=50)
    assert [a.id for a in sd.seleccionar_atletas(db, atleta_ids=[atleta.id, inactivo.id], categoria="U16")] == [atleta.id]
    assert sd.seleccionar_atletas(db, atleta_ids=[]) == []

    entrar(client, profe)
    r = client.get("/estadisticas", params={"desde": inicio, "hasta": fin})
    assert r.status_code == 200
    resumen = r.context["resumen"]
    assert resumen["total_reportes"] == 4
    assert resumen["atletas_dia_posibles"] == 3
    assert resumen["cobertura_registrados"] == 2
    assert resumen["cobertura_pct"] == 66.7
    assert resumen["atletas_sin_denominador"] == 1
    assert [(d["cobertura_registrados"], d["cobertura_esperados"]) for d in resumen["tendencia"]] == [(0, 0), (1, 1), (1, 1)]
    filas = {f["atleta"].id: f for f in resumen["filas_atletas"]}
    assert inactivo.id not in filas
    assert filas[posterior.id]["cobertura"]["esperados"] == 0
    assert filas[otro.id]["cobertura"]["esperados"] is None
    assert filas[otro.id]["carga_registrada"] == 0
    fila = filas[atleta.id]
    assert (fila["reportes"], fila["mclean_registrados"], fila["mclean_suma"]) == (3, 2, 20)
    assert fila["horas_sueno"] == 7.2
    assert (fila["rpe_diario_promedio"], fila["rpe_diario_registrados"]) == (6, 2)
    assert (fila["entreno"], fila["no_entreno"], fila["molestias"], fila["sintomas"]) == (3, 0, 1, 1)
    assert (fila["carga_registrada"], fila["carga_mediciones_pct"], fila["carga_total"]) == (200, 33.3, None)
    assert resumen["cargas"]["registrada"] == 200
    assert resumen["cargas"]["total_periodo"] is None
    assert resumen["cargas"]["grafico"]["puntos"][0]["valor"] == 0

    ficha_baja = client.get(f"/atletas/{inactivo.id}", params={"desde": inicio, "hasta": fin})
    assert ficha_baja.context["resumen_diario"]["cobertura"]["esperados"] is None
    assert ficha_baja.context["resumen_diario"]["indicadores"]["carga_registrada"] == 400
    panel = client.get("/panel", params={"fecha": inicio})
    assert panel.context["total_atletas"] == 1
    assert panel.context["sin_alta_conocida"] == 1


def test_ejes_diarios_y_pagina_fuera_de_rango(client, db):
    inicio = date(2026, 9, 1)
    profe = crear_usuario(db, username="profe_grafico", role="profesor")
    atleta = crear_usuario(db, fecha_alta=inicio)
    dias = [0, 1, 12]
    for i in dias:
        diario(db, atleta, inicio + timedelta(days=i), rpe=5, minutos=40)
    entrar(client, profe)
    fechas = {"desde": inicio, "hasta": inicio + timedelta(days=12)}
    stats = client.get("/estadisticas", params=fechas)
    ficha = client.get(f"/atletas/{atleta.id}", params={**fechas, "pagina": 80})
    assert stats.status_code == ficha.status_code == 200
    assert (ficha.context["pagina_diaria"], ficha.context["paginas_diarias"]) == (1, 1)
    assert len(ficha.context["reportes_diarios"]) == 3
    for grafico in (stats.context["graficos"]["mclean_suma"], ficha.context["graficos_diarios"]["mclean_suma"],
                    ficha.context["resumen_diario"]["cargas"]["grafico"], stats.context["resumen"]["cargas"]["grafico"]):
        a, b, hueco, c = grafico["puntos"]
        assert hueco is None
        assert (b["x"] - a["x"]) / (c["x"] - a["x"]) == pytest.approx(1 / 12, abs=0.00002)
        assert [p["fecha"] for p in (a, b, c)] == [inicio + timedelta(days=i) for i in dias]
        assert len(grafico["segmentos"]) == 1
    for i in range(13, 32):
        diario(db, atleta, inicio + timedelta(days=i))
    ultima = client.get(f"/atletas/{atleta.id}?pagina=80")
    assert ultima.context["pagina_diaria"] == ultima.context["paginas_diarias"] == 2
    assert len(ultima.context["reportes_diarios"]) == 2


def test_carga_completa_desde_el_alta_y_sesiones_aparte(client, db):
    inicio = date(2026, 9, 1)
    alta = inicio + timedelta(days=1)
    fin = inicio + timedelta(days=2)
    atleta = crear_usuario(db, fecha_alta=alta)
    diario(db, atleta, alta, rpe=6, minutos=35)
    diario(db, atleta, fin, entreno=False, rpe=None, minutos=None)
    fila = sd.reportes_del_periodo(db, inicio, fin, [atleta.id])[0]
    fila.sesiones.append(SesionEntrenamiento(orden=1, tipo_entrenamiento="fuerza", duracion_min=100, rpe=9, carga_sesion=900))
    db.commit()
    resumen = sd.resumen_reportes(sd.reportes_del_periodo(db, inicio, fin), [atleta], inicio, fin)
    assert resumen["cargas"]["total_periodo"] == 210
    assert resumen["cargas"]["registrada"] == 210
    assert resumen["filas_atletas"][0]["carga_total"] == 210
    assert resumen["sesiones"]["por_tipo"]["no_especificada"]["carga"] == 900


def test_marcas_orden_unidades_y_sentido_en_ambos_roles(client, db):
    profe = crear_usuario(db, username="profe_marcas", role="profesor")
    atleta = crear_usuario(db)
    inicio = date(2026, 9, 1)
    for clave, valores in {"100m": ["12.00", "11.05", "11.10"], "largo": ["5.00", "5.50"], "decatlon": ["4000", "4500"]}.items():
        for i, valor in enumerate(valores):
            db.add(Marca(atleta_id=atleta.id, prueba=clave, valor=Decimal(valor),
                         fecha=inicio + timedelta(days=12 if clave == "100m" and i == 2 else 0)))
    db.commit()

    for actor, ruta in ((profe, f"/atletas/{atleta.id}"), (atleta, "/mis-datos")):
        entrar(client, actor)
        r = client.get(ruta)
        assert r.status_code == 200
        marcas = {fila["clave"]: fila for fila in r.context["resumen_pruebas"]}
        assert [(t["unidad"], t["decimales"], t["progreso"]) for t in
                (marcas["100m"], marcas["largo"], marcas["decatlon"])] == [("s", 2, 7.5), ("m", 2, 10), ("pts", 0, 12.5)]
        tiempos = marcas["100m"]["marcas"]
        assert [m.valor for m in tiempos] == [Decimal("12"), Decimal("11.05"), Decimal("11.1")]
        assert tiempos[0].id < tiempos[1].id and tiempos[0].fecha == tiempos[1].fecha
        puntos = marcas["100m"]["grafico"]["puntos"]
        assert puntos[0]["x"] == puntos[1]["x"] < puntos[2]["x"]
        assert puntos[1]["etiqueta"] == "11.05 s"
        assert "11.05 s" in r.text and "5.50 m" in r.text and "4.500 pts" in r.text

    assert db.query(Marca).count() == 7
