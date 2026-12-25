"""Exportación semanal/periódica a CSV desde partes diarios y asistencias.

Nunca consulta la tabla histórica ``partes_semanales``: trabaja únicamente sobre
``users``, ``partes_diarios`` y ``asistencias``.
"""
from __future__ import annotations

from collections import defaultdict
import csv
from datetime import date, timedelta
import io
import re
from statistics import mean
import unicodedata

from sqlalchemy.orm import Session, selectinload

from ..models.asistencia import Asistencia
from ..models.parte_diaria import ParteDiaria
from ..models.user import User
from ..tiempo import hora_local, hoy, lunes_de
from .carga_interna import carga_medida
from .fechas_registro import completar_rango, fecha_consulta as parsear_fecha_filtro
from . import pruebas, seguimiento_diario

MAX_DIAS_EXPORTACION = 366
SEMANAS_VALIDAS = ("actual", "pasada")
TIPOS_EXPORTACION = ("resumen", "diario")
DELIMITADORES_VALIDOS = (";", ",")

_PREFIJOS_FORMULA = ("=", "+", "-", "@", "\t", "\r", "\n")
_DIAS_SEMANA = (
    "Lunes",
    "Martes",
    "Miércoles",
    "Jueves",
    "Viernes",
    "Sábado",
    "Domingo",
)
_TIPOS_ENTRENAMIENTO = {
    "aerobico": "Aeróbico",
    "lactico": "Láctico",
    "velocidad": "Velocidad",
    "fuerza": "Fuerza",
}
_ESTADOS_ASISTENCIA = {
    "presente": "Presente",
    "ausente": "Ausente",
    "justificado": "Justificado",
}

ENCABEZADOS_RESUMEN = [
    "ID",
    "Nombre",
    "Categoría",
    "Prueba principal",
    "Estado",
    "Desde",
    "Hasta",
    "Días esperados",
    "Partes registrados",
    "Cobertura %",
    "Días entrenados",
    "Días descanso",
    "Promedio McLean (1-5)",
    "Promedio sueño (h)",
    "RPE diario promedio",
    "Carga registrada (UA)",
    "Días con molestia",
    "Días con síntomas",
    "Asistencias presentes",
    "Ausentes",
    "Justificados",
]

ENCABEZADOS_DIARIO = [
    "Fecha",
    "Día",
    "ID atleta",
    "Nombre",
    "Categoría",
    "Versión cuestionario",
    "Fatiga",
    "Calidad sueño",
    "Dolor muscular",
    "Estrés",
    "Ánimo",
    "McLean suma (5-25)",
    "McLean promedio (1-5)",
    "Horas sueño",
    "Entrenó",
    "Tipo entrenamiento",
    "Duración (min)",
    "RPE diario",
    "Carga diaria (UA)",
    "Molestia",
    "Zonas molestia",
    "Dolor (1-10)",
    "Afecta entrenamiento",
    "Síntomas",
    "Detalle síntomas",
    "Comentarios",
    "Asistencia del día",
    "Registro retroactivo",
]


def rango_semana_calendario(fecha_ref: date) -> tuple[date, date]:
    """Devuelve (lunes, domingo) de la semana calendario que contiene ``fecha_ref``."""
    lunes = lunes_de(fecha_ref)
    return lunes, lunes + timedelta(days=6)


def resolver_semana(semana: str, hoy_local: date | None = None) -> tuple[date, date]:
    """Resuelve ``actual`` o ``pasada`` a su rango calendario lunes–domingo."""
    ref = hoy_local or hoy()
    clave = (semana or "").strip().lower()
    if clave == "actual":
        return rango_semana_calendario(ref)
    if clave == "pasada":
        return rango_semana_calendario(ref - timedelta(days=7))
    raise ValueError("La semana indicada no es válida.")


def resolver_periodo(
    *,
    desde_raw: str | None = None,
    hasta_raw: str | None = None,
    dias_raw: str | None = None,
    semana_raw: str | None = None,
    hoy_local: date | None = None,
    dias_por_defecto: int | None = None,
) -> tuple[date, date, int | None, str | None]:
    """Resuelve y valida el período de consulta/exportación acotado a MAX_DIAS_EXPORTACION.

    Retorna ``(desde, hasta, dias_activos, semana_activa)``.
    Si ``dias_por_defecto`` es None y no se pasa ningún filtro temporal, utiliza
    la semana calendario actual (lunes–domingo).
    """
    ref = hoy_local or hoy()
    dias_param = (dias_raw or "").strip()
    semana_param = (semana_raw or "").strip().lower()

    if dias_param not in ("", "7", "30", "90"):
        raise ValueError("Elegí un período de 7, 30 o 90 días.")
    if semana_param not in ("", *SEMANAS_VALIDAS):
        raise ValueError("Elegí una semana válida.")

    desde_param = parsear_fecha_filtro(desde_raw, "desde")
    hasta_param = parsear_fecha_filtro(hasta_raw, "hasta")

    if desde_param or hasta_param:
        desde, hasta = completar_rango(desde_param, hasta_param, ref)
        dias_activos: int | None = None
        semana_activa: str | None = None
    elif semana_param:
        desde, hasta = resolver_semana(semana_param, ref)
        dias_activos = None
        semana_activa = semana_param
    elif dias_param:
        dias_activos = int(dias_param)
        desde = ref - timedelta(days=dias_activos - 1)
        hasta = ref
        semana_activa = None
    elif dias_por_defecto is not None:
        dias_activos = dias_por_defecto
        desde = ref - timedelta(days=dias_por_defecto - 1)
        hasta = ref
        semana_activa = None
    else:
        desde, hasta = resolver_semana("actual", ref)
        dias_activos = None
        semana_activa = "actual"

    if (hasta - desde).days + 1 > MAX_DIAS_EXPORTACION:
        raise ValueError(f"El período puede abarcar hasta {MAX_DIAS_EXPORTACION} días.")

    return desde, hasta, dias_activos, semana_activa


def sanitizar_celda_csv(valor):
    """Neutraliza CSV Formula Injection (CWE-1236) anteponiendo comilla simple."""
    if valor is None:
        return ""
    if isinstance(valor, str):
        if valor and (
            valor[0] in _PREFIJOS_FORMULA
            or valor.lstrip()[:1] in _PREFIJOS_FORMULA
        ):
            return f"'{valor}"
        return valor
    return valor


def _slug_ascii(texto: str, *, maximo: int = 30, defecto: str = "filtro") -> str:
    normalizado = unicodedata.normalize("NFKD", texto or "")
    solo_ascii = "".join(c for c in normalizado if unicodedata.category(c) != "Mn")
    solo_ascii = solo_ascii.encode("ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", solo_ascii).strip("-")
    slug = slug[:maximo].strip("-")
    return slug or defecto


def nombre_archivo_csv(
    tipo: str,
    desde: date,
    hasta: date,
    *,
    categoria: str = "",
    atleta: User | None = None,
) -> str:
    """Genera un nombre de archivo ASCII seguro y determinista (sin path traversal)."""
    if tipo not in TIPOS_EXPORTACION:
        raise ValueError("Tipo de exportación no válido.")
    partes = ["atletismo", tipo]
    if atleta is not None:
        slug_atleta = _slug_ascii(atleta.nombre, maximo=30, defecto="atleta")
        partes.append(f"atleta-{int(atleta.id)}-{slug_atleta}")
    elif categoria == "__sin__":
        partes.append("sin-categoria")
    elif categoria:
        partes.append(_slug_ascii(categoria, maximo=30, defecto="categoria"))
    partes.append(f"{desde.isoformat()}_a_{hasta.isoformat()}")
    return "_".join(partes) + ".csv"


def _partes_rango(
    db: Session,
    desde: date,
    hasta: date,
    atleta_ids: list[int],
) -> list[ParteDiaria]:
    if not atleta_ids:
        return []
    return (
        db.query(ParteDiaria)
        .options(selectinload(ParteDiaria.entrenamiento_principal))
        .filter(
            ParteDiaria.atleta_id.in_(atleta_ids),
            ParteDiaria.fecha >= desde,
            ParteDiaria.fecha <= hasta,
        )
        .order_by(ParteDiaria.fecha.asc(), ParteDiaria.atleta_id.asc())
        .all()
    )


def _asistencias_rango(
    db: Session,
    desde: date,
    hasta: date,
    atleta_ids: list[int],
) -> list[Asistencia]:
    if not atleta_ids:
        return []
    return (
        db.query(Asistencia)
        .filter(
            Asistencia.atleta_id.in_(atleta_ids),
            Asistencia.fecha >= desde,
            Asistencia.fecha <= hasta,
        )
        .order_by(Asistencia.fecha.asc(), Asistencia.atleta_id.asc())
        .all()
    )


def _mclean_totales(parte: ParteDiaria) -> tuple[int | None, float | None]:
    """Calcula suma (5-25) y promedio (1-5) solo para partes versión ``mclean_1_5``."""
    if parte.version_cuestionario != "mclean_1_5":
        return None, None
    valores = [getattr(parte, campo) for campo, _ in seguimiento_diario.INDICADORES_MCLEAN]
    if any(v is None for v in valores):
        return None, None
    suma = sum(valores)
    return suma, round(suma / 5, 1)


def _promedio_mclean_atleta(partes: list[ParteDiaria]) -> float | None:
    totales = []
    for parte in partes:
        suma, _ = _mclean_totales(parte)
        if suma is not None:
            totales.append(suma)
    return round(mean(totales) / 5, 1) if totales else None


def _tipo_entrenamiento_texto(parte: ParteDiaria) -> str:
    if not parte.entreno_hoy:
        return ""
    if parte.tipo_entrenamiento_diario:
        return _TIPOS_ENTRENAMIENTO.get(
            parte.tipo_entrenamiento_diario, parte.tipo_entrenamiento_diario
        )
    if parte.entrenamiento_principal:
        return (
            "Aeróbico"
            if parte.entrenamiento_principal.estructura_tipo == "aerobico"
            else "Velocidad"
        )
    return ""


def _zonas_molestia_texto(parte: ParteDiaria) -> str:
    if not parte.hay_molestia:
        return ""
    zonas = [str(z) for z in (parte.molestia_zona or []) if z]
    if parte.molestia_zona_otra:
        zonas.append(parte.molestia_zona_otra)
    return ", ".join(zonas)


def _serializar_csv(
    encabezados: list[str],
    filas: list[list],
    *,
    delimitador: str = ";",
) -> str:
    if delimitador not in DELIMITADORES_VALIDOS:
        raise ValueError("El delimitador CSV no es válido.")
    buf = io.StringIO()
    buf.write("\ufeff")
    writer = csv.writer(buf, delimiter=delimitador, lineterminator="\r\n")
    writer.writerow(encabezados)
    for fila in filas:
        writer.writerow([sanitizar_celda_csv(v) for v in fila])
    return buf.getvalue()


def _construir_filas_resumen(
    atletas: list[User],
    partes: list[ParteDiaria],
    asistencias: list[Asistencia],
    desde: date,
    hasta: date,
    hoy_local: date,
) -> list[list]:
    por_atleta: dict[int, list[ParteDiaria]] = defaultdict(list)
    for parte in partes:
        por_atleta[parte.atleta_id].append(parte)

    asistencias_por_atleta: dict[int, list[Asistencia]] = defaultdict(list)
    for asist in asistencias:
        asistencias_por_atleta[asist.atleta_id].append(asist)

    hasta_cobertura = min(hasta, hoy_local)
    filas = []
    for atleta in sorted(atletas, key=lambda a: (a.nombre.lower(), a.id)):
        rows = por_atleta.get(atleta.id, [])
        asists = asistencias_por_atleta.get(atleta.id, [])
        cob = seguimiento_diario.cobertura_atleta(
            atleta, [r.fecha for r in rows], desde, hasta_cobertura
        )

        entrenos = [r for r in rows if r.entreno_hoy]
        descansos = len(rows) - len(entrenos)
        prom_mclean = _promedio_mclean_atleta(rows)
        horas_sueno_vals = [float(r.horas_sueno) for r in rows if r.horas_sueno is not None]
        prom_sueno = round(mean(horas_sueno_vals), 1) if horas_sueno_vals else None
        rpes = [r.rpe_diario for r in entrenos if r.rpe_diario is not None]
        prom_rpe = round(mean(rpes), 1) if rpes else None
        cargas = [
            carga_medida(r.entreno_hoy, r.rpe_diario, r.duracion_total_min)
            for r in rows
        ]
        cargas_medidas = [c for c in cargas if c is not None]
        carga_reg = sum(cargas_medidas) if cargas_medidas else None

        molestias = sum(1 for r in rows if r.hay_molestia)
        sintomas = sum(1 for r in rows if r.sintomas_enfermedad)
        presentes = sum(1 for a in asists if a.estado == "presente")
        ausentes = sum(1 for a in asists if a.estado == "ausente")
        justificados = sum(1 for a in asists if a.estado == "justificado")

        prueba_txt = (
            pruebas.nombre(atleta.prueba_principal) if atleta.prueba_principal else ""
        )
        filas.append([
            atleta.id,
            atleta.nombre,
            atleta.categoria or "",
            prueba_txt,
            "Activo" if atleta.is_active else "Baja",
            desde.isoformat(),
            hasta.isoformat(),
            cob["esperados"] if cob["esperados"] is not None else "",
            len(rows),
            cob["porcentaje"] if cob["porcentaje"] is not None else "",
            len(entrenos),
            descansos,
            prom_mclean if prom_mclean is not None else "",
            prom_sueno if prom_sueno is not None else "",
            prom_rpe if prom_rpe is not None else "",
            carga_reg if carga_reg is not None else "",
            molestias,
            sintomas,
            presentes,
            ausentes,
            justificados,
        ])
    return filas


def _construir_filas_diario(
    atletas: list[User],
    partes: list[ParteDiaria],
    asistencias: list[Asistencia],
) -> list[list]:
    atletas_por_id = {a.id: a for a in atletas}
    asistencia_por_clave = {
        (a.atleta_id, a.fecha): a.estado for a in asistencias
    }

    partes_ordenados = sorted(
        (p for p in partes if p.atleta_id in atletas_por_id),
        key=lambda p: (p.fecha, atletas_por_id[p.atleta_id].nombre.lower(), p.atleta_id),
    )

    filas = []
    for r in partes_ordenados:
        atleta = atletas_por_id[r.atleta_id]
        es_mclean = r.version_cuestionario == "mclean_1_5"
        if es_mclean:
            fatiga = r.mclean_fatiga
            sueno = r.mclean_sueno
            dolor_musc = r.mclean_dolor_muscular
            estres = r.mclean_estres
            animo = r.mclean_animo
            mclean_suma, mclean_prom = _mclean_totales(r)
        else:
            fatiga = r.fatiga
            sueno = r.sueno_calidad
            dolor_musc = r.dolor_muscular
            estres = r.estres
            animo = r.animo
            mclean_suma, mclean_prom = None, None

        carga = carga_medida(r.entreno_hoy, r.rpe_diario, r.duracion_total_min)
        asist_raw = asistencia_por_clave.get((r.atleta_id, r.fecha))
        asist_txt = _ESTADOS_ASISTENCIA.get(asist_raw, asist_raw) if asist_raw else ""
        retroactivo = (
            "Sí"
            if (r.enviado is not None and hora_local(r.enviado).date() > r.fecha)
            else "No"
        )

        filas.append([
            r.fecha.isoformat(),
            _DIAS_SEMANA[r.fecha.weekday()],
            atleta.id,
            atleta.nombre,
            atleta.categoria or "",
            r.version_cuestionario,
            fatiga if fatiga is not None else "",
            sueno if sueno is not None else "",
            dolor_musc if dolor_musc is not None else "",
            estres if estres is not None else "",
            animo if animo is not None else "",
            mclean_suma if mclean_suma is not None else "",
            mclean_prom if mclean_prom is not None else "",
            round(float(r.horas_sueno), 1) if r.horas_sueno is not None else "",
            "Sí" if r.entreno_hoy else "No",
            _tipo_entrenamiento_texto(r),
            r.duracion_total_min if r.duracion_total_min is not None else "",
            r.rpe_diario if r.rpe_diario is not None else "",
            carga if carga is not None else "",
            "Sí" if r.hay_molestia else "No",
            _zonas_molestia_texto(r),
            r.molestia_dolor if (r.hay_molestia and r.molestia_dolor is not None) else "",
            r.afecta_entrenamiento if (r.hay_molestia and r.afecta_entrenamiento is not None) else "",
            "Sí" if r.sintomas_enfermedad else "No",
            r.detalle_sintomas if (r.sintomas_enfermedad and r.detalle_sintomas) else "",
            r.comentarios or "",
            asist_txt,
            retroactivo,
        ])
    return filas


def exportar_csv(
    db: Session,
    atletas: list[User],
    desde: date,
    hasta: date,
    *,
    tipo: str = "resumen",
    delimitador: str = ";",
    hoy_local: date | None = None,
) -> str:
    """Genera el CSV UTF-8 con BOM para ``resumen`` o ``diario`` sobre el rango dado."""
    if tipo not in TIPOS_EXPORTACION:
        raise ValueError("Tipo de exportación no válido.")
    if (hasta - desde).days + 1 > MAX_DIAS_EXPORTACION or desde > hasta:
        raise ValueError(f"El período puede abarcar hasta {MAX_DIAS_EXPORTACION} días.")

    ref = hoy_local or hoy()
    atleta_ids = [a.id for a in atletas]
    partes = _partes_rango(db, desde, hasta, atleta_ids)
    asistencias = _asistencias_rango(db, desde, hasta, atleta_ids)

    if tipo == "resumen":
        filas = _construir_filas_resumen(atletas, partes, asistencias, desde, hasta, ref)
        return _serializar_csv(ENCABEZADOS_RESUMEN, filas, delimitador=delimitador)

    filas = _construir_filas_diario(atletas, partes, asistencias)
    return _serializar_csv(ENCABEZADOS_DIARIO, filas, delimitador=delimitador)
