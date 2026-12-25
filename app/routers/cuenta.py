from fastapi import APIRouter, Depends, Request, Form
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from ..templates_config import templates
from ..database import get_db
from ..auth import (get_current_user_libre, hash_password, verify_password,
                    create_access_token, huella_password, password_admite_bcrypt, set_auth_cookie)
from ..services.evolucion_atleta import parte_de_hoy
from ..services.fechas_registro import estado_fecha
from ..tiempo import hoy

router = APIRouter(prefix="/cuenta", tags=["cuenta"])

MINIMO = 8


def _parte_pendiente(db: Session, user, fecha) -> bool:
    """Indica si falta el parte de hoy en la navegación del atleta."""
    return (user.role == "atleta"
            and estado_fecha(user, fecha, fecha) in ("aplicable", "alta_desconocida")
            and parte_de_hoy(db, user.id, fecha=fecha) is None)


@router.get("", response_class=HTMLResponse)
async def cuenta(request: Request, db: Session = Depends(get_db)):
    user = get_current_user_libre(request, db)
    fecha = hoy()
    return templates.TemplateResponse(request, "cuenta.html", {
        "user": user,
        "parte_pendiente": _parte_pendiente(db, user, fecha), "fecha_parte": fecha,
        # Cuando llega redirigido porque todavía tiene la contraseña provisoria,
        # la pantalla se lo explica en vez de mostrarle un formulario suelto.
        "obligatorio": user.debe_cambiar_password,
    })


@router.post("", response_class=HTMLResponse)
async def cambiar_password(
    request: Request,
    actual: str = Form(""),
    nueva: str = Form(""),
    repetir: str = Form(""),
    db: Session = Depends(get_db),
):
    user = get_current_user_libre(request, db)
    fecha = hoy()
    actual = actual.strip()
    nueva = nueva.strip()
    repetir = repetir.strip()
    errores = []

    if not verify_password(actual, user.hashed_password):
        errores.append("La contraseña actual no es correcta.")
    if not password_admite_bcrypt(nueva):
        errores.append("La contraseña nueva es demasiado larga.")
    if len(nueva) < MINIMO:
        errores.append(f"La contraseña nueva tiene que tener al menos {MINIMO} caracteres.")
    if nueva != repetir:
        errores.append("Las dos contraseñas nuevas no coinciden.")
    if nueva and nueva == actual:
        errores.append("La contraseña nueva tiene que ser distinta de la actual.")

    if errores:
        return templates.TemplateResponse(request, "cuenta.html", {
            "user": user, "errores": errores, "obligatorio": user.debe_cambiar_password,
            "parte_pendiente": _parte_pendiente(db, user, fecha), "fecha_parte": fecha,
        }, status_code=422)

    user.hashed_password = hash_password(nueva)
    user.debe_cambiar_password = False
    db.commit()

    # Cambiar la contraseña invalida TODOS los tokens emitidos con la anterior
    # (ver auth.huella_password), incluido el de esta misma pestaña. Se emite uno
    # nuevo acá mismo para que quien acaba de cambiarla siga adentro y solo se
    # caigan las sesiones de los otros aparatos, que es de lo que se trata.
    destino = "/panel" if user.role == "profesor" else "/inicio"
    respuesta = RedirectResponse(url=f"{destino}?password=1", status_code=302)
    set_auth_cookie(respuesta, create_access_token(
        data={"sub": user.username, "pv": huella_password(user.hashed_password)}))
    return respuesta
