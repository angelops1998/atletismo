"""Hora local del club: Bolivia (America/La_Paz, UTC-4).

El servidor de producción corre en UTC, así que `date.today()` devuelve el día
equivocado a partir de las 20:00 hora local: un registro tardío caía en el día
siguiente y quedaba fuera de la fecha local correspondiente.
Todo el código que necesite "hoy" o "ahora" tiene que usar `hoy()` y `ahora()`.

Si el club no está en Bolivia, esta constante es lo único que hay que tocar:
la sesión de Postgres se abre con esta misma zona (ver database.py), así que las
columnas timestamptz ya vuelven en hora local sin convertir nada en los templates.
"""
from datetime import datetime, date, timedelta, timezone
from zoneinfo import ZoneInfo

NOMBRE_TZ = "America/La_Paz"
TZ = ZoneInfo(NOMBRE_TZ)


def ahora() -> datetime:
    """Fecha y hora actuales del club, con tzinfo."""
    return datetime.now(TZ)


def hoy() -> date:
    """El día de hoy en el club (no el del servidor)."""
    return ahora().date()


def hora_local(valor: datetime) -> datetime:
    """Convierte a La Paz un timestamp de PostgreSQL o de SQLite (UTC sin zona)."""
    if valor.tzinfo is None:
        valor = valor.replace(tzinfo=timezone.utc)
    return valor.astimezone(TZ)


def lunes_de(dia: date) -> date:
    """El lunes de la semana calendario (lunes a domingo) a la que pertenece `dia`."""
    return dia - timedelta(days=dia.weekday())


def lunes_actual() -> date:
    """El lunes de la semana calendario en curso."""
    return lunes_de(hoy())


# Año más viejo aceptable en una fecha cargada a mano.
ANIO_MINIMO = 1900
# Cuántos años para adelante se admiten: una fecha de alta puede adelantarse unos
# meses, pero no una década.
ANIOS_ADELANTE = 5


def fecha_razonable(d: date | None) -> bool:
    """Si la fecha puede ser un dato real del club.

    Ataja el dedazo antes de que llegue a la base: un "2206" en vez de "2026", o
    un año de tres cifras. Importa sobre todo para `users.cobro_desde`, que es el
    punto de partida del estado de cuenta: puesto en 1900, la deuda se calcula
    recorriendo mil quinientos meses y el atleta aparece debiendo una fortuna que
    nunca se le cobró.
    """
    if d is None:
        return False
    return ANIO_MINIMO <= d.year <= hoy().year + ANIOS_ADELANTE
