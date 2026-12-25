"""Tests de exportación semanal/periódica CSV e impresión progresiva."""
from __future__ import annotations

import csv
from datetime import date, datetime, timedelta
from decimal import Decimal
import html
import io
import re

from sqlalchemy import event

from app import tiempo
from app.models.asistencia import Asistencia
from app.models.parte import ParteSemanal
from app.models.parte_diaria import ParteDiaria
from app.services import exportacion_semanal as exp
from conftest import crear_usuario, entrar


def _leer_csv(resp, *, delimitador: str = ";") -> tuple[list[str], list[list[str]]]:
    assert resp.content.startswith(b"\xef\xbb\xbf")
    texto = resp.content.decode("utf-8-sig")
    filas = list(csv.reader(io.StringIO(texto), delimiter=delimitador))
    assert filas, "El CSV debe contener al menos la fila de encabezados."
    return filas[0], filas[1:]


def _fijar_fecha(monkeypatch, dt: datetime) -> None:
    monkeypatch.setattr(tiempo, "ahora", lambda: dt)


def test_permisos_exportacion_anonimo_y_atleta(client, db):
    atleta = crear_usuario(db, username="atl_perm", full_name="Atleta Permiso")

    # Anónimo -> redirige a login en ambos endpoints
    for url in ("/estadisticas/exportar", f"/atletas/{atleta.id}/exportar"):
        r = client.get(url, follow_redirects=False)
        assert r.status_code == 302
        assert r.headers["location"].startswith("/auth/login")

    # Atleta -> 403 en ambos endpoints y no recibe CSV
    entrar(client, atleta)
    for url in (
        "/estadisticas/exportar?tipo=resumen",
        "/estadisticas/exportar?tipo=diario",
        f"/atletas/{atleta.id}/exportar",
        f"/atletas/{atleta.id}/exportar?tipo=resumen",
    ):
        r = client.get(url, follow_redirects=False)
        assert r.status_code == 403
        assert "text/csv" not in r.headers.get("content-type", "")


def test_exportar_atleta_inexistente_o_profesor_devuelve_404(client, db):
    profe = crear_usuario(db, username="profe_404", role="profesor")
    entrar(client, profe)

    assert client.get("/atletas/999999/exportar").status_code == 404
    assert client.get(f"/atletas/{profe.id}/exportar").status_code == 404


def test_resumen_y_diario_headers_bom_cruce_asistencia_y_sin_partes_semanales(
    client, db, monkeypatch
):
    # Miércoles 2026-12-09 -> semana actual: lun 2026-12-07 .. dom 2026-12-13
    _fijar_fecha(monkeypatch, datetime(2026, 12, 9, 11, 0, tzinfo=tiempo.TZ))
    lunes = date(2026, 12, 7)
    martes = date(2026, 12, 8)
    miercoles = date(2026, 12, 9)
    lunes_pasado = date(2026, 11, 30)

    profe = crear_usuario(db, username="profe_exp", role="profesor")
    ana = crear_usuario(
        db,
        username="ana_exp",
        full_name="Ana Veloz",
        categoria="Juveniles",
        prueba_principal="100m",
        fecha_alta=date(2026, 11, 1),
    )
    bruno = crear_usuario(
        db,
        username="bruno_exp",
        full_name="Bruno Fondo",
        categoria="Mayores",
        prueba_principal="1500m",
        fecha_alta=date(2026, 11, 1),
    )
    sin_cat = crear_usuario(
        db,
        username="sincat_exp",
        full_name="Carla SinCat",
        categoria=None,
        fecha_alta=date(2026, 11, 1),
    )

    # Registro en tabla histórica partes_semanales que JAMÁS debe consultarse
    db.add(ParteSemanal(
        atleta_id=ana.id,
        semana=lunes,
        sueno_calidad=1,
        dolor_muscular=1,
        estres=1,
        animo=1,
        comentarios="NO_TOCAR_SEMANAL",
    ))

    # Partes diarios semana actual para Ana:
    # - Lunes: McLean (suma 20, prom 4.0), entrenó velocidad 50min RPE 6 -> 300 UA, molestia rodillas
    # - Martes: descanso (0 UA), McLean (suma 15, prom 3.0), síntomas
    # - Miércoles: histórico 1-10 (NO debe mezclarse con McLean!), entrenó 40min RPE 5 -> 200 UA
    db.add_all([
        ParteDiaria(
            atleta_id=ana.id,
            fecha=lunes,
            version_cuestionario="mclean_1_5",
            mclean_sueno=4,
            mclean_fatiga=4,
            mclean_dolor_muscular=4,
            mclean_estres=4,
            mclean_animo=4,
            horas_sueno=Decimal("8.0"),
            entreno_hoy=True,
            tipo_entrenamiento_diario="velocidad",
            duracion_total_min=50,
            rpe_diario=6,
            hay_molestia=True,
            molestia_zona=["rodillas"],
            molestia_dolor=4,
            afecta_entrenamiento=1,
            comentarios="Buena sesión",
            enviado=datetime(2026, 12, 8, 15, 0, tzinfo=tiempo.TZ),  # retroactivo (enviado el martes)
        ),
        ParteDiaria(
            atleta_id=ana.id,
            fecha=martes,
            version_cuestionario="mclean_1_5",
            mclean_sueno=3,
            mclean_fatiga=3,
            mclean_dolor_muscular=3,
            mclean_estres=3,
            mclean_animo=3,
            horas_sueno=Decimal("7.0"),
            entreno_hoy=False,
            sintomas_enfermedad=True,
            detalle_sintomas="Resfrío leve",
            enviado=datetime(2026, 12, 8, 12, 0, tzinfo=tiempo.TZ),
        ),
        ParteDiaria(
            atleta_id=ana.id,
            fecha=miercoles,
            version_cuestionario="historico_1_10",
            sueno_calidad=9,
            fatiga=2,
            dolor_muscular=2,
            estres=3,
            animo=9,
            horas_sueno=Decimal("9.0"),
            entreno_hoy=True,
            tipo_entrenamiento_diario="fuerza",
            duracion_total_min=40,
            rpe_diario=5,
            enviado=datetime(2026, 12, 9, 10, 0, tzinfo=tiempo.TZ),
        ),
        # Parte semana pasada para Bruno
        ParteDiaria(
            atleta_id=bruno.id,
            fecha=lunes_pasado,
            version_cuestionario="mclean_1_5",
            mclean_sueno=5,
            mclean_fatiga=4,
            mclean_dolor_muscular=5,
            mclean_estres=4,
            mclean_animo=5,
            horas_sueno=Decimal("8.5"),
            entreno_hoy=True,
            tipo_entrenamiento_diario="aerobico",
            duracion_total_min=60,
            rpe_diario=7,
            enviado=datetime(2026, 11, 30, 14, 0, tzinfo=tiempo.TZ),
        ),
    ])

    # Asistencias cruzadas semana actual para Ana
    db.add_all([
        Asistencia(atleta_id=ana.id, fecha=lunes, estado="presente"),
        Asistencia(atleta_id=ana.id, fecha=martes, estado="justificado"),
        Asistencia(atleta_id=ana.id, fecha=miercoles, estado="ausente"),
    ])
    db.commit()

    entrar(client, profe)

    sql_ejecutado: list[str] = []

    def registrar_sql(_conn, _cursor, statement, _parameters, _context, _executemany):
        sql_ejecutado.append(statement)

    motor = db.get_bind().engine
    event.listen(motor, "before_cursor_execute", registrar_sql)
    try:
        # 1) Resumen semana actual (lun 7 .. dom 13; cobertura corta en hoy = mié 9 -> 3 días esperados)
        r_res = client.get("/estadisticas/exportar?tipo=resumen&semana=actual")
        assert r_res.status_code == 200
        assert r_res.headers["content-type"].startswith("text/csv")
        assert "charset=utf-8" in r_res.headers["content-type"].lower()
        assert "no-store" in r_res.headers["cache-control"]
        assert r_res.headers["x-content-type-options"] == "nosniff"
        cd = r_res.headers["content-disposition"]
        assert 'attachment; filename="atletismo_resumen_2026-12-07_a_2026-12-13.csv"' == cd
        assert "NO_TOCAR_SEMANAL" not in r_res.text

        headers_res, filas_res = _leer_csv(r_res)
        assert headers_res == exp.ENCABEZADOS_RESUMEN
        assert len(filas_res) == 3

        por_nombre = {dict(zip(headers_res, f))["Nombre"]: dict(zip(headers_res, f)) for f in filas_res}
        fila_ana = por_nombre["Ana Veloz"]
        assert fila_ana["Categoría"] == "Juveniles"
        assert fila_ana["Prueba principal"] == "100 m llanos"
        assert fila_ana["Estado"] == "Activo"
        assert fila_ana["Desde"] == "2026-12-07"
        assert fila_ana["Hasta"] == "2026-12-13"
        assert fila_ana["Días esperados"] == "3"
        assert fila_ana["Partes registrados"] == "3"
        assert fila_ana["Cobertura %"] == "100.0"
        assert fila_ana["Días entrenados"] == "2"
        assert fila_ana["Días descanso"] == "1"
        # Promedio McLean solo usa lunes (4.0) y martes (3.0) => 3.5; ignora miércoles historico_1_10
        assert fila_ana["Promedio McLean (1-5)"] == "3.5"
        assert fila_ana["Promedio sueño (h)"] == "8.0"
        assert fila_ana["RPE diario promedio"] == "5.5"
        assert fila_ana["Carga registrada (UA)"] == "500"
        assert fila_ana["Días con molestia"] == "1"
        assert fila_ana["Días con síntomas"] == "1"
        assert fila_ana["Asistencias presentes"] == "1"
        assert fila_ana["Ausentes"] == "1"
        assert fila_ana["Justificados"] == "1"

        # 2) Diario semana actual: verifica orden, cruce de asistencia, retroactivo y no-mezcla de escalas
        r_dia = client.get("/estadisticas/exportar?tipo=diario&semana=actual")
        assert r_dia.status_code == 200
        headers_dia, filas_dia = _leer_csv(r_dia)
        assert headers_dia == exp.ENCABEZADOS_DIARIO
        assert len(filas_dia) == 3

        registros = [dict(zip(headers_dia, f)) for f in filas_dia]
        assert [x["Fecha"] for x in registros] == ["2026-12-07", "2026-12-08", "2026-12-09"]
        assert registros[0]["Día"] == "Lunes"
        assert registros[0]["Versión cuestionario"] == "mclean_1_5"
        assert registros[0]["McLean suma (5-25)"] == "20"
        assert registros[0]["McLean promedio (1-5)"] == "4.0"
        assert registros[0]["Tipo entrenamiento"] == "Velocidad"
        assert registros[0]["Carga diaria (UA)"] == "300"
        assert registros[0]["Zonas molestia"] == "rodillas"
        assert registros[0]["Asistencia del día"] == "Presente"
        assert registros[0]["Registro retroactivo"] == "Sí"

        assert registros[1]["Entrenó"] == "No"
        assert registros[1]["Carga diaria (UA)"] == "0"
        assert registros[1]["Síntomas"] == "Sí"
        assert registros[1]["Detalle síntomas"] == "Resfrío leve"
        assert registros[1]["Asistencia del día"] == "Justificado"
        assert registros[1]["Registro retroactivo"] == "No"

        # Miércoles es historico_1_10: no calcula suma/promedio McLean
        assert registros[2]["Versión cuestionario"] == "historico_1_10"
        assert registros[2]["Calidad sueño"] == "9"
        assert registros[2]["Fatiga"] == "2"
        assert registros[2]["McLean suma (5-25)"] == ""
        assert registros[2]["McLean promedio (1-5)"] == ""
        assert registros[2]["Asistencia del día"] == "Ausente"

        # 3) Filtro semana=pasada
        r_pas = client.get("/estadisticas/exportar?tipo=diario&semana=pasada")
        assert r_pas.status_code == 200
        assert "2026-11-30_a_2026-12-06.csv" in r_pas.headers["content-disposition"]
        _, filas_pas = _leer_csv(r_pas)
        assert len(filas_pas) == 1
        assert filas_pas[0][3] == "Bruno Fondo"

        # 4) Filtro categoría y sin categoría
        r_cat = client.get("/estadisticas/exportar?tipo=resumen&semana=actual&categoria=Juveniles")
        assert r_cat.status_code == 200
        assert "juveniles" in r_cat.headers["content-disposition"]
        _, filas_cat = _leer_csv(r_cat)
        assert [f[1] for f in filas_cat] == ["Ana Veloz"]

        r_sincat = client.get("/estadisticas/exportar?tipo=resumen&semana=actual&categoria=__sin__")
        assert r_sincat.status_code == 200
        assert "sin-categoria" in r_sincat.headers["content-disposition"]
        _, filas_sincat = _leer_csv(r_sincat)
        assert [f[1] for f in filas_sincat] == ["Carla SinCat"]

        # 5) Filtro atleta_id en /estadisticas/exportar y endpoint dedicado /atletas/{id}/exportar
        r_uno = client.get(f"/estadisticas/exportar?tipo=diario&desde=2026-12-07&hasta=2026-12-08&atleta_id={ana.id}")
        assert r_uno.status_code == 200
        _, filas_uno = _leer_csv(r_uno)
        assert len(filas_uno) == 2

        r_ind = client.get(f"/atletas/{bruno.id}/exportar?semana=pasada")
        assert r_ind.status_code == 200
        assert f"atleta-{bruno.id}-bruno-fondo" in r_ind.headers["content-disposition"]
        _, filas_ind = _leer_csv(r_ind)
        assert len(filas_ind) == 1
        assert filas_ind[0][0] == "2026-11-30"
    finally:
        event.remove(motor, "before_cursor_execute", registrar_sql)

    assert len(sql_ejecutado) > 0
    assert [s for s in sql_ejecutado if "partes_semanales" in s.lower()] == []


def test_proteccion_csv_formula_injection_cwe_1236(client, db, monkeypatch):
    _fijar_fecha(monkeypatch, datetime(2026, 12, 9, 10, 0, tzinfo=tiempo.TZ))
    profe = crear_usuario(db, username="profe_csvinj", role="profesor")
    atleta = crear_usuario(
        db,
        username="atl_inj",
        full_name="=CMD|' /C calc'!A0",
        categoria="+peligro",
        fecha_alta=date(2026, 12, 1),
    )
    db.add(ParteDiaria(
        atleta_id=atleta.id,
        fecha=date(2026, 12, 9),
        version_cuestionario="mclean_1_5",
        mclean_sueno=4,
        mclean_fatiga=4,
        mclean_dolor_muscular=4,
        mclean_estres=4,
        mclean_animo=4,
        horas_sueno=Decimal("7.5"),
        entreno_hoy=True,
        rpe_diario=6,
        duracion_total_min=45,
        hay_molestia=True,
        molestia_zona=["otro"],
        molestia_zona_otra="-2+3",
        molestia_dolor=5,
        afecta_entrenamiento=1,
        sintomas_enfermedad=True,
        detalle_sintomas="@SUM(1+1)*cmd|' /C calc'!A0",
        comentarios="  =HYPERLINK(\"http://evil\")",
    ))
    db.commit()

    # Cobertura unitaria directa de prefijos peligrosos incluyendo \t, \r y \n
    for payload in (
        "=1+1", "+1+1", "-1+1", "@SUM(A1)", "  =1+1",
        "\t=1+1", "\r=1+1", "\n=1+1", " \n+1+1", "\r\n@SUM(1,1)",
    ):
        assert exp.sanitizar_celda_csv(payload) == f"'{payload}"
    assert exp.sanitizar_celda_csv("Texto seguro") == "Texto seguro"

    # También vía endpoint en comentarios y detalle_sintomas con salto de línea inicial
    atleta_nl = crear_usuario(db, username="atl_inj_nl", full_name="Atleta NL", fecha_alta=date(2026, 12, 1))
    db.add(ParteDiaria(
        atleta_id=atleta_nl.id,
        fecha=date(2026, 12, 9),
        version_cuestionario="mclean_1_5",
        mclean_sueno=4,
        mclean_fatiga=4,
        mclean_dolor_muscular=4,
        mclean_estres=4,
        mclean_animo=4,
        horas_sueno=Decimal("7.0"),
        entreno_hoy=False,
        sintomas_enfermedad=True,
        detalle_sintomas="\n=1+1",
        comentarios=" \n=CMD|' /C calc'!A0",
    ))
    db.commit()

    entrar(client, profe)
    r_res = client.get("/estadisticas/exportar?tipo=resumen&semana=actual")
    assert r_res.status_code == 200
    h_res, f_res = _leer_csv(r_res)
    fila_res = dict(zip(h_res, f_res[0]))
    assert fila_res["Nombre"].startswith("'=CMD")
    assert fila_res["Categoría"].startswith("'+peligro")

    r_dia = client.get(f"/atletas/{atleta.id}/exportar?tipo=diario&semana=actual")
    assert r_dia.status_code == 200
    h_dia, f_dia = _leer_csv(r_dia)
    fila_dia = dict(zip(h_dia, f_dia[0]))
    assert fila_dia["Nombre"].startswith("'=CMD")
    assert fila_dia["Categoría"].startswith("'+peligro")
    assert fila_dia["Detalle síntomas"].startswith("'@SUM")
    assert fila_dia["Comentarios"].startswith("'  =HYPERLINK")

    r_nl = client.get(f"/atletas/{atleta_nl.id}/exportar?tipo=diario&semana=actual")
    assert r_nl.status_code == 200
    h_nl, f_nl = _leer_csv(r_nl)
    fila_nl = dict(zip(h_nl, f_nl[0]))
    assert fila_nl["Detalle síntomas"].startswith("'\n=1+1")
    assert fila_nl["Comentarios"].startswith("' \n=CMD")

    # Nombre de archivo estrictamente ASCII seguro (sin caracteres de fórmula ni path traversal)
    cd = r_dia.headers["content-disposition"]
    match = re.search(r'filename="([^"]+)"', cd)
    assert match is not None
    filename = match.group(1)
    assert re.fullmatch(r"[a-z0-9._-]+\.csv", filename)
    assert ".." not in filename and "/" not in filename and "\\" not in filename


def test_validaciones_rango_y_parametros_invalidos(client, db):
    profe = crear_usuario(db, username="profe_val", role="profesor")
    atleta = crear_usuario(db, username="atl_val", full_name="Atleta Val")
    entrar(client, profe)

    # Más de 366 días -> 422
    assert client.get("/estadisticas/exportar?desde=2025-01-01&hasta=2026-02-01").status_code == 422
    assert client.get(f"/atletas/{atleta.id}/exportar?desde=2025-01-01&hasta=2026-02-01").status_code == 422
    # Parámetros inválidos -> 422
    assert client.get("/estadisticas/exportar?tipo=xml").status_code == 422
    assert client.get("/estadisticas/exportar?semana=futura").status_code == 422
    assert client.get("/estadisticas?semana=invalida").status_code == 422
    assert client.get(f"/atletas/{atleta.id}/exportar?tipo=otro").status_code == 422
    assert client.get("/estadisticas/exportar?delimitador=|").status_code == 422

    # Delimitador coma válido
    r_coma = client.get("/estadisticas/exportar?tipo=resumen&delimitador=,")
    assert r_coma.status_code == 200
    assert "," in r_coma.content.decode("utf-8-sig").splitlines()[0]

    # Atleta dado de baja en /atletas/{id}/exportar -> estado Baja y cobertura vacía
    baja = crear_usuario(db, username="atl_baja_exp", full_name="Atleta Baja", is_active=False)
    r_baja = client.get(f"/atletas/{baja.id}/exportar?tipo=resumen")
    assert r_baja.status_code == 200
    h_baja, f_baja = _leer_csv(r_baja)
    fila_baja = dict(zip(h_baja, f_baja[0]))
    assert fila_baja["Estado"] == "Baja"
    assert fila_baja["Cobertura %"] == ""

    # Profesor con cambio obligatorio de contraseña -> 302 a /cuenta?cambiar=1
    profe_cambiar = crear_usuario(db, username="profe_camb_exp", role="profesor", debe_cambiar_password=True)
    entrar(client, profe_cambiar)
    r_camb = client.get("/estadisticas/exportar", follow_redirects=False)
    assert r_camb.status_code == 302
    assert r_camb.headers["location"] == "/cuenta?cambiar=1"

    # Profesor inactivo -> 403
    profe_inactivo = crear_usuario(db, username="profe_inac_exp", role="profesor", is_active=True)
    entrar(client, profe_inactivo)
    profe_inactivo.is_active = False
    db.commit()
    assert client.get("/estadisticas/exportar", follow_redirects=False).status_code == 403


def test_vistas_docentes_muestran_presets_enlaces_csv_e_imprimir_sin_inline(
    client, db, monkeypatch
):
    _fijar_fecha(monkeypatch, datetime(2026, 12, 9, 10, 0, tzinfo=tiempo.TZ))
    profe = crear_usuario(db, username="profe_ui", role="profesor")
    atleta = crear_usuario(db, username="atl_ui", full_name="Lucía UI", fecha_alta=date(2026, 12, 1))
    entrar(client, profe)

    # /panel enlaza la semana lun-dom de la fecha consultada
    r_panel = client.get("/panel?fecha=2026-12-09")
    assert r_panel.status_code == 200
    panel_html = html.unescape(r_panel.text)
    assert "/estadisticas/exportar?tipo=resumen&desde=2026-12-07&hasta=2026-12-13" in panel_html
    assert "/estadisticas/exportar?tipo=diario&desde=2026-12-07&hasta=2026-12-13" in panel_html

    # /estadisticas soporta semana=actual y semana=pasada, muestra botones CSV y data-imprimir sin onclick
    r_est = client.get("/estadisticas?semana=actual")
    assert r_est.status_code == 200
    assert r_est.context["desde"] == date(2026, 12, 7)
    assert r_est.context["hasta"] == date(2026, 12, 13)
    assert r_est.context["semana_activa"] == "actual"
    assert "Descargar resumen CSV" in r_est.text
    assert "Descargar detalle CSV" in r_est.text
    assert "data-imprimir" in r_est.text
    assert "onclick=" not in r_est.text.lower()

    r_est_pas = client.get("/estadisticas?semana=pasada")
    assert r_est_pas.status_code == 200
    assert r_est_pas.context["desde"] == date(2026, 11, 30)
    assert r_est_pas.context["hasta"] == date(2026, 12, 6)
    assert r_est_pas.context["semana_activa"] == "pasada"

    # /atletas/{id} muestra Descargar CSV y data-imprimir sin onclick
    r_ficha = client.get(f"/atletas/{atleta.id}?desde=2026-12-07&hasta=2026-12-09")
    assert r_ficha.status_code == 200
    ficha_html = html.unescape(r_ficha.text)
    assert f"/atletas/{atleta.id}/exportar?tipo=diario&desde=2026-12-07&hasta=2026-12-09" in ficha_html
    assert "data-imprimir" in r_ficha.text
    assert "onclick=" not in r_ficha.text.lower()
