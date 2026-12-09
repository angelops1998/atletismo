"""Las dos pantallas de inicio: la del profesor y la del atleta."""
from fastapi import APIRouter, Depends, Request, HTTPException, Query
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from ..templates_config import templates
from ..database import get_db
from ..auth import get_current_user, get_current_profesor
from ..models.user import User
from ..models.asistencia import Asistencia
from ..models.marca import Marca
from ..services import cobranza, evolucion_atleta, grafico, pruebas, seguimiento_diario
from ..tiempo import hoy

router = APIRouter(tags=["panel"])


@router.get("/panel", response_class=HTMLResponse)
async def panel(request: Request, db: Session = Depends(get_db)):
    """Resumen docente de la fecha seleccionada."""
    user = get_current_profesor(request, db)
    try:
        fecha = seguimiento_diario.parsear_fecha_filtro(
            request.query_params.get("fecha"), "fecha") or hoy()
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    atletas = (db.query(User)
               .filter(User.role == "atleta", User.is_active.is_(True))
               .order_by(User.full_name, User.username).all())
    reportes = seguimiento_diario.reportes_de_fecha(db, fecha, [a.id for a in atletas])
    por_atleta = {r.atleta_id: r for r in reportes}
    sin_cargar = [a for a in atletas if a.id not in por_atleta]
    con_alerta = [r for r in reportes if r.hay_molestia or r.sintomas_enfermedad]
    finanzas = cobranza.resumen_club(db)

    return templates.TemplateResponse(request, "panel/panel.html", {
        "user": user,
        "fecha": fecha,
        "total_atletas": len(atletas),
        "reportes": reportes,
        "atletas_por_id": {a.id: a for a in atletas},
        "cargados": len(reportes),
        "sin_cargar": sin_cargar,
        "con_alerta": con_alerta,
        "con_molestias": sum(1 for r in reportes if r.hay_molestia),
        "con_sintomas": sum(1 for r in reportes if r.sintomas_enfermedad),
        "entrenaron": sum(1 for r in reportes if r.entreno_hoy),
        "no_entrenaron": sum(1 for r in reportes if not r.entreno_hoy),
        "finanzas": finanzas,
    })


@router.get("/inicio", response_class=HTMLResponse)
async def inicio(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    if user.role == "profesor":
        return await panel(request, db)

    fecha = hoy()
    parte = evolucion_atleta.parte_de_hoy(db, user.id, fecha=fecha)
    reciente = evolucion_atleta.resumen(db, user.id, fecha, dias=7)
    estado = cobranza.estado_cuenta(db, user)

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
        "estado_cuenta": estado,
        "marcas": ultimas_marcas,
        "pruebas": pruebas,
        "parte_pendiente": parte is None,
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
    periodo = evolucion_atleta.resumen(db, user.id, fecha, dias=int(dias))

    marcas = (db.query(Marca).filter(Marca.atleta_id == user.id)
              .order_by(Marca.fecha, Marca.id).all())
    por_prueba: dict[str, list] = {}
    for m in marcas:
        por_prueba.setdefault(m.prueba, []).append(m)
    resumen_pruebas = [{
        "clave": clave,
        "nombre": pruebas.nombre(clave),
        "mejor": pruebas.mejor(clave, [m.valor for m in lista]),
        "marcas": lista,
        "grafico": grafico.linea([float(m.valor) for m in lista], alto=130, fechas=[m.fecha for m in lista]),
    } for clave, lista in por_prueba.items()]

    asistencias = db.query(Asistencia).filter(Asistencia.atleta_id == user.id).all()

    return templates.TemplateResponse(request, "atleta/mis_datos.html", {
        "user": user,
        "periodo": periodo,
        "parte_pendiente": evolucion_atleta.parte_de_hoy(db, user.id, fecha=fecha) is None,
        "presentes": sum(1 for a in asistencias if a.estado == "presente"),
        "tomadas": len(asistencias),
        "resumen_pruebas": resumen_pruebas,
        "pruebas": pruebas,
    })
