"""Las dos pantallas de inicio: la del profesor y la del atleta."""
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Request, HTTPException, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from ..templates_config import templates
from ..database import get_db
from ..auth import get_current_user, get_current_profesor
from ..models.asistencia import Asistencia
from ..models.marca import Marca
from ..services import cobranza, evolucion_atleta, exportacion_semanal, parte_diaria, pruebas, resumen_marcas, seguimiento_diario
from ..tiempo import hoy
from ..services.fechas_registro import estado_fecha

router = APIRouter(tags=["panel"])


@router.get("/panel", response_class=HTMLResponse)
async def panel(request: Request, db: Session = Depends(get_db), password: str | None = None):
    """Resumen docente de la fecha seleccionada."""
    user = get_current_profesor(request, db)
    password_param = password if password is not None else request.query_params.get("password")
    hoy_local = hoy()
    try:
        fecha = seguimiento_diario.parsear_fecha_filtro(
            request.query_params.get("fecha"), "fecha") or hoy_local
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    es_fecha_futura = fecha > hoy_local
    atletas = seguimiento_diario.seleccionar_atletas(db, fecha_hasta=fecha)
    atletas_por_id = {a.id: a for a in atletas}
    reportes = seguimiento_diario.reportes_de_fecha(db, fecha, [a.id for a in atletas])
    por_atleta = {r.atleta_id: r for r in reportes}
    sin_cargar = [a for a in atletas
                  if a.id not in por_atleta and estado_fecha(a, fecha, hoy_local) == "aplicable"]
    sin_cargar_alta_desconocida = sum(
        a.id not in por_atleta and estado_fecha(a, fecha, hoy_local) == "alta_desconocida"
        for a in atletas
    )
    con_alerta = sorted(
        (r for r in reportes if r.hay_molestia or r.sintomas_enfermedad),
        key=lambda r: (
            not (r.hay_molestia and r.sintomas_enfermedad),
            -(r.molestia_dolor or 0),
            not r.hay_molestia,
            atletas_por_id[r.atleta_id].nombre.lower(),
        ),
    )
    reportes_entreno = [r for r in reportes if r.entreno_hoy]
    reportes_descanso = [r for r in reportes if not r.entreno_hoy]
    duraciones_dia = [r.duracion_total_min for r in reportes_entreno if r.duracion_total_min is not None]
    rpes_dia = [r.rpe_diario for r in reportes_entreno if r.rpe_diario is not None]
    cargas_dia = [
        carga for r in reportes_entreno
        if (carga := parte_diaria.carga_diaria(r)) is not None
    ]
    pulso_dia = {
        "duracion_media": round(sum(duraciones_dia) / len(duraciones_dia)) if duraciones_dia else None,
        "duracion_n": len(duraciones_dia),
        "rpe_medio": round(sum(rpes_dia) / len(rpes_dia), 1) if rpes_dia else None,
        "rpe_n": len(rpes_dia),
        "carga_media": round(sum(cargas_dia) / len(cargas_dia)) if cargas_dia else None,
        "carga_n": len(cargas_dia),
    }
    finanzas = cobranza.resumen_club(db)
    semana_desde, semana_hasta = exportacion_semanal.rango_semana_calendario(fecha)

    return templates.TemplateResponse(request, "panel/panel.html", {
        "user": user,
        "fecha": fecha,
        "hoy_local": hoy_local,
        "semana_desde": semana_desde,
        "semana_hasta": semana_hasta,
        "es_fecha_futura": es_fecha_futura,
        "anterior": fecha - timedelta(days=1) if fecha > date.min else None,
        "siguiente": fecha + timedelta(days=1) if fecha < date.max else None,
        "total_atletas": len(atletas),
        "sin_alta_conocida": sum(a.fecha_alta is None for a in atletas),
        "reportes": reportes,
        "reportes_entreno": reportes_entreno,
        "reportes_descanso": reportes_descanso,
        "pulso_dia": pulso_dia,
        "atletas_por_id": atletas_por_id,
        "cargados": len(reportes),
        "sin_cargar": sin_cargar,
        "sin_cargar_alta_desconocida": sin_cargar_alta_desconocida,
        "con_alerta": con_alerta,
        "con_molestias": sum(1 for r in reportes if r.hay_molestia),
        "con_sintomas": sum(1 for r in reportes if r.sintomas_enfermedad),
        "entrenaron": len(reportes_entreno),
        "no_entrenaron": len(reportes_descanso),
        "finanzas": finanzas,
        "password_cambiada": password_param == "1",
    })


@router.get("/inicio", response_class=HTMLResponse)
async def inicio(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    if user.role == "profesor":
        return await panel(request, db=db, password=request.query_params.get("password"))

    fecha = hoy()
    parte = evolucion_atleta.parte_de_hoy(db, user.id, fecha=fecha)
    habilitado = estado_fecha(user, fecha, fecha) in ("aplicable", "alta_desconocida")
    reciente = evolucion_atleta.resumen(db, user.id, fecha, dias=7, atleta=user)
    estado = cobranza.estado_cuenta(db, user)

    registradas_semana = {fila["parte"].fecha for fila in reciente["historial"]}
    semana_reciente = []
    ultimo_pendiente = None
    for offset in range(6, -1, -1):
        dia = fecha - timedelta(days=offset)
        est = estado_fecha(user, dia, fecha)
        if est == "pre_alta":
            etiqueta = "Anterior al alta"
        elif est == "baja":
            etiqueta = "No disponible"
        else:
            etiqueta = "Registrado" if dia in registradas_semana else "Pendiente"
            if etiqueta == "Pendiente":
                ultimo_pendiente = dia
        semana_reciente.append((dia, etiqueta))
    dias_aplicables_semana = sum(1 for _, e in semana_reciente if e in ("Registrado", "Pendiente"))
    dias_registrados_semana = sum(1 for _, e in semana_reciente if e == "Registrado")

    ultimas_marcas = (db.query(Marca)
                      .filter(Marca.atleta_id == user.id)
                      .order_by(Marca.fecha.desc(), Marca.id.desc())
                      .limit(5).all())

    return templates.TemplateResponse(request, "atleta/inicio.html", {
        "user": user,
        "fecha": fecha,
        "parte": parte,
        "reciente": reciente,
        "ultimo": reciente["historial"][-1] if reciente["historial"] else None,
        "semana_reciente": semana_reciente,
        "ultimo_pendiente": ultimo_pendiente,
        "dias_aplicables_semana": dias_aplicables_semana,
        "dias_registrados_semana": dias_registrados_semana,
        "dias_semana": ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"),
        "estado_cuenta": estado,
        "marcas": ultimas_marcas,
        "pruebas": pruebas,
        "parte_habilitado": habilitado,
        "parte_pendiente": habilitado and parte is None,
        "password_cambiada": request.query_params.get("password") == "1",
    })


@router.get("/mis-datos", response_class=HTMLResponse)
async def mis_datos(request: Request, db: Session = Depends(get_db), dias: str = Query("30")):
    user = get_current_user(request, db)
    if user.role != "atleta":
        return RedirectResponse(url="/estadisticas", status_code=302)

    if dias not in ("7", "30", "90"):
        raise HTTPException(status_code=422, detail="Elegí un período de 7, 30 o 90 días.")
    fecha = hoy()
    periodo = evolucion_atleta.resumen(db, user.id, fecha, dias=int(dias), atleta=user)
    habilitado = estado_fecha(user, fecha, fecha) in ("aplicable", "alta_desconocida")

    marcas = (db.query(Marca).filter(Marca.atleta_id == user.id)
              .order_by(Marca.fecha, Marca.id).all())
    resumen_pruebas = resumen_marcas.por_prueba(marcas)

    asistencias = db.query(Asistencia).filter(Asistencia.atleta_id == user.id).all()
    asistencias_periodo = [
        a for a in asistencias
        if periodo["desde"] <= a.fecha <= periodo["hasta"]
    ]
    presentes_periodo = sum(1 for a in asistencias_periodo if a.estado == "presente")
    ausentes_periodo = sum(1 for a in asistencias_periodo if a.estado == "ausente")
    justificados_periodo = sum(1 for a in asistencias_periodo if a.estado == "justificado")
    tomadas_periodo = len(asistencias_periodo)
    asistencia_periodo = {
        "presentes": presentes_periodo,
        "ausentes": ausentes_periodo,
        "justificados": justificados_periodo,
        "tomadas": tomadas_periodo,
        "pct": round(presentes_periodo * 100 / tomadas_periodo) if tomadas_periodo else None,
    }
    presentes_total = sum(1 for a in asistencias if a.estado == "presente")
    tomadas_total = len(asistencias)
    pct_total = round(presentes_total * 100 / tomadas_total) if tomadas_total else None

    return templates.TemplateResponse(request, "atleta/mis_datos.html", {
        "user": user,
        "periodo": periodo,
        "parte_habilitado": habilitado,
        "parte_pendiente": habilitado
        and evolucion_atleta.parte_de_hoy(db, user.id, fecha=fecha) is None,
        "presentes": presentes_total,
        "tomadas": tomadas_total,
        "pct_total": pct_total,
        "asistencia_periodo": asistencia_periodo,
        "resumen_pruebas": resumen_pruebas,
        "pruebas": pruebas,
    })
