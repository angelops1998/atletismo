from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import HTTPException, RequestValidationError
from fastapi.staticfiles import StaticFiles
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.datastructures import MutableHeaders
from pathlib import Path
from urllib.parse import quote
import secrets

from .routers import (publico, auth as auth_router, panel, parte, atletas, pagos,
                      asistencia, marcas, estadisticas, cuenta)
from .auth import (NotAuthenticatedException, DebeCambiarPassword,
                   refrescar_token, set_auth_cookie)
from .csrf import set_csrf_cookie, validate_csrf
from .config import get_settings
from .database import engine, verificar_revision_esquema

# El mismo entorno que usan los routers: las páginas de error extienden base.html,
# que necesita los globals de templates_config (static(), csrf_input…).
from .templates_config import templates as _templates

@asynccontextmanager
async def lifespan(_app):
    if engine.dialect.name == "postgresql":
        verificar_revision_esquema(engine)
    yield


app = FastAPI(
    lifespan=lifespan,
    title=f"{get_settings().club_nombre} — Gestión de atletas",
    version="0.1.0",
    # La app se renderiza entera en el servidor: no hay ninguna API que consumir
    # desde afuera, y /docs abierto le publica el mapa completo de rutas a
    # cualquiera que pase por la dirección, sin necesidad de tener cuenta.
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)

# Todo lo que puede cambiar algo tiene que traer el token. No alcanza con mirar
# los POST con cuerpo de formulario: cualquier método que escriba entra acá.
_METODOS_INSEGUROS = {"POST", "PUT", "PATCH", "DELETE"}


class CSRFMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        # Si todavía no hay cookie, generarla ANTES de procesar la request e
        # inyectarla en el header "cookie" del scope: así el token que se firma en
        # los formularios renderizados coincide con la cookie que se le termina
        # mandando al navegador. Sin esto quedaban desincronizados y el primer
        # POST de una sesión nueva fallaba con 403.
        nueva_cookie = None
        if "csrf_token" not in request.cookies:
            nueva_cookie = secrets.token_hex(32)
            headers = MutableHeaders(scope=request.scope)
            existente = headers.get("cookie", "")
            headers["cookie"] = (existente + "; " if existente else "") + f"csrf_token={nueva_cookie}"

        if request.method in _METODOS_INSEGUROS:
            tipo = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            try:
                if tipo not in ("application/x-www-form-urlencoded", "multipart/form-data"):
                    raise HTTPException(status_code=403)
                await request.body()
                async with request.form(max_files=0) as form:
                    tokens = form.getlist("csrf_token")
                    validate_csrf(request, tokens[0] if len(tokens) == 1 else "")
            except HTTPException:
                response = _templates.TemplateResponse(request, "403.html", {}, status_code=403)
                if nueva_cookie is not None:
                    set_csrf_cookie(response, nueva_cookie)
                return response

        response = await call_next(request)
        if nueva_cookie is not None:
            set_csrf_cookie(response, nueva_cookie)
        return response


app.add_middleware(CSRFMiddleware)

# Rutas que manejan la cookie de sesión por su cuenta (no hay que pisarles nada)
_SESION_EXENTA = {"/auth/login", "/auth/logout"}


class SesionDeslizanteMiddleware(BaseHTTPMiddleware):
    """Renueva una sesión validada, conservando una cookie recién emitida."""
    async def dispatch(self, request: Request, call_next):
        response = await call_next(request)
        token = request.cookies.get("access_token")
        emitida = any(cookie.startswith("access_token=") for cookie in response.headers.getlist("set-cookie"))
        if (token and request.url.path not in _SESION_EXENTA and not emitida
                and response.status_code < 400 and getattr(request.state, "sesion_autenticada", False)):
            nuevo = refrescar_token(token)
            if nuevo:
                set_auth_cookie(response, nuevo)
        return response


app.add_middleware(SesionDeslizanteMiddleware)


# Todo lo que la app carga es propio, tipografías incluidas (ver
# static/css/fuentes.css), así que no hay ningún origen externo en la política.
# Los estilos sí necesitan 'unsafe-inline': hay style="…" repartidos por las
# plantillas, y una inyección de estilo no es comparable a una de script (que acá
# queda bloqueada). 'form-action' es la segunda red contra los redirects a otro
# sitio: aunque a alguien se le escape un destino sin validar, el formulario no
# sale de la app.
_CSP = ("default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "font-src 'self'; "
        "img-src 'self' data:; "
        "form-action 'self'; "
        "frame-ancestors 'none'; "
        "base-uri 'none'")

_CABECERAS = {
    "Content-Security-Policy": _CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    # same-origin: los links a WhatsApp y a worldathletics.org salen sin decirle a
    # esos sitios desde qué pantalla del club se los abrió.
    "Referrer-Policy": "same-origin",
}


class CabecerasSeguridadMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request: Request, call_next):
        if len(request.scope.get("query_string", b"")) > 8192:
            response = JSONResponse({"detail": "La consulta supera el tamaño permitido."}, status_code=414)
        else:
            response = await call_next(request)
        if not request.url.path.startswith("/static/"):
            response.headers["Cache-Control"] = "private, no-store"
        for nombre, valor in _CABECERAS.items():
            response.headers.setdefault(nombre, valor)
        return response


app.add_middleware(CabecerasSeguridadMiddleware)


@app.exception_handler(NotAuthenticatedException)
async def no_autenticado(request: Request, exc: NotAuthenticatedException):
    return RedirectResponse(url=f"/auth/login?next={quote(exc.next_url, safe='/')}", status_code=302)


@app.exception_handler(DebeCambiarPassword)
async def debe_cambiar_password(request: Request, exc: DebeCambiarPassword):
    return RedirectResponse(url="/cuenta?cambiar=1", status_code=302)


@app.exception_handler(RequestValidationError)
async def datos_invalidos(_request: Request, _exc: RequestValidationError):
    return JSONResponse({"detail": "Hay campos de la solicitud inválidos."}, status_code=422)


@app.exception_handler(404)
async def no_encontrado(request: Request, exc: HTTPException):
    return _templates.TemplateResponse(request, "404.html", {}, status_code=404)


@app.exception_handler(403)
async def prohibido(request: Request, exc: HTTPException):
    return _templates.TemplateResponse(
        request, "403.html", {"detalle": getattr(exc, "detail", None)}, status_code=403)


@app.exception_handler(Exception)
async def error_interno(request: Request, exc: Exception):
    """Cualquier error no previsto, con la cara de la app.

    Sin esto el atleta que llega a un caso raro ve el "Internal Server Error"
    pelado de uvicorn, que no le dice qué hacer y parece que la app se rompió del
    todo. Starlette vuelve a levantar la excepción después de mandar esta
    respuesta, así que el traceback sigue apareciendo entero en el log del
    servicio: esto cambia lo que ve la persona, no lo que se registra.
    """
    return _templates.TemplateResponse(request, "500.html", {}, status_code=500,
                                       headers={"Cache-Control": "private, no-store"})


# Ruta absoluta: el directorio de trabajo lo fija el proceso que arranca la app
# (gunicorn en Render, uvicorn en run.py) y no tiene por qué ser la raíz del repo.
app.mount("/static", StaticFiles(directory=Path(__file__).resolve().parent / "static"),
          name="static")

app.include_router(publico.router)
app.include_router(auth_router.router)
app.include_router(panel.router)
app.include_router(parte.router)
app.include_router(atletas.router)
app.include_router(pagos.router)
app.include_router(asistencia.router)
app.include_router(marcas.router)
app.include_router(estadisticas.router)
app.include_router(cuenta.router)
