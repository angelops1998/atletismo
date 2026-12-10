from fastapi.templating import Jinja2Templates
from markupsafe import Markup
from pathlib import Path
import hmac
import hashlib

from .tiempo import ahora, hora_local, hoy
from .config import get_settings
from .services.parte_diaria import carga_diaria

_RAIZ = Path(__file__).resolve().parent

templates = Jinja2Templates(directory=_RAIZ / "templates")

_STATIC = _RAIZ / "static"

MESES = ["", "enero", "febrero", "marzo", "abril", "mayo", "junio",
         "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def _static(ruta: str) -> str:
    """URL de un estático con la fecha del archivo pegada (/static/css/main.css?v=175…).

    El navegador cachea los estáticos: sin esto, un arreglo de CSS no se ve hasta
    que al usuario se le vence la caché o hace Ctrl+F5, y en el celular eso puede
    tardar días.
    """
    try:
        version = int((_STATIC / ruta).stat().st_mtime)
    except OSError:
        return f"/static/{ruta}"
    return f"/static/{ruta}?v={version}"


def _csrf_input(request) -> Markup:
    cookie_token = request.cookies.get("csrf_token", "")
    firmado = hmac.new(get_settings().secret_key.encode(),
                       cookie_token.encode(), hashlib.sha256).hexdigest()
    return Markup(f'<input type="hidden" name="csrf_token" value="{firmado}">')


def monto_filter(value, con_signo: bool = True, decimales: bool = False) -> str:
    """Formatea un monto: Bs 25.000.

    La implementación está en cobranza.formato_pesos, para que los montos dentro
    de los textos armados en Python (las alertas de deuda) se vean exactamente
    igual que los de las tablas.
    """
    from .services.cobranza import formato_pesos
    return formato_pesos(value, con_signo, decimales)


def fecha_filter(value, con_anio: bool = True) -> str:
    """3 de marzo de 2026. Vacío si no hay fecha."""
    if not value:
        return "—"
    if con_anio:
        return f"{value.day} de {MESES[value.month]} de {value.year}"
    return f"{value.day} de {MESES[value.month]}"


def fecha_corta_filter(value) -> str:
    """03/03/26 — para las tablas, donde el nombre del mes no entra."""
    if not value:
        return "—"
    return f"{value.day:02d}/{value.month:02d}/{value.year % 100:02d}"


def mes_filter(value) -> str:
    """Marzo 2026 — para los períodos de cuota."""
    if not value:
        return "—"
    return f"{MESES[value.month].capitalize()} {value.year}"


def duracion_filter(minutos) -> str:
    """95 -> 1 h 35 min. Las duraciones acumuladas pueden superar la hora y en
    minutos puros se leen peor."""
    try:
        m = int(minutos or 0)
    except (TypeError, ValueError):
        return "—"
    if m < 60:
        return f"{m} min"
    horas, resto = divmod(m, 60)
    return f"{horas} h" if resto == 0 else f"{horas} h {resto} min"


def mmss_filter(segundos) -> str:
    """Segundos almacenados como enteros, presentados de forma uniforme MM:SS."""
    if segundos is None:
        return "—"
    try:
        minutos, resto = divmod(int(segundos), 60)
    except (TypeError, ValueError):
        return "—"
    return f"{minutos:02d}:{resto:02d}"


templates.env.globals["csrf_input"] = _csrf_input
templates.env.globals["static"] = _static
templates.env.globals["now"] = ahora
templates.env.globals["hoy"] = hoy
templates.env.globals["club"] = get_settings()
templates.env.globals["carga_diaria"] = carga_diaria
# El filtro se llama «monto» y no «pesos»: el club cobra en bolivianos, y un
# nombre que dice otra moneda es de las cosas que después nadie se anima a tocar.
templates.env.filters["monto"] = monto_filter
templates.env.filters["fecha"] = fecha_filter
templates.env.filters["fecha_corta"] = fecha_corta_filter
templates.env.filters["hora_local"] = hora_local
templates.env.filters["mes"] = mes_filter
templates.env.filters["duracion"] = duracion_filter
templates.env.filters["mmss"] = mmss_filter
