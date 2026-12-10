"""Reglas compartidas para consultas y registro operativo."""
from datetime import date, timedelta

from ..tiempo import ANIO_MINIMO, ANIOS_ADELANTE, hoy

MAX_DIAS_RANGO = 366


def fecha_consulta(valor: str | None, nombre: str, *, anio_minimo: int = 1) -> date | None:
    if valor in (None, ""):
        return None
    if not isinstance(valor, str) or len(valor) != 10:
        raise ValueError(f"La fecha «{nombre}» debe usar AAAA-MM-DD.")
    try:
        fecha = date.fromisoformat(valor)
    except ValueError as exc:
        raise ValueError(f"La fecha «{nombre}» no es válida.") from exc
    if fecha.isoformat() != valor or not anio_minimo <= fecha.year <= hoy().year + ANIOS_ADELANTE:
        raise ValueError(f"La fecha «{nombre}» está fuera del rango permitido.")
    return fecha


def validar_rango(desde: date, hasta: date) -> None:
    if desde > hasta:
        raise ValueError("La fecha inicial no puede ser posterior a la final.")
    if (hasta - desde).days >= MAX_DIAS_RANGO:
        raise ValueError(f"El período puede abarcar hasta {MAX_DIAS_RANGO} días.")


def completar_rango(desde: date | None, hasta: date | None, hoy_local: date) -> tuple[date, date]:
    if desde is None:
        fin = hasta or hoy_local
        desde = date.fromordinal(max(date.min.toordinal(), fin.toordinal() - 29))
    if hasta is None:
        hasta = min(hoy_local, date.fromordinal(min(date.max.toordinal(), desde.toordinal() + MAX_DIAS_RANGO - 1)))
    validar_rango(desde, hasta)
    return desde, hasta


def entero_consulta(valor, nombre, maximo=2_147_483_647):
    if not isinstance(valor, str) or not valor.isascii() or not valor.isdecimal() or len(valor) > 10:
        raise ValueError(f"El parámetro «{nombre}» no es válido.")
    numero = int(valor)
    if not 1 <= numero <= maximo:
        raise ValueError(f"El parámetro «{nombre}» está fuera del rango permitido.")
    return numero


def estado_fecha(atleta, fecha: date, hoy_local: date) -> str:
    if fecha > hoy_local:
        return "futura"
    if atleta.fecha_alta is not None and fecha < atleta.fecha_alta:
        return "pre_alta"
    if not atleta.is_active:
        return "baja"
    return "alta_desconocida" if atleta.fecha_alta is None else "aplicable"
