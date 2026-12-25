"""Estadísticas actuales agregadas desde los partes diarios."""
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, Response
from sqlalchemy.orm import Session

from ..templates_config import templates
from ..database import get_db
from ..auth import get_current_profesor
from ..services import exportacion_semanal, grafico, seguimiento_diario
from ..tiempo import hoy
from ..services.fechas_registro import entero_consulta

router = APIRouter(prefix="/estadisticas", tags=["estadisticas"])


def _filtrar_atletas(todos_atletas, categoria: str, atleta_id: int | None):
    if categoria == "__sin__":
        filtrados = [a for a in todos_atletas if not a.categoria]
    elif categoria:
        filtrados = [a for a in todos_atletas if a.categoria == categoria]
    else:
        filtrados = list(todos_atletas)

    if atleta_id is not None:
        filtrados = [a for a in filtrados if a.id == atleta_id]
    return filtrados


@router.get("", response_class=HTMLResponse)
async def estadisticas(request: Request, db: Session = Depends(get_db)):
    user = get_current_profesor(request, db)
    hoy_local = hoy()
    params = request.query_params
    categoria = (params.get("categoria") or "").strip()
    atleta_raw = params.get("atleta_id")
    comparar_raw = params.getlist("comparar")

    try:
        if len(categoria) > 40 or len(comparar_raw) > 32:
            raise ValueError("Hay filtros estadísticos fuera del rango permitido.")
        desde, hasta, dias_activos, semana_activa = exportacion_semanal.resolver_periodo(
            desde_raw=params.get("desde"),
            hasta_raw=params.get("hasta"),
            dias_raw=params.get("dias"),
            semana_raw=params.get("semana"),
            hoy_local=hoy_local,
            dias_por_defecto=30,
        )
        atleta_id = entero_consulta(atleta_raw, "atleta") if atleta_raw not in (None, "") else None
        candidatos = [entero_consulta(raw, "comparar") for raw in comparar_raw if raw]
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    todos_atletas = seguimiento_diario.seleccionar_atletas(db)
    por_id = {a.id: a for a in todos_atletas}
    atletas_filtrados = _filtrar_atletas(todos_atletas, categoria, atleta_id)

    aviso_filtro_atleta = None
    if atleta_id is not None and categoria and not atletas_filtrados:
        atleta_seleccionado = por_id.get(atleta_id)
        if atleta_seleccionado is not None:
            cat_filtro = "Sin categoría" if categoria == "__sin__" else categoria
            cat_atleta = atleta_seleccionado.categoria or "Sin categoría"
            aviso_filtro_atleta = (
                f"El atleta seleccionado ({atleta_seleccionado.nombre}, categoría «{cat_atleta}») "
                f"no coincide con la categoría filtrada («{cat_filtro}»). "
                "Quitá el filtro de categoría o elegí otro atleta para ver sus datos."
            )

    reportes = seguimiento_diario.reportes_del_periodo(
        db, desde, hasta, [a.id for a in atletas_filtrados])
    resumen = seguimiento_diario.resumen_reportes(
        reportes, atletas_filtrados, desde, hasta)

    # Comparación de hasta 4 atletas con período, escala y unidad comunes
    comparar_ids = [aid for aid in dict.fromkeys(candidatos) if aid in por_id]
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
        "semana_activa": semana_activa,
        "es_rango_futuro": hasta > hoy_local,
        "categoria": categoria,
        "categorias": seguimiento_diario.categorias_club(db),
        "atleta_id": atleta_id,
        "todos_atletas": todos_atletas,
        "comparar_ids": comparar_ids,
        "comparar_atletas": comparar_atletas,
        "error_comparacion": error_comparacion,
        "aviso_filtro_atleta": aviso_filtro_atleta,
        "comparacion_resumen": comparacion_resumen,
        "comparacion_series": comparacion_series,
        "resumen": resumen,
        "indicadores": seguimiento_diario.INDICADORES,
        "indicadores_mclean": seguimiento_diario.INDICADORES_MCLEAN,
        "campos_grafico": campos_grafico,
        "graficos": graficos,
        "tendencias": tendencias,
    })


@router.get("/exportar")
async def exportar_estadisticas(
    request: Request,
    db: Session = Depends(get_db),
    _user=Depends(get_current_profesor),
):
    """Exporta en CSV (UTF-8 con BOM) el resumen por atleta o el detalle diario filtrado."""
    hoy_local = hoy()
    params = request.query_params
    tipo = (params.get("tipo") or "resumen").strip().lower()
    delimitador = (params.get("delimitador") or ";").strip() or ";"
    categoria = (params.get("categoria") or "").strip()
    atleta_raw = params.get("atleta_id")

    try:
        if tipo not in exportacion_semanal.TIPOS_EXPORTACION:
            raise ValueError("El tipo de exportación debe ser «resumen» o «diario».")
        if delimitador not in exportacion_semanal.DELIMITADORES_VALIDOS:
            raise ValueError("El delimitador CSV no es válido.")
        if len(categoria) > 40:
            raise ValueError("El filtro de categoría supera el tamaño permitido.")
        desde, hasta, _, _ = exportacion_semanal.resolver_periodo(
            desde_raw=params.get("desde"),
            hasta_raw=params.get("hasta"),
            dias_raw=params.get("dias"),
            semana_raw=params.get("semana"),
            hoy_local=hoy_local,
            dias_por_defecto=None,
        )
        atleta_id = entero_consulta(atleta_raw, "atleta") if atleta_raw not in (None, "") else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    todos_atletas = seguimiento_diario.seleccionar_atletas(db)
    atletas_filtrados = _filtrar_atletas(todos_atletas, categoria, atleta_id)
    atleta_nombre = atletas_filtrados[0] if (atleta_id is not None and len(atletas_filtrados) == 1) else None

    contenido = exportacion_semanal.exportar_csv(
        db,
        atletas_filtrados,
        desde,
        hasta,
        tipo=tipo,
        delimitador=delimitador,
        hoy_local=hoy_local,
    )
    nombre_archivo = exportacion_semanal.nombre_archivo_csv(
        tipo,
        desde,
        hasta,
        categoria=categoria,
        atleta=atleta_nombre,
    )
    return Response(
        content=contenido.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{nombre_archivo}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
