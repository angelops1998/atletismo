"""Tomar lista de un día de entrenamiento."""
from datetime import date, timedelta
from urllib.parse import urlencode
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..templates_config import templates
from ..database import get_db
from ..auth import get_current_profesor
from ..models.user import User
from ..models.asistencia import Asistencia, ESTADOS
from ..tiempo import hoy
from ..services import seguimiento_diario
from ..services.fechas_registro import entero_consulta, estado_fecha, fecha_consulta

router = APIRouter(prefix="/asistencia", tags=["asistencia"])

DIAS_RESUMEN = 30


def _filtro_asistencia_query(fecha_iso: str, categoria: str = "", q: str = "") -> str:
    params = [("fecha", fecha_iso)]
    if categoria:
        params.append(("categoria", categoria))
    if q:
        params.append(("q", q))
    return urlencode(params)


@router.get("", response_class=HTMLResponse)
async def lista(request: Request, fecha: str | None = None,
                categoria: str = "", q: str = "",
                db: Session = Depends(get_db)):
    """La lista del día, con todos los atletas y su estado actual.

    Se muestra el padrón entero por defecto y permite filtrar por categoría o
    búsqueda desde pista sin perder la atomicidad del POST.
    """
    user = get_current_profesor(request, db)
    hoy_local = hoy()
    categoria = (categoria or "").strip()
    q = (q or "").strip()
    if len(categoria) > 40 or len(q) > 150:
        raise HTTPException(status_code=422, detail="El filtro supera el tamaño permitido.")
    try:
        dia = fecha_consulta(fecha, "fecha") or hoy_local
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    marcadas = {a.atleta_id: a for a in db.query(Asistencia)
                .filter(Asistencia.fecha == dia).all()}
    consulta = (db.query(User)
                .filter(User.role == "atleta", User.is_active.is_(True) | User.id.in_(marcadas)))
    if categoria == "__sin__":
        consulta = consulta.filter(or_(User.categoria.is_(None), User.categoria == ""))
    elif categoria:
        consulta = consulta.filter(User.categoria == categoria)
    if q:
        patron = "%" + q.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        consulta = consulta.filter(
            or_(
                func.lower(func.coalesce(User.full_name, "")).like(patron, escape="\\"),
                func.lower(User.username).like(patron, escape="\\"),
            )
        )
    atletas = consulta.order_by(User.full_name, User.username).all()

    # Cuánto vino cada uno en el último mes: un atleta que baja la asistencia
    # normalmente está por dejar el club, y conviene llamarlo antes de que se vaya.
    desde = date.fromordinal(max(date.min.toordinal(), dia.toordinal() - DIAS_RESUMEN))
    historial = (db.query(Asistencia)
                 .filter(Asistencia.fecha >= desde, Asistencia.fecha <= dia).all())
    conteo: dict[int, list[int]] = {}
    for a in historial:
        totales = conteo.setdefault(a.atleta_id, [0, 0])
        totales[1] += 1
        if a.estado == "presente":
            totales[0] += 1

    filas = []
    resumen_dia = {"presente": 0, "ausente": 0, "justificado": 0, "sin_marcar": 0, "no_editable": 0}
    for a in atletas:
        presentes, tomadas = conteo.get(a.id, [0, 0])
        estado_dia = estado_fecha(a, dia, hoy_local)
        editable = estado_dia in ("aplicable", "alta_desconocida")
        estado_actual = marcadas[a.id].estado if a.id in marcadas else None
        if editable:
            if estado_actual in resumen_dia:
                resumen_dia[estado_actual] += 1
            else:
                resumen_dia["sin_marcar"] += 1
        else:
            resumen_dia["no_editable"] += 1
        filas.append({
            "atleta": a, "estado_dia": estado_dia,
            "editable": editable,
            "estado": estado_actual,
            "presentes": presentes,
            "tomadas": tomadas,
            "pct": round(presentes / tomadas * 100) if tomadas else None,
        })

    solo_filtros = urlencode([p for p in (("categoria", categoria), ("q", q)) if p[1]])
    return templates.TemplateResponse(request, "panel/asistencia.html", {
        "user": user, "dia": dia, "filas": filas, "estados": ESTADOS,
        "anterior": (dia - timedelta(days=1)) if dia > date.min else None,
        "siguiente": (dia + timedelta(days=1)) if dia < date.max else None,
        "es_hoy": dia == hoy_local,
        "fecha_futura": dia > hoy_local,
        "categoria": categoria, "q": q,
        "categorias": seguimiento_diario.categorias_club(db),
        "solo_filtros": solo_filtros,
        "resumen_dia": resumen_dia,
        "guardado": request.query_params.get("ok") == "1",
    })


@router.post("", response_class=HTMLResponse)
async def guardar(request: Request, db: Session = Depends(get_db)):
    """Guarda la lista entera de una vez.

    Va todo en un solo POST y no uno por atleta: el profesor toma lista en la
    pista, con el celular en la mano y a veces sin señal, y treinta requests
    sueltas dejarían la lista cargada a medias.
    """
    get_current_profesor(request, db)
    form = await request.form()
    hoy_local = hoy()
    try:
        fechas = form.getlist("fecha")
        dia = fecha_consulta(fechas[0], "fecha") if len(fechas) == 1 else None
        if dia is None or dia > hoy_local:
            raise ValueError("Elegí una fecha válida y no futura para tomar lista.")
        cambios = {}
        for clave, valor in form.multi_items():
            if clave in ("fecha", "csrf_token"):
                continue
            if not clave.startswith("estado_"):
                raise ValueError("Campo de asistencia inválido.")
            atleta_id = entero_consulta(clave.removeprefix("estado_"), "atleta")
            if atleta_id in cambios or valor not in (*ESTADOS, ""):
                raise ValueError("Hay estados de asistencia inválidos o repetidos.")
            cambios[atleta_id] = valor
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    # Serializa escrituras de una lista y cambios concurrentes del padrón.
    atletas = (db.query(User).filter(User.id.in_(cambios), User.role == "atleta")
               .order_by(User.id).populate_existing().with_for_update().all())
    if len(atletas) != len(cambios) or any(
        estado_fecha(a, dia, hoy_local) not in ("aplicable", "alta_desconocida") for a in atletas
    ):
        db.rollback()
        raise HTTPException(status_code=422, detail="La lista contiene atletas no habilitados para esa fecha.")

    existentes = {a.atleta_id: a for a in db.query(Asistencia)
                  .filter(Asistencia.fecha == dia, Asistencia.atleta_id.in_(cambios)).all()}
    for atleta_id, valor in cambios.items():
        registro = existentes.get(atleta_id)
        if valor == "":
            if registro:
                db.delete(registro)
        elif registro:
            registro.estado = valor
        else:
            db.add(Asistencia(atleta_id=atleta_id, fecha=dia, estado=valor))
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="La lista cambió. Recargala e intentá de nuevo.") from exc
    categoria = (request.query_params.get("categoria") or "").strip()[:40]
    q = (request.query_params.get("q") or "").strip()[:150]
    destino = f"/asistencia?{_filtro_asistencia_query(dia.isoformat(), categoria, q)}&ok=1"
    return RedirectResponse(url=destino, status_code=302)
