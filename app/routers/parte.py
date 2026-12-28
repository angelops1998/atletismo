"""Formulario diario del atleta para una fecha local seleccionada."""
from datetime import date, timedelta
from functools import partial
import re

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..auth import get_current_user
from ..database import get_db
from ..models.parte_diaria import ParteDiaria
from ..services import parte_diaria as pd, rpe
from ..services.parte_diaria_tokens import (
    issue_conflict_review_token, issue_daily_form_token, issue_edit_state_token,
    verify_conflict_review_token, verify_daily_form_token,
)
from ..templates_config import templates
from ..tiempo import hoy, lunes_de
from ..services.fechas_registro import estado_fecha

router = APIRouter(prefix="/parte", tags=["parte"])


# Ítems de bienestar diario histórico (escala 1-10), conservados únicamente
# para editar partes diarios previos con esa versión de cuestionario.
DAILY_ITEMS = [
    ("sueno_calidad", "¿Cómo dormiste la noche anterior a ese día?"),
    ("fatiga", "¿Qué tan cansado/a te sentiste ese día?"),
    ("dolor_muscular", "¿Cómo estaban tus músculos ese día?"),
    ("estres", "¿Qué tan estresado/a te sentiste ese día?"),
    ("animo", "¿Cómo estuvo tu ánimo ese día?"),
]

# Descriptores por número (1-10) para cada escala de bienestar diario. Sirven de
# guía en el formulario; la validación de rango sigue siendo del servicio (1-10).
DAILY_DESCRIPTORES = {
    "sueno_calidad": {
        1: "Muy mala", 2: "Muy mala", 3: "Muy mala",
        4: "Regular", 5: "Regular", 6: "Regular",
        7: "Buena", 8: "Buena", 9: "Muy buena", 10: "Excelente",
    },
    "fatiga": {
        1: "Ninguna", 2: "Ninguna", 3: "Baja",
        4: "Moderada", 5: "Moderada", 6: "Moderada",
        7: "Elevada", 8: "Elevada", 9: "Extrema", 10: "Extrema",
    },
    "dolor_muscular": {
        1: "Ninguno", 2: "Ninguno", 3: "Leve",
        4: "Moderado", 5: "Moderado", 6: "Moderado",
        7: "Fuerte", 8: "Fuerte", 9: "Muy fuerte", 10: "Extremo",
    },
    "estres": {
        1: "Ninguno", 2: "Ninguno", 3: "Leve",
        4: "Moderado", 5: "Moderado", 6: "Moderado",
        7: "Elevado", 8: "Elevado", 9: "Muy elevado", 10: "Extremo",
    },
    "animo": {
        1: "Muy bajo", 2: "Muy bajo", 3: "Bajo",
        4: "Bajo", 5: "Regular", 6: "Regular",
        7: "Bueno", 8: "Bueno", 9: "Excelente", 10: "Excelente",
    },
}


# Descriptores de la tabla McLean (página 175 del PDF facilitado).
MCLEAN_ITEMS = [
    ("mclean_fatiga", "Fatiga", {1: "Muy cansado", 2: "Más cansado de lo normal", 3: "Normal", 4: "Recuperado", 5: "Muy recuperado"}),
    ("mclean_sueno", "Calidad del sueño", {1: "Insomnio", 2: "Sueño inquieto", 3: "Dificultad para conciliar el sueño", 4: "Bueno", 5: "Muy reparador"}),
    ("mclean_dolor_muscular", "Dolor muscular", {1: "Mucho dolor", 2: "Dolor y rigidez muscular", 3: "Normal", 4: "Bien", 5: "En perfecto estado"}),
    ("mclean_estres", "Estrés", {1: "Altamente estresado", 2: "Estresado", 3: "Normal", 4: "Relajado", 5: "Muy relajado"}),
    ("mclean_animo", "Humor", {1: "Muy enfadado, irritado. Desanimado", 2: "Enfadado o irritado", 3: "Menos interés en otros y/o en otras actividades de lo normal", 4: "Bien en general", 5: "Muy positivo"}),
]
MCLEAN_TYPES = (("aerobico", "Aeróbico"), ("lactico", "Láctico"), ("velocidad", "Velocidad"), ("fuerza", "Fuerza"))
DURACION_PRESETS = (30, 45, 60, 75, 90, 120)
SUENO_PRESETS = ("6", "7", "7.5", "8", "9")


def _ultimo_entreno(db: Session, atleta_id: int, fecha_actual: date) -> dict | None:
    """Devuelve el entrenamiento medido más reciente del atleta en otra fecha."""
    fila = db.execute(
        select(ParteDiaria.duracion_total_min, ParteDiaria.tipo_entrenamiento_diario)
        .where(
            ParteDiaria.atleta_id == atleta_id,
            ParteDiaria.fecha != fecha_actual,
            ParteDiaria.entreno_hoy.is_(True),
            ParteDiaria.duracion_total_min.is_not(None),
        )
        .order_by(ParteDiaria.fecha.desc())
        .limit(1)
    ).first()
    if not fila:
        return None
    duracion_min, tipo = fila
    tipos_map = dict(MCLEAN_TYPES)
    return {
        "duracion_min": duracion_min,
        "tipo": tipo,
        "tipo_etiqueta": tipos_map.get(tipo) if tipo else None,
    }


def _athlete_required(user) -> None:
    if user.role != "atleta":
        raise HTTPException(status_code=403,
                            detail="El parte diario lo carga cada atleta.")


MOLESTIA_ETIQUETAS = {
    "cuello": "Cuello",
    "hombros": "Hombros",
    "espalda": "Espalda",
    "cadera": "Cadera",
    "gluteos": "Glúteos",
    "muslos": "Muslos",
    "rodillas": "Rodillas",
    "pantorrillas": "Pantorrillas",
    "tobillos": "Tobillos",
    "pies": "Pies",
    "brazos": "Brazos",
    "otro": "Otro",
}


def _parse_zonas(value: str):
    if not value:
        return []
    return [z.strip().lower() for z in value.split(",") if z.strip()]


def _parse_zonas_form(form) -> list[str]:
    if hasattr(form, "getlist"):
        items = form.getlist("molestia_zona")
    else:
        val = form.get("molestia_zona", "") if form else ""
        items = [val] if val else []
    salida = []
    for item in items:
        salida.extend(_parse_zonas(str(item)))
    return salida


def _parse_bool(value: str) -> bool:
    """binario() emits si/no; service accepts si/no as well."""
    return (value or "").strip().lower() == "si"


class FormParseError(ValueError):
    """Controlled input parsing error; never passed to the service layer."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message


def _mmss_seconds(raw: str, *, name: str) -> int:
    match = re.fullmatch(r"([0-9]{2,4}):([0-9]{2})", (raw or "").strip())
    if not match or int(match.group(2)) > 59:
        raise FormParseError(f"{name}: ingresá minutos y segundos como MM:SS (ejemplo 01:30).")
    segundos = int(match.group(1)) * 60 + int(match.group(2))
    if segundos > 86400:
        raise FormParseError(f"{name}: el tiempo no puede superar 24 horas.")
    return segundos


def _parse_positive_int(raw: str, *, name: str) -> int:
    text = (raw or "").strip()
    if not text:
        raise FormParseError(f"{name} inválido.")
    try:
        value = int(text)
    except ValueError as exc:
        raise FormParseError(f"{name} inválido.") from exc
    if value < 1:
        raise FormParseError(f"{name} debe ser un entero positivo.")
    return value


def _parse_session_item(text: str, *, index: int) -> dict:
    """Parse one session line: id|orden|tipo|duracion|rpe|comentarios.

    Missing optional values keep their defaults; malformed submitted values are
    rejected explicitly so they cannot become new sessions or silently change
    values. Parsing errors must be handled before calling the Phase 2 service.
    """
    parts = text.split("|")
    label = f"Sesión {index}"
    item = {"orden": 1, "tipo_entrenamiento": "resistencia",
            "duracion_min": 45, "rpe": 6, "comentarios_entrenamiento": None}
    if len(parts) >= 1 and parts[0].strip():
        item["id"] = _parse_positive_int(parts[0], name=f"{label}: id")
    else:
        item["id"] = None
    if len(parts) >= 2 and parts[1].strip():
        item["orden"] = _parse_positive_int(parts[1], name=f"{label}: orden")
    if len(parts) >= 3 and parts[2].strip():
        item["tipo_entrenamiento"] = parts[2].strip()
    if len(parts) >= 4 and parts[3].strip():
        item["duracion_min"] = _parse_positive_int(parts[3], name=f"{label}: duración")
    if len(parts) >= 5 and parts[4].strip():
        item["rpe"] = _parse_positive_int(parts[4], name=f"{label}: RPE")
    if len(parts) >= 6:
        item["comentarios_entrenamiento"] = parts[5].strip() or None
    return item


def _serialize_sessions(sessions) -> str:
    """Serialize existing sessions into the pipe-delimited form."""
    lines = []
    for s in sessions or []:
        lines.append(
            f"{s.id}|{s.orden}|{s.tipo_entrenamiento}|{s.duracion_min}"
            f"|{s.rpe}|{s.comentarios_entrenamiento or ''}"
        )
    return "\n".join(lines)


def _serialize_delete_ids(sessions) -> str:
    return ",".join(str(s.id) for s in sessions or [] if s.id is not None)


def _session_payload(form) -> tuple:
    """Build the service payload from the submitted form.

    Returns (payload, delete_ids, allow_replace, errors). Malformed submitted
    values are rejected explicitly and never passed partially to the Phase 2
    service.
    """
    errors = []
    # Handle both newline-separated textarea and repeated form fields
    sessions_raw = []
    if hasattr(form, "getlist"):
        sessions_list = form.getlist("sessions")
    else:
        sessions_list = [form.get("sessions", "")]

    for item in sessions_list:
        item = item.strip()
        if not item:
            continue
        # Split by newlines for textarea content
        for line in item.split("\n"):
            line = line.strip()
            if line:
                sessions_raw.append(line)

    raw = []
    for idx, item in enumerate(sessions_raw, start=1):
        try:
            raw.append(_parse_session_item(item, index=idx))
        except FormParseError as exc:
            errors.append(exc.message)

    # Handle comma-separated delete_session_ids
    explicit_raw = []
    if hasattr(form, "getlist"):
        explicit_list = form.getlist("delete_session_ids")
    else:
        explicit_list = [form.get("delete_session_ids", "")]

    for item in explicit_list:
        item = item.strip()
        if not item:
            continue
        # Split by commas for comma-separated values
        for part in item.split(","):
            part = part.strip()
            if part:
                explicit_raw.append(part)

    delete_ids = []
    seen_delete = set()
    for item in explicit_raw:
        try:
            value = _parse_positive_int(item, name="ID de sesión a eliminar")
        except FormParseError as exc:
            errors.append(exc.message)
            continue
        if value in seen_delete:
            errors.append(f"ID de sesión a eliminar duplicado: {value}.")
            continue
        seen_delete.add(value)
        delete_ids.append(value)

    allow_replace = form.get("allow_full_session_replacement") == "1"
    payload = {
        "sueno_calidad": form.get("sueno_calidad", ""),
        "horas_sueno": form.get("horas_sueno", ""),
        "fatiga": form.get("fatiga", ""),
        "dolor_muscular": form.get("dolor_muscular", ""),
        "estres": form.get("estres", ""),
        "animo": form.get("animo", ""),
        "hay_molestia": form.get("hay_molestia"),
        "molestia_zona": _parse_zonas_form(form),
        "molestia_zona_otra": form.get("molestia_zona_otra", ""),
        "molestia_dolor": form.get("molestia_dolor", ""),
        "afecta_entrenamiento": form.get("afecta_entrenamiento", ""),
        "sintomas_enfermedad": form.get("sintomas_enfermedad"),
        "detalle_sintomas": form.get("detalle_sintomas", ""),
        "comentarios": form.get("comentarios", ""),
        "entreno_hoy": form.get("entreno_hoy"),
        "sessions": raw,
    }
    campos_enteros = ("series", "repeticiones_por_serie", "distancia_m")
    campos_tiempo = ("descanso_micro_min", "descanso_micro_max", "descanso_macro_min",
                     "descanso_macro_max", "tiempo_rep_min", "tiempo_rep_max")
    # Un parte histórico puede tener sesiones realizadas sin una planificación.
    hay_plan = any(form.get(campo, "").strip() for campo in ("estructura_tipo", *campos_enteros, *campos_tiempo))
    if _parse_bool(payload["entreno_hoy"]) and hay_plan:
        principal = {"estructura_tipo": form.get("estructura_tipo", "")}
        for field in campos_enteros:
            try:
                principal[field] = _parse_positive_int(form.get(field, ""), name=field)
            except FormParseError as exc:
                errors.append(exc.message)
        for field in campos_tiempo:
            try:
                principal[field] = _mmss_seconds(form.get(field, ""), name=field)
            except FormParseError as exc:
                errors.append(exc.message)
        for low, high in (("descanso_micro_min", "descanso_micro_max"),
                          ("descanso_macro_min", "descanso_macro_max"),
                          ("tiempo_rep_min", "tiempo_rep_max")):
            if low in principal and high in principal and principal[low] > principal[high]:
                errors.append(f"{low}: el mínimo no puede superar el máximo.")
        payload["entrenamiento_principal"] = {
            "estructura_tipo": principal.get("estructura_tipo"),
            "series": principal.get("series"),
            "repeticiones_por_serie": principal.get("repeticiones_por_serie"),
            "distancia_m": principal.get("distancia_m"),
            **{f"{field}_s": value for field, value in principal.items() if field.endswith(("_min", "_max"))},
        }
    else:
        payload["entrenamiento_principal"] = None
    return payload, delete_ids, allow_replace, errors


def _ultimo_pendiente(db: Session, user, desde: date, minimo: date) -> date | None:
    if not user.is_active or desde < minimo:
        return None
    fechas = db.scalars(select(ParteDiaria.fecha).where(
        ParteDiaria.atleta_id == user.id, ParteDiaria.fecha.between(minimo, desde),
    ).order_by(ParteDiaria.fecha.desc()).execution_options(yield_per=32))
    try:
        for registrada in fechas:
            if registrada < desde:
                break
            if desde == minimo:
                return None
            desde -= timedelta(days=1)
        return desde
    finally:
        fechas.close()


def _calendario(db, user, fecha, fecha_hoy):
    minimo = user.fecha_alta or date.min
    disponible = user.is_active and minimo <= fecha_hoy
    referencia = max(min(fecha, fecha_hoy), min(minimo, fecha_hoy))
    semanas_atras = (fecha_hoy - referencia).days // 7
    fin = fecha_hoy - timedelta(days=semanas_atras * 7)
    inicio = date.fromordinal(max(date.min.toordinal(), fin.toordinal() - 6))
    registradas = set(db.scalars(select(ParteDiaria.fecha).where(
        ParteDiaria.atleta_id == user.id, ParteDiaria.fecha.between(inicio, fin),
    )))
    recientes = []
    for dias in range((fin - inicio).days + 1):
        dia = fin - timedelta(days=dias)
        estado = {
            "pre_alta": "Anterior al alta",
            "baja": "No disponible",
        }.get(estado_fecha(user, dia, fecha_hoy))
        recientes.append((dia, estado or ("Registrado" if dia in registradas else "Pendiente")))
    navegable = disponible and minimo <= fecha <= fecha_hoy
    return {
        "user": user,
        "fecha": fecha,
        "fecha_hoy": fecha_hoy,
        "fecha_alta": user.fecha_alta,
        "hoy_disponible": disponible,
        "fecha_anterior": fecha - timedelta(days=1) if navegable and fecha > minimo else None,
        "fecha_siguiente": fecha + timedelta(days=1) if navegable and fecha < fecha_hoy else None,
        "ultimo_pendiente": _ultimo_pendiente(db, user, fecha_hoy, minimo),
        "inicio_periodo": inicio,
        "fin_periodo": fin,
        "periodo_anterior": inicio - timedelta(days=1) if disponible and inicio > minimo else None,
        "periodo_siguiente": fin + timedelta(days=7) if disponible and semanas_atras else None,
        "fechas_recientes": recientes,
        "dias_semana": ("Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"),
    }


def _semana_completa(db: Session, user, fecha: date, fecha_hoy: date) -> date | None:
    lunes = lunes_de(fecha)
    if (fecha_hoy - lunes).days < 6 or (user.fecha_alta and lunes < user.fecha_alta):
        return None
    domingo = lunes + timedelta(days=6)
    registrados = db.scalar(select(func.count(ParteDiaria.id)).where(
        ParteDiaria.atleta_id == user.id, ParteDiaria.fecha.between(lunes, domingo),
    ))
    return lunes if registrados == 7 else None


def _destino_guardado(db, user, fecha, form):
    minimo = user.fecha_alta or date.min
    if form.get("accion") == "continuar" and fecha > minimo:
        pendiente = _ultimo_pendiente(db, user, fecha - timedelta(days=1), minimo)
        if pendiente is not None:
            return f"/parte?fecha={pendiente.isoformat()}&guardado={fecha.isoformat()}"
    return f"/parte?fecha={fecha.isoformat()}&ok=1"


def _base_context(db, user, fecha, fecha_hoy, contexto_formulario, *,
                  parte=None, form=None, errors=None, message=None, conflict=False,
                  edit_state_token=None, discard_token=None):
    return {
        **_calendario(db, user, fecha, fecha_hoy),
        "contexto_formulario": contexto_formulario,
        "parte": parte,
        "carga_registrada": pd.carga_diaria(parte),
        "tipos_diarios": dict(MCLEAN_TYPES),
        "form": form,
        "errores": errors or [],
        "message": message,
        "conflict": conflict,
        "edit_state_token": edit_state_token,
        "discard_token": discard_token,
        "molestia_zonas": pd.MOLESTIA_ZONAS,
        "tipos_entrenamiento": pd.TIPOS_SET,
        "items_diarias": DAILY_ITEMS,
        "descriptores_diarias": DAILY_DESCRIPTORES,
    }


def _render_form(request, user, db, *, fecha, fecha_hoy, contexto_formulario,
                 parte=None, form=None, errors=None, message=None, conflict=False,
                 edit_state_token=None, discard_token=None, status_code=200, guardado=None, semana_completa=None):
    # Use submitted form data for sessions/delete_ids on validation/conflict errors
    # to preserve user input; fall back to persisted parte data otherwise.
    # Multi-value retrieval preserves repeated form fields without discarding
    # newline-separated textarea input or changing single-value behavior.
    if form is not None and (status_code in (422, 409) or errors):
        if hasattr(form, "getlist"):
            sessions_items = [str(item) for item in form.getlist("sessions") if str(item).strip()]
            delete_items = [str(item) for item in form.getlist("delete_session_ids") if str(item).strip()]
            sessions_form = "\n".join(sessions_items)
            delete_form = ",".join(delete_items)
        else:
            sessions_form = form.get("sessions", "") or ""
            delete_form = form.get("delete_session_ids", "") or ""
    else:
        sessions_form = ""
        delete_form = ""
        if parte:
            sessions_form = _serialize_sessions(parte.sesiones)
            delete_form = _serialize_delete_ids(parte.sesiones)
    return templates.TemplateResponse(request, "atleta/parte.html", {
        **_base_context(
            db, user, fecha, fecha_hoy, contexto_formulario,
            parte=parte, form=form, errors=errors, message=message, conflict=conflict,
            edit_state_token=edit_state_token, discard_token=discard_token,
        ),
        "rpe_escala": rpe.RPE_ESCALA,
        "rpe_franjas": rpe.RPE_FRANJAS,
        "sueno_presets": SUENO_PRESETS,
        "sessions_form": sessions_form,
        "delete_form": delete_form,
        "guardado": guardado,
        "semana_completa": semana_completa,
    }, status_code=status_code)


def _render_mclean(request, user, db, *, fecha, fecha_hoy, contexto_formulario, parte=None,
                   form=None, errors=None, message=None, conflict=False, edit_state_token=None,
                   discard_token=None, review_token=None, status_code=200, guardado=None, semana_completa=None):
    zonas_seleccionadas = (
        _parse_zonas_form(form) if form is not None
        else (list(parte.molestia_zona) if parte and parte.molestia_zona else [])
    )
    return templates.TemplateResponse(request, "atleta/parte_mclean.html", {
        **_base_context(db, user, fecha, fecha_hoy, contexto_formulario,
                        parte=parte, form=form, errors=errors, message=message,
                        conflict=conflict, edit_state_token=edit_state_token, discard_token=discard_token),
        "mclean_items": MCLEAN_ITEMS, "session_types": MCLEAN_TYPES,
        "duracion_presets": DURACION_PRESETS, "sueno_presets": SUENO_PRESETS,
        "ultimo_entreno": _ultimo_entreno(db, user.id, fecha),
        "rpe_escala": rpe.RPE_ESCALA, "rpe_franjas": rpe.RPE_FRANJAS,
        "molestia_etiquetas": MOLESTIA_ETIQUETAS,
        "zonas_seleccionadas": zonas_seleccionadas,
        "review_token": review_token,
        "guardado": guardado,
        "semana_completa": semana_completa,
    }, status_code=status_code)


def _parse_mclean_form(form):
    errors = []
    payload = {name: form.get(name, "") for name, _, _ in MCLEAN_ITEMS}
    payload.update({name: form.get(name, "") for name in (
        "horas_sueno", "molestia_zona_otra", "molestia_dolor", "afecta_entrenamiento", "detalle_sintomas", "comentarios")})
    payload.update(version_cuestionario="mclean_1_5", molestia_zona=_parse_zonas_form(form))
    for name, label in (("hay_molestia", "molestias"), ("sintomas_enfermedad", "síntomas"),
                        ("entreno_hoy", "entrenamiento")):
        payload[name] = form.get(name)
        if payload[name] not in ("si", "no"):
            errors.append(f"Elegí Sí o No en la pregunta sobre {label}.")
    payload["duracion_total_min"] = form.get("duracion_total_min", "")
    payload["rpe_diario"] = form.get("rpe_diario", "")
    payload["tipo_entrenamiento_diario"] = form.get("tipo_entrenamiento_diario", "")
    return payload, [], errors


def _es_parte_historico(parte) -> bool:
    return parte is not None and parte.version_cuestionario == "historico_1_10"


def _fecha_iso(valor):
    if not isinstance(valor, str) or len(valor) != 10:
        return None
    try:
        fecha = date.fromisoformat(valor)
    except ValueError:
        return None
    return fecha if fecha.isoformat() == valor else None


def _error_fecha(request, user, db, fecha, fecha_hoy, mensaje, status_code):
    return templates.TemplateResponse(request, "atleta/_parte_fecha.html", {
        **_calendario(db, user, fecha, fecha_hoy), "error_fecha": mensaje,
    }, status_code=status_code)


def _validar_fecha(request, user, db, fecha, fecha_hoy):
    estado = estado_fecha(user, fecha, fecha_hoy)
    if estado == "futura":
        return _error_fecha(request, user, db, fecha, fecha_hoy, "Elegí hoy o una fecha anterior.", 422)
    if estado == "pre_alta":
        return _error_fecha(request, user, db, fecha, fecha_hoy,
                            "El parte se habilita a partir de tu fecha de alta.", 403)
    if estado == "baja":
        return _error_fecha(request, user, db, fecha, fecha_hoy, "Tu cuenta no puede registrar partes.", 403)
    return None


@router.get("", response_class=HTMLResponse)
async def formulario(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    _athlete_required(user)

    fecha_hoy = hoy()
    fechas = request.query_params.getlist("fecha")
    target_date = fecha_hoy if not fechas else (_fecha_iso(fechas[0]) if len(fechas) == 1 else None)
    if target_date is None:
        return _error_fecha(request, user, db, fecha_hoy, fecha_hoy, "Ingresá una fecha válida.", 422)
    error = _validar_fecha(request, user, db, target_date, fecha_hoy)
    if error is not None:
        return error

    parte, edit_token, discard_token = pd.get_today_state(db, user.id, target_date)
    contexto = issue_daily_form_token(atleta_id=user.id, fecha=target_date,
                                     registro_id=parte.id if parte else None)
    render = _render_form if _es_parte_historico(parte) else _render_mclean
    fecha_guardada = _fecha_iso(request.query_params.get("guardado"))
    if not (fecha_guardada and target_date < fecha_guardada <= fecha_hoy
            and db.scalar(select(ParteDiaria.id).where(
                ParteDiaria.atleta_id == user.id, ParteDiaria.fecha == fecha_guardada)) is not None):
        fecha_guardada = None
    guardado = fecha_guardada or (target_date if parte and request.query_params.get("ok") == "1" else None)
    semana = _semana_completa(db, user, guardado or target_date, fecha_hoy)
    return render(request, user, db, fecha=target_date, fecha_hoy=fecha_hoy, contexto_formulario=contexto,
                  parte=parte, edit_state_token=edit_token, discard_token=discard_token,
                  guardado=guardado, semana_completa=semana)


@router.post("", response_class=HTMLResponse)
async def guardar(request: Request, db: Session = Depends(get_db)):
    user = get_current_user(request, db)
    _athlete_required(user)

    fecha_hoy = hoy()
    form = await request.form()
    target_date = _fecha_iso(form.get("fecha"))
    contexto = form.get("contexto_formulario")
    firmado = verify_daily_form_token(contexto, atleta_id=user.id) if isinstance(contexto, str) else None
    fecha_firmada = _fecha_iso(firmado.payload["fecha"]) if firmado and firmado.payload else None
    fecha_visible = fecha_firmada or target_date or fecha_hoy
    campos_repetibles = {"sesion_id", "sesion_tipo", "sesion_minutos", "sesion_rpe",
                         "sesion_comentarios", "sesion_orden", "sessions", "delete_session_ids",
                         "molestia_zona"}
    if any(len(form.getlist(campo)) > 1 for campo in form if campo not in campos_repetibles):
        return _error_fecha(request, user, db, fecha_visible, fecha_hoy,
                            "El formulario contiene campos repetidos.", 422)
    if target_date is None or any(not isinstance(value, str) for _, value in form.multi_items()):
        return _error_fecha(request, user, db, fecha_visible, fecha_hoy,
                            "El formulario debe incluir una fecha válida y respuestas de texto.", 422)
    fechas_url = request.query_params.getlist("fecha")
    if (not firmado or not firmado.ok or target_date != fecha_firmada
            or (fechas_url and fechas_url != [target_date.isoformat()])):
        return _error_fecha(request, user, db, fecha_visible, fecha_hoy,
                            "Volvé a abrir el formulario de esta fecha antes de guardar.", 409)
    error = _validar_fecha(request, user, db, target_date, fecha_hoy)
    if error is not None:
        return error

    parte = pd.load_today(db, user.id, target_date)
    registro_id = firmado.payload["registro_id"]
    if registro_id is not None and (parte is None or parte.id != registro_id):
        return _error_fecha(request, user, db, target_date, fecha_hoy,
                            "El parte cambió. Volvé a abrir el formulario de esta fecha.", 409)

    render = partial(_render_form if _es_parte_historico(parte) else _render_mclean, request, user, db,
                     fecha=target_date, fecha_hoy=fecha_hoy, contexto_formulario=contexto)
    if not _es_parte_historico(parte):
        payload, delete_ids, parse_errors = _parse_mclean_form(form)
        original_token = form.get("edit_state_token") or ""
        review_token = form.get("review_token") or ""
        if parse_errors:
            return render(parte=parte, form=form, errors=parse_errors,
                conflict=bool(review_token), review_token=review_token or None,
                edit_state_token=original_token, discard_token=form.get("discard_token"), status_code=422)

        effective_token = original_token
        if review_token:
            fingerprint = pd.current_fingerprint(parte) if parte else ""
            verified = (verify_conflict_review_token(review_token, atleta_id=user.id, fecha=target_date,
                        registro_id=parte.id, current_fingerprint=fingerprint) if parte else None)
            if not verified or not verified.ok or form.get("confirmar_revision") != "si":
                fresh_review = (issue_conflict_review_token(atleta_id=user.id, fecha=target_date,
                                registro_id=parte.id, fingerprint=fingerprint) if parte else None)
                return render(parte=parte, form=form, conflict=True,
                    message="Revisá el registro actual y confirmá antes de guardar.",
                    review_token=fresh_review, edit_state_token=original_token,
                    discard_token=form.get("discard_token"), status_code=409)
            effective_token = issue_edit_state_token(atleta_id=user.id, fecha=target_date,
                              registro_id=parte.id, fingerprint=fingerprint)

        result = pd.save_daily_record(db, atleta_id=user.id, payload=payload,
            edit_state_token=effective_token, discard_token=form.get("discard_token"),
            confirm_discard_sessions=_parse_bool(form.get("confirm_discard_sessions")),
            explicit_delete_session_ids=delete_ids or None, contrato_sesiones="tipo_diario",
            solo_edicion=registro_id is not None or bool(review_token), fecha=target_date)
        if result.ok:
            return RedirectResponse(url=_destino_guardado(db, user, target_date, form), status_code=302)
        if result.status == pd.STATUS_CONFLICT and result.parte is None:
            return _error_fecha(request, user, db, target_date, fecha_hoy, result.message, 409)
        current = result.parte or parte
        if result.status == pd.STATUS_CONFLICT:
            fresh_review = (issue_conflict_review_token(atleta_id=user.id, fecha=target_date,
                            registro_id=current.id, fingerprint=pd.current_fingerprint(current)) if current else None)
            return render(parte=current, form=form, errors=result.errors,
                message=result.message, conflict=True, review_token=fresh_review,
                edit_state_token=original_token, discard_token=form.get("discard_token"), status_code=409)
        return render(parte=current, form=form, errors=result.errors,
            message=result.message, conflict=bool(review_token), review_token=review_token or None,
            edit_state_token=original_token, discard_token=form.get("discard_token") or result.discard_token,
            status_code=result.status)
    payload, delete_ids, allow_replace, parse_errors = _session_payload(form)
    if parse_errors:
        return render(
            parte=parte, form=form, errors=parse_errors,
            message="Hay errores en los datos enviados.",
            edit_state_token=form.get("edit_state_token"),
            discard_token=form.get("discard_token"),
            status_code=422,
        )

    result = pd.save_daily_record(
        db,
        atleta_id=user.id,
        payload=payload,
        edit_state_token=form.get("edit_state_token"),
        discard_token=form.get("discard_token"),
        confirm_discard_sessions=_parse_bool(form.get("confirm_discard_sessions")),
        explicit_delete_session_ids=delete_ids or None,
        allow_full_session_replacement=allow_replace,
        solo_edicion=True,
        fecha=target_date,
    )

    if result.ok:
        return RedirectResponse(url=_destino_guardado(db, user, target_date, form), status_code=302)

    if result.status == pd.STATUS_CONFLICT and result.parte is None:
        return _error_fecha(request, user, db, target_date, fecha_hoy, result.message, 409)
    return render(
        parte=result.parte or parte, form=form, errors=result.errors,
        message=result.message, conflict=result.status == pd.STATUS_CONFLICT,
        edit_state_token=result.edit_state_token or form.get("edit_state_token"),
        discard_token=result.discard_token or form.get("discard_token"),
        status_code=result.status,
    )
