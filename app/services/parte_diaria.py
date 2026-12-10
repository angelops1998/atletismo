"""Phase 2 core domain service for daily tracking (ParteDiaria).

Scope (service-level): validation/normalization, authoritative load recompute,
reported-day aggregation (missing != 0), conditional field cleanup, explicit
session operations (stable IDs, ownership binding, no implicit delete by
omission), transactional save with PG parent-row locking, Policy A stale-state
and create-race conflict handling (409 semantics at service result level),
and preserved signed discard-confirmation protocol.

No routers/templates/migrations/weekly-consumer changes. No ACWR/new alert
heuristics. PostgreSQL is authoritative for ``FOR UPDATE``/race behavior.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Optional

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from ..models.user import User
from .fechas_registro import estado_fecha
from sqlalchemy.orm import Session, selectinload
from sqlalchemy.orm.exc import StaleDataError

from ..models.parte_diaria import MOLESTIA_ZONAS, ParteDiaria
from ..models.sesion_entrenamiento import SesionEntrenamiento, TIPOS_ENTRENAMIENTO
from ..models.entrenamiento_principal import EntrenamientoPrincipal
from ..tiempo import hoy
from .parte_diaria_tokens import (
    issue_discard_token,
    issue_edit_state_token,
    record_state_fingerprint,
    session_state_fingerprint,
    sorted_normalized_sessions,
    verify_discard_token,
    verify_edit_state_token,
)

# HTTP-like status codes for Phase 3 mapping (service remains transport-agnostic).
STATUS_OK = 200
STATUS_VALIDATION = 422
STATUS_CONFLICT = 409
STATUS_FORBIDDEN = 403
STATUS_NOT_FOUND = 404
STATUS_INTERNAL = 500

MOLESTIA_ZONAS_SET = set(MOLESTIA_ZONAS)
TIPOS_SET = set(TIPOS_ENTRENAMIENTO)


@dataclass
class ServiceResult:
    ok: bool
    status: int
    message: Optional[str] = None
    errors: list[str] = field(default_factory=list)
    parte: Optional[ParteDiaria] = None
    edit_state_token: Optional[str] = None
    discard_token: Optional[str] = None
    current_fingerprint: Optional[str] = None
    conflict: bool = False
    stale: bool = False
    created: bool = False

    @property
    def data(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "status": self.status,
            "message": self.message,
            "errors": self.errors,
            "edit_state_token": self.edit_state_token,
            "discard_token": self.discard_token,
            "conflict": self.conflict,
            "stale": self.stale,
            "created": self.created,
        }


class DomainValidationError(ValueError):
    def __init__(self, errors: list[str]):
        super().__init__("; ".join(errors))
        self.errors = errors


def _dialect_name(db: Session) -> str:
    try:
        bind = db.get_bind()
        return (bind.dialect.name or "").lower() if bind else ""
    except Exception:
        return ""


def _supports_for_update(db: Session) -> bool:
    return _dialect_name(db) in {"postgresql"}


def _to_int(value: Any, *, name: str, min_v: int, max_v: int, required: bool) -> Optional[int]:
    if value is None or value == "":
        if required:
            raise DomainValidationError([f"{name} es requerido."])
        return None
    if isinstance(value, bool):
        raise DomainValidationError([f"{name} inválido."])
    if isinstance(value, int):
        n = value
    elif isinstance(value, float):
        if not value.is_integer():
            raise DomainValidationError([f"{name} debe ser un número entero."])
        n = int(value)
    elif isinstance(value, str):
        s = value.strip()
        if not s:
            if required:
                raise DomainValidationError([f"{name} es requerido."])
            return None
        try:
            # Accept integral representations (e.g. "6", "+6"); reject decimals.
            n = int(s)
        except (TypeError, ValueError):
            try:
                d = Decimal(s.replace(",", "."))
            except (InvalidOperation, TypeError, ValueError):
                raise DomainValidationError([f"{name} inválido."])
            if not d.is_finite() or d != d.to_integral_value():
                raise DomainValidationError([f"{name} debe ser un número entero."])
            if not min_v <= d <= max_v:
                raise DomainValidationError([f"{name} fuera de rango ({min_v}-{max_v})."])
            n = int(d)
    elif isinstance(value, Decimal):
        if not value.is_finite() or value != value.to_integral_value():
            raise DomainValidationError([f"{name} debe ser un número entero."])
        if not min_v <= value <= max_v:
            raise DomainValidationError([f"{name} fuera de rango ({min_v}-{max_v})."])
        n = int(value)
    else:
        raise DomainValidationError([f"{name} inválido."])
    if n < min_v or n > max_v:
        raise DomainValidationError([f"{name} fuera de rango ({min_v}-{max_v})."])
    return n


def _to_decimal(value: Any, *, name: str, min_v: Decimal, max_v: Decimal, required: bool) -> Optional[Decimal]:
    if value is None or value == "":
        if required:
            raise DomainValidationError([f"{name} es requerido."])
        return None
    try:
        d = value if isinstance(value, Decimal) else Decimal(str(value).strip().replace(",", "."))
    except (InvalidOperation, TypeError, ValueError):
        raise DomainValidationError([f"{name} inválido."])
    if not d.is_finite():
        raise DomainValidationError([f"{name} inválido."])
    if d < min_v or d > max_v:
        raise DomainValidationError([f"{name} fuera de rango ({min_v}-{max_v})."])
    exacto = d.quantize(Decimal("0.1"))
    if exacto != d:
        raise DomainValidationError([f"{name} admite como máximo una cifra decimal."])
    return exacto


def _to_bool(value: Any, *, name: str = "valor", required: bool = False, default: bool = False) -> bool:
    if value is None or value == "":
        if required:
            raise DomainValidationError([f"{name} es requerido."])
        return default
    if isinstance(value, bool):
        return value
    if isinstance(value, int) and not isinstance(value, bool):
        if value in (0, 1):
            return bool(value)
        raise DomainValidationError([f"{name} inválido."])
    if isinstance(value, str):
        s = value.strip().lower()
        if not s:
            if required:
                raise DomainValidationError([f"{name} es requerido."])
            return default
        if s in {"1", "true", "t", "yes", "y", "si", "sí", "on"}:
            return True
        if s in {"0", "false", "f", "no", "n", "off"}:
            return False
    raise DomainValidationError([f"{name} inválido."])


def _to_text(value: Any, *, max_len: Optional[int] = None) -> Optional[str]:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    if max_len is not None and len(s) > max_len:
        raise DomainValidationError([f"El texto supera el límite de {max_len} caracteres."])
    return s


def normalize_molestia_zona(zonas: Any) -> list[str]:
    if zonas is None:
        return []
    if isinstance(zonas, str):
        items = [z.strip() for z in zonas.split(",") if z.strip()]
    elif isinstance(zonas, Iterable):
        items = [str(z).strip() for z in zonas if str(z).strip()]
    else:
        items = [str(zonas).strip()]
    clean = sorted(set(items))
    invalid = [z for z in clean if z not in MOLESTIA_ZONAS_SET]
    if invalid:
        raise DomainValidationError(["Hay zonas de molestia inválidas."])
    return clean


def serialize_parte(parte: ParteDiaria) -> dict[str, Any]:
    sesiones = sorted(
        (serialize_session(s) for s in (parte.sesiones or [])),
        key=lambda s: (s.get("orden") or 10**9, s.get("id") or 10**9),
    )
    return {
        "id": parte.id,
        "registro_id": parte.id,
        "atleta_id": parte.atleta_id,
        "fecha": parte.fecha,
        "version_cuestionario": parte.version_cuestionario,
        **{name: getattr(parte, name) for name in ("mclean_sueno", "mclean_fatiga", "mclean_dolor_muscular", "mclean_estres", "mclean_animo")},
        "sueno_calidad": parte.sueno_calidad,
        "horas_sueno": parte.horas_sueno,
        "fatiga": parte.fatiga,
        "dolor_muscular": parte.dolor_muscular,
        "estres": parte.estres,
        "animo": parte.animo,
        "hay_molestia": bool(parte.hay_molestia),
        "molestia_zona": list(parte.molestia_zona) if parte.molestia_zona else [],
        "molestia_zona_otra": parte.molestia_zona_otra,
        "molestia_dolor": parte.molestia_dolor,
        "afecta_entrenamiento": parte.afecta_entrenamiento,
        "sintomas_enfermedad": bool(parte.sintomas_enfermedad),
        "detalle_sintomas": parte.detalle_sintomas,
        "comentarios": parte.comentarios,
        "entreno_hoy": bool(parte.entreno_hoy),
        "tipo_entrenamiento_diario": parte.tipo_entrenamiento_diario,
        "rpe_diario": parte.rpe_diario,
        "duracion_total_min": parte.duracion_total_min,
        "sessions": sesiones,
        "entrenamiento_principal": ({
            k: getattr(parte.entrenamiento_principal, k)
            for k in ("estructura_tipo", "series", "repeticiones_por_serie", "distancia_m",
                      "descanso_micro_min_s", "descanso_micro_max_s", "descanso_macro_min_s",
                      "descanso_macro_max_s", "tiempo_rep_min_s", "tiempo_rep_max_s")
        } if parte.entrenamiento_principal else None),
    }


def validate_principal_workout(raw: Any, *, entreno_hoy: bool) -> Optional[dict[str, Any]]:
    if not entreno_hoy:
        return None
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise DomainValidationError(["Estructura del entrenamiento principal inválida."])
    fields = ("series", "repeticiones_por_serie", "distancia_m", "descanso_micro_min_s",
              "descanso_micro_max_s", "descanso_macro_min_s", "descanso_macro_max_s",
              "tiempo_rep_min_s", "tiempo_rep_max_s")
    if raw.get("estructura_tipo") not in ("aerobico", "velocidad"):
        raise DomainValidationError(["Elegí Aeróbico o Velocidad."])
    out = {"estructura_tipo": raw["estructura_tipo"]}
    errors = []
    for field in fields:
        try:
            es_tiempo = field.endswith("_s")
            out[field] = _to_int(raw.get(field), name=field, min_v=0 if es_tiempo else 1,
                                 max_v=86400 if es_tiempo else 100000, required=True)
        except DomainValidationError as exc:
            errors.extend(exc.errors)
    for low, high in (("descanso_micro_min_s", "descanso_micro_max_s"),
                      ("descanso_macro_min_s", "descanso_macro_max_s"),
                      ("tiempo_rep_min_s", "tiempo_rep_max_s")):
        if low in out and high in out and out[low] > out[high]:
            errors.append(f"{low}: el mínimo no puede superar el máximo.")
    if errors:
        raise DomainValidationError(errors)
    return out


def serialize_session(s: SesionEntrenamiento) -> dict[str, Any]:
    return {
        "id": s.id,
        "orden": s.orden,
        "tipo_entrenamiento": s.tipo_entrenamiento,
        "duracion_min": s.duracion_min,
        "tipo_duracion": s.tipo_duracion,
        "rpe": s.rpe,
        "carga_sesion": s.carga_sesion,
        "comentarios_entrenamiento": s.comentarios_entrenamiento,
    }


def current_fingerprint(parte: ParteDiaria) -> str:
    data = serialize_parte(parte)
    return record_state_fingerprint(data, data.get("sessions") or [])


def current_session_fingerprint(parte: ParteDiaria) -> str:
    data = serialize_parte(parte)
    return session_state_fingerprint(data.get("sessions") or [])


def _lock_today_query(db: Session, atleta_id: int, fecha: date):
    stmt = (
        select(ParteDiaria)
        .options(selectinload(ParteDiaria.sesiones), selectinload(ParteDiaria.entrenamiento_principal))
        .where(ParteDiaria.atleta_id == atleta_id, ParteDiaria.fecha == fecha)
    )
    if _supports_for_update(db):
        stmt = stmt.with_for_update(of=ParteDiaria)
    return stmt


def _reload_fresh_after_lock(db: Session, atleta_id: int, fecha: date) -> Optional[ParteDiaria]:
    """Re-query after lock acquisition to avoid stale identity-map scalars/collections.

    Policy A requires fingerprints to reflect freshly loaded persisted state after
    ``SELECT ... FOR UPDATE`` lock + reload.
    """
    stmt = _lock_today_query(db, atleta_id, fecha)
    # populate_existing refreshes scalars for already-identity-mapped instances;
    # selectinload ensures the session collection reflects current DB state.
    stmt = stmt.execution_options(populate_existing=True)
    return db.execute(stmt).scalars().first()


def load_today_for_update(db: Session, atleta_id: int, fecha: Optional[date] = None) -> Optional[ParteDiaria]:
    """Load today's ParteDiaria with PG row lock (when supported) and fresh state."""
    f = fecha or hoy()
    return _reload_fresh_after_lock(db, atleta_id, f)


def load_today(db: Session, atleta_id: int, fecha: Optional[date] = None) -> Optional[ParteDiaria]:
    f = fecha or hoy()
    return (
        db.execute(
            select(ParteDiaria)
            .options(selectinload(ParteDiaria.sesiones), selectinload(ParteDiaria.entrenamiento_principal))
            .where(ParteDiaria.atleta_id == atleta_id, ParteDiaria.fecha == f)
        )
        .scalars()
        .first()
    )


def get_today_state(db: Session, atleta_id: int, fecha: Optional[date] = None) -> tuple[Optional[ParteDiaria], Optional[str], Optional[str]]:
    """Read today state and issue fresh tokens for current persisted state."""
    f = fecha or hoy()
    parte = load_today(db, atleta_id, f)
    if not parte:
        return None, None, None
    fp = current_fingerprint(parte)
    sfp = current_session_fingerprint(parte)
    edit_tok = issue_edit_state_token(
        atleta_id=atleta_id, fecha=f, registro_id=parte.id, fingerprint=fp
    )
    discard_tok = issue_discard_token(
        atleta_id=atleta_id, fecha=f, registro_id=parte.id, session_fingerprint=sfp
    )
    return parte, edit_tok, discard_tok


def resumen_mclean(parte: ParteDiaria) -> Optional[dict[str, Any]]:
    """Calculate McLean totals on demand, without mixing historical scales."""
    if parte.version_cuestionario != "mclean_1_5":
        return None
    values = [getattr(parte, name) for name in (
        "mclean_sueno", "mclean_fatiga", "mclean_dolor_muscular", "mclean_estres", "mclean_animo"
    )]
    if any(not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= 5 for value in values):
        raise DomainValidationError(["El parte McLean está incompleto o contiene valores inválidos."])
    total = sum(values)
    return {"suma": total, "promedio": total / len(values)}


def carga_sesion(duracion_min: int, rpe: int) -> int:
    return int(duracion_min) * int(rpe)


def carga_diaria(parte: Optional[ParteDiaria]) -> Optional[int]:
    """Carga diaria Foster; no convierte ni suma sesiones históricas."""
    from .carga_interna import carga_medida
    if parte is None:
        return None
    return carga_medida(parte.entreno_hoy, parte.rpe_diario, parte.duracion_total_min)


@dataclass
class WeeklyAggregation:
    carga_semanal: Optional[int]
    dias_reportados: int
    dias_con_entreno: int
    cargas_diarias: dict[str, Optional[int]]  # None: sin parte o entrenamiento sin medición


def aggregate_week_reported(
    db: Session, atleta_id: int, semana_lunes: date
) -> WeeklyAggregation:
    """Aggregate Mon-Sun using only reported daily records. Missing != 0."""
    dias = [semana_lunes.fromordinal(semana_lunes.toordinal() + i) for i in range(7)]
    rows = (
        db.execute(
            select(ParteDiaria).where(
                ParteDiaria.atleta_id == atleta_id, ParteDiaria.fecha.in_(dias)
            )
        )
        .scalars()
        .all()
    )
    by_fecha = {r.fecha: r for r in rows}
    cargas: dict[str, Optional[int]] = {}
    total = 0
    dias_entreno = 0
    for d in dias:
        r = by_fecha.get(d)
        if not r:
            cargas[d.isoformat()] = None  # missing != 0
            total = None
            continue
        cd = carga_diaria(r)
        cargas[d.isoformat()] = cd
        if cd is None:
            total = None
        elif total is not None:
            total += cd
        if r.entreno_hoy:
            dias_entreno += 1
    return WeeklyAggregation(
        carga_semanal=total if by_fecha else None,
        dias_reportados=len(by_fecha),
        dias_con_entreno=dias_entreno,
        cargas_diarias=cargas,
    )


def validate_and_normalize_wellness(data: dict[str, Any]) -> dict[str, Any]:
    errors: list[str] = []
    out: dict[str, Any] = {}

    def req_int(name: str, lo: int, hi: int) -> None:
        try:
            out[name] = _to_int(data.get(name), name=name, min_v=lo, max_v=hi, required=True)
        except DomainValidationError as e:
            errors.extend(e.errors)

    legacy_fields = ("sueno_calidad", "fatiga", "dolor_muscular", "estres", "animo")
    mclean_fields = ("mclean_sueno", "mclean_fatiga", "mclean_dolor_muscular", "mclean_estres", "mclean_animo")
    version = data.get("version_cuestionario", "historico_1_10")
    if version not in ("historico_1_10", "mclean_1_5"):
        raise DomainValidationError(["Versión del cuestionario inválida."])
    out["version_cuestionario"] = version
    selected, other, maximum = (mclean_fields, legacy_fields, 5) if version == "mclean_1_5" else (legacy_fields, mclean_fields, 10)
    for name in selected:
        req_int(name, 1, maximum)
    if any(data.get(name) not in (None, "") for name in other):
        errors.append("No se pueden mezclar respuestas de distintas versiones.")

    try:
        out["horas_sueno"] = _to_decimal(
            data.get("horas_sueno"),
            name="horas_sueno",
            min_v=Decimal("0"),
            max_v=Decimal("24"),
            required=True,
        )
    except DomainValidationError as e:
        errors.extend(e.errors)

    hay_molestia = _to_bool(data.get("hay_molestia"), name="hay_molestia", default=False)
    out["hay_molestia"] = hay_molestia
    if hay_molestia:
        try:
            zonas = normalize_molestia_zona(data.get("molestia_zona"))
        except DomainValidationError as e:
            errors.extend(e.errors)
            zonas = []
        if not zonas:
            errors.append("Seleccioná al menos una zona de molestia.")
        out["molestia_zona"] = zonas or None
        if "otro" in (zonas or []):
            otra = _to_text(data.get("molestia_zona_otra"), max_len=120)
            if not otra:
                errors.append("Indicá la otra zona de molestia.")
            out["molestia_zona_otra"] = otra
        else:
            out["molestia_zona_otra"] = None
        try:
            out["molestia_dolor"] = _to_int(
                data.get("molestia_dolor"), name="molestia_dolor", min_v=1, max_v=10, required=True
            )
        except DomainValidationError as e:
            errors.extend(e.errors)
        try:
            out["afecta_entrenamiento"] = _to_int(
                data.get("afecta_entrenamiento"),
                name="afecta_entrenamiento",
                min_v=0,
                max_v=3,
                required=True,
            )
        except DomainValidationError as e:
            errors.extend(e.errors)
    else:
        out["molestia_zona"] = None
        out["molestia_zona_otra"] = None
        out["molestia_dolor"] = None
        out["afecta_entrenamiento"] = None

    sintomas = _to_bool(data.get("sintomas_enfermedad"), name="sintomas_enfermedad", default=False)
    out["sintomas_enfermedad"] = sintomas
    out["detalle_sintomas"] = _to_text(data.get("detalle_sintomas"), max_len=1000) if sintomas else None

    out["comentarios"] = _to_text(data.get("comentarios"), max_len=1000)
    out["entreno_hoy"] = _to_bool(data.get("entreno_hoy"), name="entreno_hoy", default=False)

    if errors:
        raise DomainValidationError(errors)
    return out


def validate_and_normalize_sessions(
    raw_sessions: Any, *, entreno_hoy: bool
) -> list[dict[str, Any]]:
    errors: list[str] = []
    if raw_sessions is None:
        raw_sessions = []
    if not isinstance(raw_sessions, list):
        raise DomainValidationError(["sessions debe ser una lista."])

    normalized: list[dict[str, Any]] = []
    for idx, raw in enumerate(raw_sessions):
        if not isinstance(raw, dict):
            errors.append(f"Sesión {idx + 1} inválida.")
            continue
        try:
            sid_norm = _to_int(raw.get("id"), name=f"Sesión {idx + 1}: id",
                               min_v=1, max_v=2_147_483_647, required=False)
        except DomainValidationError as exc:
            errors.extend(exc.errors)
            continue
        tipo = _to_text(raw.get("tipo_entrenamiento"))
        if not tipo or tipo not in TIPOS_SET:
            errors.append(f"Sesión {idx + 1}: tipo_entrenamiento inválido.")
            continue
        try:
            dur = _to_int(raw.get("duracion_min"), name=f"Sesión {idx + 1} duracion_min", min_v=1, max_v=10**6, required=True)
            rpe = _to_int(raw.get("rpe"), name=f"Sesión {idx + 1} rpe", min_v=1, max_v=10, required=True)
            orden = _to_int(raw.get("orden"), name=f"Sesión {idx + 1} orden", min_v=0, max_v=10**6, required=False)
        except DomainValidationError as e:
            errors.extend(e.errors)
            continue
        if dur is None or rpe is None:
            continue
        normalized.append(
            {
                "id": sid_norm,
                "orden": orden if orden is not None else idx + 1,
                "tipo_entrenamiento": tipo,
                "duracion_min": dur,
                "rpe": rpe,
                "carga_sesion": carga_sesion(dur, rpe),
                "comentarios_entrenamiento": _to_text(raw.get("comentarios_entrenamiento")),
            }
        )

    if entreno_hoy and not normalized:
        errors.append("Agregá al menos una sesión válida cuando entrenaste hoy.")
    if not entreno_hoy:
        # entreno_hoy=false means zero sessions persisted; caller must not pass sessions
        # except through discard/explicit replacement flow. Service enforces empty result.
        normalized = []

    # Stable ordering
    normalized.sort(key=lambda s: (s.get("orden") or 10**9, s.get("id") or 10**9))
    for i, s in enumerate(normalized, start=1):
        if s.get("orden") is None:
            s["orden"] = i

    if errors:
        raise DomainValidationError(errors)
    return normalized


def _sessions_match_state(parte: ParteDiaria, desired_sessions: list[dict[str, Any]]) -> bool:
    """Used to detect no-op / whether submitted state already means no sessions."""
    current = sorted_normalized_sessions(serialize_parte(parte).get("sessions") or [])
    desired = sorted_normalized_sessions(desired_sessions)
    # Compare canonical fields relevant to persisted state
    def key(s):
        return {k: s.get(k) for k in ["id", "orden", "tipo_entrenamiento", "duracion_min", "rpe", "carga_sesion", "comentarios_entrenamiento"]}
    return [key(s) for s in current] == [key(s) for s in desired]


def _apply_sessions(
    db: Session,
    parte: ParteDiaria,
    desired_sessions: list[dict[str, Any]],
    *,
    allow_delete_omitted: bool = False,
    explicit_delete_ids: Optional[set[int]] = None,
    contrato_sesiones: str = "historico",
) -> None:
    """Apply explicit session operations. Default: no implicit delete by omission."""
    explicit_delete_ids = explicit_delete_ids or set()
    current_by_id = {s.id: s for s in (parte.sesiones or []) if s.id is not None}
    desired_ids = {s["id"] for s in desired_sessions if s.get("id") is not None}

    # Ownership/binding: every referenced id must belong to locked record.
    for ref_id in desired_ids | explicit_delete_ids:
        if ref_id not in current_by_id:
            raise DomainValidationError([f"Sesión {ref_id} no pertenece al registro actual."])

    if desired_ids & explicit_delete_ids:
        raise DomainValidationError(["Una sesión no puede actualizarse y eliminarse simultáneamente."])

    # Deletes: explicit only, unless validated full replacement mode.
    if allow_delete_omitted:
        to_delete = set(current_by_id.keys()) - desired_ids
    else:
        to_delete = set(explicit_delete_ids)
        # Any current id omitted but not explicitly deleted is preserved.
        # (We do not auto-delete; desired list represents upserts/adds.)

    for did in to_delete:
        obj = current_by_id.get(did)
        if obj is not None:
            db.delete(obj)

    # Refresh map after deletes
    db.flush()
    current_by_id = {s.id: s for s in (parte.sesiones or []) if s.id is not None}

    # Upsert/update and add
    for ds in desired_sessions:
        sid = ds.get("id")
        if sid is not None and sid in current_by_id:
            obj = current_by_id[sid]
            obj.orden = ds["orden"]
            obj.tipo_entrenamiento = ds["tipo_entrenamiento"]
            if obj.tipo_duracion == "no_especificada":
                if obj.duracion_min != ds["duracion_min"] or obj.rpe != ds["rpe"]:
                    raise DomainValidationError(["No se pueden modificar duración o RPE de una sesión histórica sin semántica especificada."])
            else:
                if contrato_sesiones != "trabajo_principal" and (
                    obj.duracion_min != ds["duracion_min"] or obj.rpe != ds["rpe"]
                ):
                    raise DomainValidationError(["La edición de minutos de trabajo principal requiere el contrato correspondiente."])
                if contrato_sesiones == "trabajo_principal":
                    obj.duracion_min = ds["duracion_min"]
                    obj.rpe = ds["rpe"]
                    obj.carga_sesion = ds["carga_sesion"]
            obj.comentarios_entrenamiento = ds["comentarios_entrenamiento"]
        elif sid is None:
            parte.sesiones.append(
                SesionEntrenamiento(
                    orden=ds["orden"],
                    tipo_entrenamiento=ds["tipo_entrenamiento"],
                    duracion_min=ds["duracion_min"],
                    tipo_duracion=("trabajo_principal" if contrato_sesiones == "trabajo_principal" else "no_especificada"),
                    rpe=ds["rpe"],
                    carga_sesion=ds["carga_sesion"],
                    comentarios_entrenamiento=ds["comentarios_entrenamiento"],
                )
            )
        # if sid provided but deleted explicitly in same request, ignore (conflict avoided by validation)

    db.flush()


def _apply_wellness(parte: ParteDiaria, norm: dict[str, Any]) -> None:
    for k, v in norm.items():
        if k in ("sessions", "entrenamiento_principal"):
            continue
        setattr(parte, k, v)


def _fresh_tokens(parte: ParteDiaria) -> tuple[str, str]:
    fp = current_fingerprint(parte)
    sfp = current_session_fingerprint(parte)
    edit_tok = issue_edit_state_token(
        atleta_id=parte.atleta_id, fecha=parte.fecha, registro_id=parte.id, fingerprint=fp
    )
    discard_tok = issue_discard_token(
        atleta_id=parte.atleta_id, fecha=parte.fecha, registro_id=parte.id, session_fingerprint=sfp
    )
    return edit_tok, discard_tok


def _conflict_result(
    db: Session,
    atleta_id: int,
    fecha: date,
    message: str,
    *,
    stale: bool = False,
) -> ServiceResult:
    db.rollback()
    parte = load_today(db, atleta_id, fecha)
    edit_tok = discard_tok = None
    if parte:
        try:
            # no lock needed for token issuance; reflects current committed state
            db.refresh(parte)
        except Exception:
            parte = load_today(db, atleta_id, fecha)
        if parte:
            edit_tok, discard_tok = _fresh_tokens(parte)
    return ServiceResult(
        ok=False,
        status=STATUS_CONFLICT,
        message=message,
        parte=parte,
        edit_state_token=edit_tok,
        discard_token=discard_tok,
        current_fingerprint=current_fingerprint(parte) if parte else None,
        conflict=True,
        stale=stale,
        errors=[message],
    )


def _validar_titular(db: Session, atleta_id: int, fecha: date) -> None:
    # Un bloqueo compartido permite altas concurrentes del parte y evita que
    # una baja o un cambio de alta se confirme mientras se guarda.
    atleta = (db.query(User).filter(User.id == atleta_id, User.role == "atleta")
              .populate_existing().with_for_update(read=True).first())
    if atleta is None or estado_fecha(atleta, fecha, hoy()) not in ("aplicable", "alta_desconocida"):
        raise DomainValidationError(["El atleta no está habilitado para registrar esa fecha."])


def save_daily_record(
    db: Session,
    *,
    atleta_id: int,
    payload: dict[str, Any],
    edit_state_token: Optional[str] = None,
    discard_token: Optional[str] = None,
    confirm_discard_sessions: bool = False,
    explicit_delete_session_ids: Optional[Iterable[int]] = None,
    allow_full_session_replacement: bool = False,
    contrato_sesiones: str = "historico",
    solo_edicion: bool = False,
    fecha: Optional[date] = None,
    # Test-only concurrency coordination (Phase 2.2). No effect in production.
    _test_after_create_observed_missing: Any = None,
    _test_before_create_insert: Any = None,
    _test_on_create_integrity_error: Any = None,
) -> ServiceResult:
    """Create/update the selected daily record transactionally with Policy A.

    - Server date authority: ``fecha`` defaults to ``hoy()`` and must be eligible.
    - Existing record mutations require valid edit-state token verified AFTER
      ``FOR UPDATE`` lock + reload. Stale/tamper/wrong binding => 409, no write.
    - ``IntegrityError`` on create race => rollback+reload => 409, no blind reapply.
    - ``entreno_hoy`` true->false with existing sessions requires valid discard
      token + explicit confirmation (preserved protocol); stale => conflict, no delete.
    """
    target_fecha = fecha or hoy()
    try:
        explicit_delete_ids = {
            _to_int(x, name="Identificador de sesión", min_v=1, max_v=2_147_483_647, required=True)
            for x in (explicit_delete_session_ids or [])
        }
        if contrato_sesiones not in ("historico", "trabajo_principal", "tipo_diario"):
            raise DomainValidationError(["Contrato de sesiones inválido."])
        wellness = validate_and_normalize_wellness(payload)
        if contrato_sesiones == "tipo_diario":
            wellness["rpe_diario"] = (
                _to_int(payload.get("rpe_diario"), name="RPE diario", min_v=1, max_v=10, required=True)
                if wellness["entreno_hoy"] else None
            )
            wellness["duracion_total_min"] = (
                _to_int(payload.get("duracion_total_min"), name="Duración total", min_v=1, max_v=1440, required=True)
                if wellness["entreno_hoy"] else None
            )
            tipo = payload.get("tipo_entrenamiento_diario")
            if wellness["entreno_hoy"] and tipo not in ("aerobico", "lactico", "velocidad", "fuerza"):
                raise DomainValidationError(["Elegí un tipo de entrenamiento válido."])
            wellness["tipo_entrenamiento_diario"] = tipo if wellness["entreno_hoy"] else None
            if payload.get("sessions") or explicit_delete_ids or payload.get("entrenamiento_principal"):
                raise DomainValidationError(["El parte diario conserva la estructura y las sesiones históricas."])
        elif any(payload.get(c) not in (None, "") for c in (
            "rpe_diario", "duracion_total_min", "tipo_entrenamiento_diario",
        )):
            raise DomainValidationError(["La medición diaria requiere el contrato vigente."])
        sessions = validate_and_normalize_sessions(
            payload.get("sessions"),
            # The structured principal workout is independent from legacy
            # individual sessions. New /parte submissions may have no session rows.
            entreno_hoy=bool(wellness["entreno_hoy"] and payload.get("sessions")),
        )
        principal = validate_principal_workout(
            payload.get("entrenamiento_principal"), entreno_hoy=wellness["entreno_hoy"]
        )
    except DomainValidationError as e:
        return ServiceResult(
            ok=False, status=STATUS_VALIDATION, message="Datos inválidos.", errors=e.errors
        )

    create_attempted = False
    try:
        _validar_titular(db, atleta_id, target_fecha)
        parte = load_today_for_update(db, atleta_id, target_fecha)

        if parte is None:
            if solo_edicion:
                db.rollback()
                return ServiceResult(ok=False, status=STATUS_CONFLICT,
                                     message="El parte ya no existe. Volvé a abrir el formulario.")
            if wellness["entreno_hoy"] and not principal and not sessions and contrato_sesiones != "tipo_diario":
                raise DomainValidationError(["Agregá una sesión o la estructura del entrenamiento principal."])
            if any(session.get("id") is not None for session in sessions) or explicit_delete_ids:
                raise DomainValidationError(["Una sesión existente no pertenece a un parte nuevo."])
            # Create path
            create_attempted = True
            if callable(_test_after_create_observed_missing):
                _test_after_create_observed_missing(db, atleta_id, target_fecha)
            elif _test_after_create_observed_missing is not None and hasattr(_test_after_create_observed_missing, "wait"):
                _test_after_create_observed_missing.wait(timeout=15)
            if not wellness["entreno_hoy"]:
                sessions = []
            new = ParteDiaria(atleta_id=atleta_id, fecha=target_fecha)
            _apply_wellness(new, wellness)
            if principal:
                new.entrenamiento_principal = EntrenamientoPrincipal(**principal)
            db.add(new)
            # Add sessions
            if sessions:
                for ds in sessions:
                    new.sesiones.append(
                        SesionEntrenamiento(
                            orden=ds["orden"],
                            tipo_entrenamiento=ds["tipo_entrenamiento"],
                            duracion_min=ds["duracion_min"],
                            tipo_duracion=("trabajo_principal" if contrato_sesiones == "trabajo_principal" else "no_especificada"),
                            rpe=ds["rpe"],
                            carga_sesion=ds["carga_sesion"],
                            comentarios_entrenamiento=ds["comentarios_entrenamiento"],
                        )
                    )
            # This seam is deliberately before the flush that issues INSERT.
            # Both service calls can therefore rendezvous after observing the
            # missing row but before either reaches PostgreSQL's unique key.
            if callable(_test_before_create_insert):
                _test_before_create_insert(db, new)
            elif _test_before_create_insert is not None and hasattr(_test_before_create_insert, "wait"):
                _test_before_create_insert.wait(timeout=15)
            db.flush()
            db.commit()
            db.refresh(new)
            edit_tok, discard_tok2 = _fresh_tokens(new)
            return ServiceResult(
                ok=True,
                status=STATUS_OK,
                message="Registro diario guardado.",
                parte=new,
                edit_state_token=edit_tok,
                discard_token=discard_tok2,
                current_fingerprint=current_fingerprint(new),
                created=True,
            )

        # Existing record: Policy A edit-state verification AFTER lock+reload.
        current_fp = current_fingerprint(parte)
        ver = verify_edit_state_token(
            edit_state_token or "",
            atleta_id=atleta_id,
            fecha=target_fecha,
            registro_id=parte.id,
            current_fingerprint=current_fp,
        )
        if not ver.ok:
            return _conflict_result(
                db,
                atleta_id,
                target_fecha,
                "Tu información está desactualizada. Recargá el registro actual antes de guardar.",
                stale=True,
            )

        if wellness["version_cuestionario"] != parte.version_cuestionario:
            raise DomainValidationError(["No se puede cambiar la versión de un parte existente."])
        # También registra ajustes que solo afectan sesiones o planificación.
        parte.actualizado = func.now()
        if contrato_sesiones != "tipo_diario" and not wellness["entreno_hoy"]:
            wellness.update(rpe_diario=None, duracion_total_min=None, tipo_entrenamiento_diario=None)
        if contrato_sesiones == "tipo_diario":
            _apply_wellness(parte, wellness)
            db.commit()
            db.refresh(parte)
            edit_tok2, discard_tok2 = _fresh_tokens(parte)
            return ServiceResult(ok=True, status=STATUS_OK, message="Registro diario actualizado.",
                parte=parte, edit_state_token=edit_tok2, discard_token=discard_tok2,
                current_fingerprint=current_fingerprint(parte))
        was_training = bool(parte.entreno_hoy)
        had_training_details = bool(parte.sesiones or parte.entrenamiento_principal)
        if wellness["entreno_hoy"] and not was_training and not principal and not sessions and not parte.sesiones and not parte.entrenamiento_principal:
            raise DomainValidationError(["Agregá una sesión o la estructura del entrenamiento principal."])

        has_existing_sessions = bool(parte.sesiones)
        turning_off_training = bool(parte.entreno_hoy) and not bool(wellness["entreno_hoy"])
        if turning_off_training and has_existing_sessions:
            # Preserve discard-confirmation protocol (no silent delete).
            current_sfp = current_session_fingerprint(parte)
            if not confirm_discard_sessions or not discard_token:
                # Step 1 / intent: no deletion, issue discard token for current state.
                db.rollback()
                parte = load_today(db, atleta_id, target_fecha)
                edit_tok2, discard_tok2 = _fresh_tokens(parte) if parte else (None, None)
                return ServiceResult(
                    ok=False,
                    status=STATUS_VALIDATION,
                    message="Confirmá explícitamente el descarte de las sesiones existentes antes de guardar sin entrenamiento.",
                    errors=["Se requiere confirmación explícita para descartar sesiones."],
                    parte=parte,
                    edit_state_token=edit_tok2,
                    discard_token=discard_tok2 or issue_discard_token(
                        atleta_id=atleta_id, fecha=target_fecha, registro_id=parte.id, session_fingerprint=current_sfp
                    ),
                    current_fingerprint=current_fingerprint(parte) if parte else current_fp,
                    conflict=False,
                )
            dver = verify_discard_token(
                discard_token,
                atleta_id=atleta_id,
                fecha=target_fecha,
                registro_id=parte.id,
                current_session_fingerprint=current_sfp,
            )
            if not dver.ok:
                return _conflict_result(
                    db,
                    atleta_id,
                    target_fecha,
                    "La confirmación de descarte es inválida o está desactualizada. Recargá el registro actual.",
                    stale=True,
                )
            # Authorized discard in same locked tx
            for s in list(parte.sesiones or []):
                db.delete(s)
            parte.entreno_hoy = False
            _apply_wellness(parte, {**wellness, "entreno_hoy": False})
            db.commit()
            db.refresh(parte)
            edit_tok2, discard_tok2 = _fresh_tokens(parte)
            return ServiceResult(
                ok=True,
                status=STATUS_OK,
                message="Registro diario actualizado (sesiones descartadas).",
                parte=parte,
                edit_state_token=edit_tok2,
                discard_token=discard_tok2,
                current_fingerprint=current_fingerprint(parte),
            )

        # Normal update
        if not wellness["entreno_hoy"]:
            sessions = []
            # If currently has sessions but not turning off training in the guarded
            # branch above, keep safe: require discard path. (Should be unreachable.)
            if has_existing_sessions and not parte.entreno_hoy:
                pass
            elif has_existing_sessions and parte.entreno_hoy:
                # covered by turning_off_training
                pass

        _apply_wellness(parte, wellness)
        if principal:
            if parte.entrenamiento_principal is None:
                parte.entrenamiento_principal = EntrenamientoPrincipal(**principal)
            else:
                for key, value in principal.items():
                    setattr(parte.entrenamiento_principal, key, value)
        if wellness["entreno_hoy"]:
            _apply_sessions(
                db,
                parte,
                sessions,
                allow_delete_omitted=allow_full_session_replacement,
                explicit_delete_ids=explicit_delete_ids,
                contrato_sesiones=contrato_sesiones,
            )
            parte.entreno_hoy = True
            if had_training_details or not was_training:
                remaining = db.query(SesionEntrenamiento.id).filter(
                    SesionEntrenamiento.parte_diaria_id == parte.id
                ).first()
                if not remaining and not parte.entrenamiento_principal:
                    raise DomainValidationError(["Agregá una sesión o conservá una planificación antes de guardar entrenamiento."])
        else:
            # entreno_hoy false and no discard-needed case (no existing sessions)
            for s in list(parte.sesiones or []):
                db.delete(s)
            parte.entreno_hoy = False

        db.commit()
        db.refresh(parte)
        edit_tok2, discard_tok2 = _fresh_tokens(parte)
        return ServiceResult(
            ok=True,
            status=STATUS_OK,
            message="Registro diario actualizado.",
            parte=parte,
            edit_state_token=edit_tok2,
            discard_token=discard_tok2,
            current_fingerprint=current_fingerprint(parte),
        )
    except DomainValidationError as e:
        db.rollback()
        return ServiceResult(
            ok=False, status=STATUS_VALIDATION, message="Datos inválidos.", errors=e.errors
        )
    except IntegrityError as exc:
        if create_attempted and callable(_test_on_create_integrity_error):
            _test_on_create_integrity_error(db, atleta_id, target_fecha, exc)
        return _conflict_result(
            db,
            atleta_id,
            target_fecha,
            "Conflicto al guardar el registro diario. Recargá los datos actuales y volvé a intentarlo.",
            stale=True,
        )
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        # Do not expose raw internal exception details to callers (Phase 3 safety).
        return ServiceResult(
            ok=False,
            status=500,
            message="No se pudo guardar el registro diario.",
            errors=["Error interno al guardar el registro diario."],
        )


def discard_sessions(
    db: Session,
    *,
    atleta_id: int,
    edit_state_token: Optional[str],
    discard_token: Optional[str],
    confirm: bool,
    fecha: Optional[date] = None,
) -> ServiceResult:
    """Preserved discard-confirmation protocol as an explicit service operation."""
    target_fecha = fecha or hoy()
    if not confirm or not discard_token:
        parte = load_today(db, atleta_id, target_fecha)
        edit_tok2 = discard_tok2 = None
        if parte:
            edit_tok2, discard_tok2 = _fresh_tokens(parte)
        return ServiceResult(
            ok=False,
            status=STATUS_VALIDATION,
            message="Confirmación explícita requerida para descartar sesiones.",
            errors=["Confirmación requerida."],
            parte=parte,
            edit_state_token=edit_tok2,
            discard_token=discard_tok2,
        )

    try:
        _validar_titular(db, atleta_id, target_fecha)
        parte = load_today_for_update(db, atleta_id, target_fecha)
        if not parte:
            db.rollback()
            return ServiceResult(
                ok=False, status=STATUS_NOT_FOUND, message="No existe registro diario para hoy.", errors=["Registro no encontrado."]
            )
        # Verify edit-state (no weakening) + discard token against locked current state
        current_fp = current_fingerprint(parte)
        ever = verify_edit_state_token(
            edit_state_token or "",
            atleta_id=atleta_id,
            fecha=target_fecha,
            registro_id=parte.id,
            current_fingerprint=current_fp,
        )
        if not ever.ok:
            return _conflict_result(
                db, atleta_id, target_fecha,
                "Tu información está desactualizada. Recargá el registro actual antes de descartar sesiones.",
                stale=True,
            )
        current_sfp = current_session_fingerprint(parte)
        dver = verify_discard_token(
            discard_token,
            atleta_id=atleta_id,
            fecha=target_fecha,
            registro_id=parte.id,
            current_session_fingerprint=current_sfp,
        )
        if not dver.ok:
            return _conflict_result(
                db, atleta_id, target_fecha,
                "La confirmación de descarte es inválida o está desactualizada. Recargá el registro actual.",
                stale=True,
            )
        for s in list(parte.sesiones or []):
            db.delete(s)
        parte.entreno_hoy = False
        db.commit()
        db.refresh(parte)
        edit_tok2, discard_tok2 = _fresh_tokens(parte)
        return ServiceResult(
            ok=True,
            status=STATUS_OK,
            message="Sesiones descartadas.",
            parte=parte,
            edit_state_token=edit_tok2,
            discard_token=discard_tok2,
            current_fingerprint=current_fingerprint(parte),
        )
    except DomainValidationError as exc:
        db.rollback()
        return ServiceResult(ok=False, status=STATUS_VALIDATION, errors=exc.errors)
    except IntegrityError:
        return _conflict_result(
            db, atleta_id, target_fecha, "Conflicto al descartar sesiones. Recargá e intentá de nuevo.", stale=True
        )
    except Exception:
        try:
            db.rollback()
        except Exception:
            pass
        return ServiceResult(
            ok=False,
            status=500,
            message="No se pudo descartar sesiones.",
            errors=["Error interno al descartar sesiones."],
        )


__all__ = [
    "ServiceResult",
    "DomainValidationError",
    "STATUS_OK",
    "STATUS_VALIDATION",
    "STATUS_CONFLICT",
    "STATUS_FORBIDDEN",
    "STATUS_NOT_FOUND",
    "STATUS_INTERNAL",
    "load_today",
    "load_today_for_update",
    "get_today_state",
    "serialize_parte",
    "serialize_session",
    "current_fingerprint",
    "current_session_fingerprint",
    "resumen_mclean",
    "carga_sesion",
    "carga_diaria",
    "aggregate_week_reported",
    "validate_and_normalize_wellness",
    "validate_and_normalize_sessions",
    "save_daily_record",
    "discard_sessions",
]
