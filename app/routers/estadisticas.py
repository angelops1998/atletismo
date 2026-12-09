"""Estadísticas actuales agregadas desde los partes diarios."""
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from ..templates_config import templates
from ..database import get_db
from ..auth import get_current_profesor
from ..services import grafico, seguimiento_diario
from ..tiempo import hoy

router = APIRouter(prefix="/estadisticas", tags=["estadisticas"])


@router.get("", response_class=HTMLResponse)
async def estadisticas(request: Request, db: Session = Depends(get_db)):
    user = get_current_profesor(request, db)
    hoy_local = hoy()
    params = request.query_params
    dias_param = (params.get("dias") or "").strip()
    desde_raw = params.get("desde")
    hasta_raw = params.get("hasta")

    try:
        desde_param = seguimiento_diario.parsear_fecha_filtro(desde_raw, "desde")
        hasta_param = seguimiento_diario.parsear_fecha_filtro(hasta_raw, "hasta")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if not desde_param and not hasta_param:
        dias_activos = int(dias_param) if dias_param in ("7", "30", "90") else 30
        desde = hoy_local - timedelta(days=dias_activos - 1)
        hasta = hoy_local
    else:
        dias_activos = None
        desde = desde_param or (hoy_local - timedelta(days=29))
        hasta = hasta_param or hoy_local

    if desde > hasta:
        raise HTTPException(status_code=422, detail="La fecha inicial no puede ser posterior a la final.")

    categoria = (params.get("categoria") or "").strip()
    atleta_raw = (params.get("atleta_id") or "").strip()
    atleta_id = int(atleta_raw) if atleta_raw.isdigit() else None

    todos_atletas = seguimiento_diario.seleccionar_atletas(db)
    por_id = {a.id: a for a in todos_atletas}

    if categoria == "__sin__":
        atletas_filtrados = [a for a in todos_atletas if not a.categoria]
    elif categoria:
        atletas_filtrados = [a for a in todos_atletas if a.categoria == categoria]
    else:
        atletas_filtrados = list(todos_atletas)

    if atleta_id is not None:
        atletas_filtrados = [a for a in atletas_filtrados if a.id == atleta_id]

    reportes = seguimiento_diario.reportes_del_periodo(
        db, desde, hasta, [a.id for a in atletas_filtrados])
    resumen = seguimiento_diario.resumen_reportes(
        reportes, atletas_filtrados, desde, hasta)

    # Comparación de hasta 4 atletas con período, escala y unidad comunes
    comparar_ids: list[int] = []
    vistos: set[int] = set()
    for raw_id in params.getlist("comparar"):
        if raw_id.isdigit():
            aid = int(raw_id)
            if aid in por_id and aid not in vistos:
                comparar_ids.append(aid)
                vistos.add(aid)
    error_comparacion = None
    if len(comparar_ids) > 4:
        error_comparacion = "Podés comparar hasta 4 atletas por vez; se muestran los primeros 4."
        comparar_ids = comparar_ids[:4]

    comparar_atletas = [por_id[aid] for aid in comparar_ids]
    comparacion_resumen = None
    comparacion_series = None
    if comparar_atletas:
        comp_reportes = seguimiento_diario.reportes_del_periodo(
            db, desde, hasta, comparar_ids)
        comparacion_resumen = seguimiento_diario.resumen_reportes(
            comp_reportes, comparar_atletas, desde, hasta)
        comparacion_series = seguimiento_diario.comparar_atletas(
            comp_reportes, comparar_atletas, desde, hasta)

    campos_grafico = {
        "sueno_calidad": "Calidad del sueño",
        "fatiga": "Fatiga",
        "dolor_muscular": "Dolor muscular",
        "estres": "Estrés",
        "animo": "Ánimo",
        "horas_sueno": "Horas de sueño",
        **{campo: etiqueta + " · McLean" for campo, etiqueta in seguimiento_diario.INDICADORES_MCLEAN},
        "mclean_suma": "Suma · McLean", "mclean_promedio": "Promedio · McLean",
    }
    tendencias = resumen["tendencia"]
    graficos = {
        campo: grafico.linea_diaria(
            {d["fecha"]: d[campo] for d in tendencias},
            minimo=0 if campo == "horas_sueno" else (5 if campo == "mclean_suma" else 1),
            maximo=24 if campo == "horas_sueno" else (25 if campo == "mclean_suma" else (5 if campo.startswith("mclean_") else 10)),
            ancho=500, alto=120,
        )
        for campo in campos_grafico
    }
    return templates.TemplateResponse(request, "panel/estadisticas.html", {
        "user": user,
        "desde": desde,
        "hasta": hasta,
        "hoy_local": hoy_local,
        "dias_activos": dias_activos,
        "es_rango_futuro": hasta > hoy_local,
        "categoria": categoria,
        "categorias": seguimiento_diario.categorias_club(db),
        "atleta_id": atleta_id,
        "todos_atletas": todos_atletas,
        "comparar_ids": comparar_ids,
        "comparar_atletas": comparar_atletas,
        "error_comparacion": error_comparacion,
        "comparacion_resumen": comparacion_resumen,
        "comparacion_series": comparacion_series,
        "resumen": resumen,
        "indicadores": seguimiento_diario.INDICADORES,
        "indicadores_mclean": seguimiento_diario.INDICADORES_MCLEAN,
        "campos_grafico": campos_grafico,
        "graficos": graficos,
        "tendencias": tendencias,
    })
