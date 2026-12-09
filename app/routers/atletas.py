"""Padrón de atletas: alta, ficha y edición. Todo esto es solo del profesor."""
from datetime import date, timedelta
from decimal import Decimal
import secrets
import unicodedata

from fastapi import APIRouter, Depends, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..templates_config import templates
from ..database import get_db
from ..auth import get_current_profesor, hash_password
from ..config import get_settings
from ..models.user import User
from ..models.marca import Marca
from ..models.pago import Pago
from ..models.asistencia import Asistencia
from ..services import cobranza, grafico, pruebas, resumen_marcas, seguimiento_diario
from ..tiempo import hoy, lunes_actual, fecha_razonable

router = APIRouter(prefix="/atletas", tags=["atletas"])

# La contraseña provisoria se le muestra al profesor una sola vez, en la ficha,
# para que se la dicte. Viaja en una cookie de vida corta y NO en la URL: el query
# string queda escrito en el log de acceso de gunicorn y del proxy y en el historial
# del navegador, y ahí una contraseña en claro no vence nunca. La cookie va acotada
# a la ficha de ese atleta y se borra apenas se muestra.
_COOKIE_PASSWORD = "password_provisoria"
_VIDA_PASSWORD = 120          # segundos: lo que tarda en leerla en voz alta


def _ruta_ficha(atleta_id: int) -> str:
    return f"/atletas/{atleta_id}"


def _ficha_con_password(atleta_id: int, password: str) -> RedirectResponse:
    respuesta = RedirectResponse(url=_ruta_ficha(atleta_id), status_code=302)
    respuesta.set_cookie(
        _COOKIE_PASSWORD, password,
        max_age=_VIDA_PASSWORD,
        httponly=True,
        samesite="strict",
        secure=get_settings().https_only,
        path=_ruta_ficha(atleta_id),
    )
    return respuesta


def _escapar_like(texto: str) -> str:
    """Deja el texto listo para ir dentro de un LIKE como literal."""
    for c in ("\\", "%", "_"):
        texto = texto.replace(c, "\\" + c)
    return texto


def _sin_acentos(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto)
                   if unicodedata.category(c) != "Mn")


def _usuario_sugerido(db: Session, nombre: str) -> str:
    """Un usuario corto a partir del nombre: 'Juan Pérez' -> 'jperez'.

    Los atletas entran una vez por semana desde el celular: un usuario que se
    pueda dictar por teléfono y escribir sin errores baja mucho los logins
    fallidos. Si ya existe, se le agrega un número.
    """
    partes = [p for p in _sin_acentos(nombre.lower()).split() if p.isalpha()]
    if not partes:
        base = "atleta"
    elif len(partes) == 1:
        base = partes[0]
    else:
        base = partes[0][0] + partes[-1]
    base = base[:20] or "atleta"
    candidato, n = base, 1
    while db.query(User).filter(User.username == candidato).first():
        n += 1
        candidato = f"{base}{n}"
    return candidato


def _password_provisoria() -> str:
    """Una contraseña que se pueda dictar: sin caracteres que se confundan.

    El profesor se la pasa en mano al atleta y la app lo obliga a cambiarla al
    entrar (users.debe_cambiar_password), así que solo tiene que sobrevivir un
    viaje en papel, no ser eterna.
    """
    alfabeto = "abcdefghjkmnpqrstuvwxyz23456789"
    return "".join(secrets.choice(alfabeto) for _ in range(10))


def _fecha(valor: str) -> date | None:
    """La fecha del formulario, o None si está vacía o no es creíble.

    Descartar la fecha absurda en vez de guardarla es lo que corresponde acá: los
    tres campos que la usan son opcionales, y el resto de la ficha se guarda igual.
    """
    try:
        d = date.fromisoformat(valor.strip()) if valor and valor.strip() else None
    except ValueError:
        return None
    return d if fecha_razonable(d) else None


def _texto(valor: str, largo: int) -> str | None:
    """Recorta el texto a lo que entra en la columna.

    Postgres no recorta: corta con error, y un teléfono pegado con saltos de línea
    tumbaba el alta entera con un 500 en vez de guardar la ficha.
    """
    return (valor or "").strip()[:largo] or None


# Tope de la columna cuota_mensual (Numeric(10,2)).
CUOTA_MAXIMA = Decimal("99999999.99")


def _monto(valor: str) -> Decimal:
    """La cuota del atleta. Nunca None, ni negativa, ni más grande que la columna:
    es NOT NULL, una cuota en negativo daría deuda negativa en todo el estado de
    cuenta, y pasarse del tope hace que Postgres corte con error."""
    monto = cobranza.parsear_monto(valor)
    if monto is None or monto <= 0:
        return Decimal(0)
    return min(monto, CUOTA_MAXIMA)


def _obtener(db: Session, atleta_id: int) -> User:
    atleta = db.query(User).filter(User.id == atleta_id, User.role == "atleta").first()
    if not atleta:
        raise HTTPException(status_code=404, detail="No existe ese atleta.")
    return atleta


@router.get("", response_class=HTMLResponse)
async def lista(request: Request, db: Session = Depends(get_db)):
    """Padrón compacto con filtros combinables de padrón, fecha diaria y cuota."""
    user = get_current_profesor(request, db)
    params = request.query_params
    ver_bajas_legacy = params.get("bajas") == "1"
    estado = (params.get("estado") or ("bajas" if ver_bajas_legacy else "activos")).strip()
    if estado not in ("activos", "bajas", "todos"):
        estado = "activos"
    ver_bajas = estado == "bajas"

    busqueda = (params.get("q") or "").strip()
    categoria = (params.get("categoria") or "").strip()
    estado_parte = (params.get("estado_parte") or "").strip()
    if estado_parte not in ("", "cargado", "pendiente", "entreno", "descanso", "no_aplica"):
        estado_parte = ""
    molestia = (params.get("molestia") or "").strip()
    if molestia not in ("", "si", "no"):
        molestia = ""
    sintomas = (params.get("sintomas") or "").strip()
    if sintomas not in ("", "si", "no"):
        sintomas = ""
    cuota = (params.get("cuota") or "").strip()
    if cuota not in ("", "debe", "al_dia", "sin_cuota"):
        cuota = ""

    hoy_local = hoy()
    try:
        fecha = seguimiento_diario.parsear_fecha_filtro(params.get("fecha"), "fecha") or hoy_local
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    es_fecha_futura = fecha > hoy_local

    consulta = db.query(User).filter(User.role == "atleta")
    if estado == "activos":
        consulta = consulta.filter(User.is_active.is_(True))
    elif estado == "bajas":
        consulta = consulta.filter(User.is_active.is_(False))

    total_universo = consulta.count()

    if busqueda:
        patron = "%" + _escapar_like(busqueda.lower()) + "%"
        consulta = consulta.filter(
            or_(
                func.lower(func.coalesce(User.full_name, "")).like(patron, escape="\\"),
                func.lower(User.username).like(patron, escape="\\"),
            )
        )
    if categoria == "__sin__":
        consulta = consulta.filter(or_(User.categoria.is_(None), User.categoria == ""))
    elif categoria:
        consulta = consulta.filter(User.categoria == categoria)

    atletas = consulta.order_by(User.full_name, User.username, User.id).all()

    atleta_ids = [a.id for a in atletas]
    reportes = seguimiento_diario.reportes_de_fecha(db, fecha, atleta_ids)
    por_atleta = {r.atleta_id: r for r in reportes}
    ultimas = seguimiento_diario.ultimas_fechas(db, atleta_ids)
    cuentas = cobranza.estados_de(db, atletas)

    filas = []
    for a in atletas:
        parte = por_atleta.get(a.id)
        cuenta = cuentas[a.id]
        pre_alta = a.fecha_alta is not None and fecha < a.fecha_alta
        alta_desconocida = a.fecha_alta is None

        if parte is not None:
            estado_diario = "cargado"
        elif not a.is_active:
            estado_diario = "baja"
        elif es_fecha_futura:
            estado_diario = "futura"
        elif pre_alta:
            estado_diario = "pre_alta"
        else:
            estado_diario = "pendiente"

        if estado_parte == "cargado" and parte is None:
            continue
        if estado_parte == "pendiente" and estado_diario != "pendiente":
            continue
        if estado_parte == "entreno" and not (parte is not None and parte.entreno_hoy):
            continue
        if estado_parte == "descanso" and not (parte is not None and not parte.entreno_hoy):
            continue
        if estado_parte == "no_aplica" and estado_diario not in ("baja", "futura", "pre_alta"):
            continue
        if molestia == "si" and not (parte is not None and parte.hay_molestia):
            continue
        if molestia == "no" and not (parte is not None and not parte.hay_molestia):
            continue
        if sintomas == "si" and not (parte is not None and parte.sintomas_enfermedad):
            continue
        if sintomas == "no" and not (parte is not None and not parte.sintomas_enfermedad):
            continue
        if cuota and cuenta["estado"] != cuota:
            continue

        filas.append({
            "atleta": a,
            "parte": parte,
            "ultima_fecha": ultimas.get(a.id),
            "cuenta": cuenta,
            "estado_diario": estado_diario,
            "pre_alta": pre_alta,
            "alta_desconocida": alta_desconocida,
        })

    filtros_activos = any((
        busqueda, categoria, estado_parte, molestia, sintomas, cuota,
        estado != "activos", fecha != hoy_local,
    ))

    return templates.TemplateResponse(request, "panel/atletas.html", {
        "user": user,
        "filas": filas,
        "total_universo": total_universo,
        "fecha": fecha,
        "hoy_local": hoy_local,
        "es_fecha_futura": es_fecha_futura,
        "ver_bajas": ver_bajas,
        "estado": estado,
        "busqueda": busqueda,
        "categoria": categoria,
        "categorias": seguimiento_diario.categorias_club(db),
        "estado_parte": estado_parte,
        "molestia": molestia,
        "sintomas": sintomas,
        "cuota": cuota,
        "filtros_activos": filtros_activos,
    })


@router.get("/nuevo", response_class=HTMLResponse)
async def nuevo(request: Request, db: Session = Depends(get_db)):
    user = get_current_profesor(request, db)
    return templates.TemplateResponse(request, "panel/atleta_form.html", {
        "user": user, "atleta": None, "pruebas": pruebas,
        "hoy": hoy(), "password_sugerida": _password_provisoria(),
    })


@router.post("/nuevo", response_class=HTMLResponse)
async def crear(
    request: Request,
    full_name: str = Form(""),
    username: str = Form(""),
    email: str = Form(""),
    password: str = Form(""),
    fecha_nacimiento: str = Form(""),
    documento: str = Form(""),
    telefono: str = Form(""),
    categoria: str = Form(""),
    prueba_principal: str = Form(""),
    fecha_alta: str = Form(""),
    contacto_emergencia: str = Form(""),
    observaciones_medicas: str = Form(""),
    cuota_mensual: str = Form(""),
    cobro_desde: str = Form(""),
    db: Session = Depends(get_db),
):
    user = get_current_profesor(request, db)
    errores = []

    if not full_name.strip():
        errores.append("El nombre y apellido son obligatorios.")
    password = password.strip()
    if len(password) < 6:
        errores.append("La contraseña provisoria tiene que tener al menos 6 caracteres.")

    usuario = (username.strip().lower() or
               (_usuario_sugerido(db, full_name) if full_name.strip() else ""))
    # El usuario y el email no se recortan como el resto del texto: son con lo que
    # la persona entra, y guardar a medias un dato de identidad es peor que
    # rechazarlo. Los topes son los de las columnas.
    if len(usuario) > 50:
        errores.append("El usuario no puede tener más de 50 caracteres.")
    if len(email.strip()) > 255:
        errores.append("El correo es demasiado largo.")
    if usuario and db.query(User).filter(User.username == usuario).first():
        errores.append(f"El usuario «{usuario}» ya está en uso.")

    alta = _fecha(fecha_alta) or hoy()
    if errores:
        return templates.TemplateResponse(request, "panel/atleta_form.html", {
            "user": user, "atleta": None, "pruebas": pruebas, "hoy": hoy(),
            "errores": errores, "form": await request.form(),
            "password_sugerida": password or _password_provisoria(),
        }, status_code=422)

    atleta = User(
        username=usuario,
        email=email.strip().lower() or None,
        hashed_password=hash_password(password),
        full_name=_texto(full_name, 150),
        role="atleta",
        debe_cambiar_password=True,
        fecha_nacimiento=_fecha(fecha_nacimiento),
        documento=_texto(documento, 20),
        telefono=_texto(telefono, 30),
        categoria=_texto(categoria, 40),
        prueba_principal=_texto(prueba_principal, 40),
        fecha_alta=alta,
        contacto_emergencia=_texto(contacto_emergencia, 150),
        observaciones_medicas=observaciones_medicas.strip() or None,
        cuota_mensual=_monto(cuota_mensual),
        # Por defecto se le empieza a cobrar el mes en que se dio de alta: si no,
        # aparecería debiendo meses en los que todavía no era del club.
        cobro_desde=_fecha(cobro_desde) or cobranza.primer_dia(alta),
    )
    try:
        db.add(atleta)
        db.commit()
        db.refresh(atleta)
    except IntegrityError:
        db.rollback()
        return templates.TemplateResponse(request, "panel/atleta_form.html", {
            "user": user, "atleta": None, "pruebas": pruebas, "hoy": hoy(),
            "errores": ["Ese usuario o ese email ya están en uso."],
            "form": await request.form(), "password_sugerida": password,
        }, status_code=422)

    # La contraseña se muestra una sola vez, en la ficha: después queda hasheada
    # y ni el profesor ni nadie puede volver a verla.
    return _ficha_con_password(atleta.id, password)


@router.get("/{atleta_id}", response_class=HTMLResponse)
async def ficha(atleta_id: int, request: Request, db: Session = Depends(get_db)):
    user = get_current_profesor(request, db)
    atleta = _obtener(db, atleta_id)
    # Se lee y se borra en el mismo request: la cookie existe solo para cruzar el
    # redirect del alta o del reseteo sin pasar por la URL.
    password_nueva = request.cookies.get(_COOKIE_PASSWORD)

    hoy_local = hoy()
    dias_preset = request.query_params.get("dias")
    try:
        desde = seguimiento_diario.parsear_fecha_filtro(
            request.query_params.get("desde"), "desde")
        hasta = seguimiento_diario.parsear_fecha_filtro(
            request.query_params.get("hasta"), "hasta")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not desde and not hasta and dias_preset in ("7", "30", "90"):
        desde = hoy_local - timedelta(days=int(dias_preset) - 1)
        hasta = hoy_local
    else:
        dias_preset = ""
    if desde and hasta and desde > hasta:
        raise HTTPException(status_code=422, detail="La fecha inicial no puede ser posterior a la final.")
    try:
        pagina = int(request.query_params.get("pagina", "1"))
    except ValueError:
        raise HTTPException(status_code=422, detail="El número de página no es válido.")
    if pagina < 1 or pagina > 100_000:
        raise HTTPException(status_code=422, detail="El número de página está fuera del rango permitido.")
    detalle_param = request.query_params.get("detalle")
    detalle_id = int(detalle_param) if detalle_param and detalle_param.isdigit() else None
    por_pagina = 20
    reportes_diarios, total_reportes_diarios, pagina, paginas_diarias = seguimiento_diario.historial_atleta(
        db, atleta.id, desde=desde, hasta=hasta, pagina=pagina, por_pagina=por_pagina)
    if detalle_id is None and desde and hasta and desde == hasta and len(reportes_diarios) == 1:
        detalle_id = reportes_diarios[0].id
    reporte_detalle = next((r for r in reportes_diarios if r.id == detalle_id), None)

    resumen_diario = seguimiento_diario.resumen_diario_atleta(
        db, atleta.id, atleta=atleta, desde=desde, hasta=hasta)
    campos_graficos_diarios = {
        "sueno_calidad": ("Calidad del sueño", 1, 10, "escala 1–10"),
        "fatiga": ("Fatiga", 1, 10, "escala 1–10"),
        "dolor_muscular": ("Dolor muscular", 1, 10, "escala 1–10"),
        "estres": ("Estrés", 1, 10, "escala 1–10"),
        "animo": ("Ánimo", 1, 10, "escala 1–10"),
        "horas_sueno": ("Horas de sueño", 0, 24, "horas"),
        **{campo: (etiqueta + " · McLean", 1, 5, "escala 1–5")
           for campo, etiqueta in seguimiento_diario.INDICADORES_MCLEAN},
        "mclean_suma": ("Suma · McLean", 5, 25, "escala 5–25"),
        "mclean_promedio": ("Promedio · McLean", 1, 5, "escala 1–5"),
    }
    graficos_diarios = {
        campo: grafico.linea(resumen_diario["series"][campo], minimo=minimo,
                             maximo=maximo, alto=125, fechas=resumen_diario["fechas_serie"])
        for campo, (_, minimo, maximo, _) in campos_graficos_diarios.items()
    }
    marcas = (db.query(Marca).filter(Marca.atleta_id == atleta.id)
              .order_by(Marca.fecha.desc(), Marca.id.desc()).all())

    resumen_pruebas = resumen_marcas.por_prueba(marcas)

    asistencias = (db.query(Asistencia).filter(Asistencia.atleta_id == atleta.id)
                   .order_by(Asistencia.fecha.desc()).limit(30).all())
    presentes = sum(1 for a in asistencias if a.estado == "presente")

    pagos = (db.query(Pago).filter(Pago.atleta_id == atleta.id)
             .order_by(Pago.periodo.desc()).all())

    respuesta = templates.TemplateResponse(request, "panel/atleta_ficha.html", {
        "user": user, "atleta": atleta,
        "reportes_diarios": reportes_diarios,
        "total_reportes_diarios": total_reportes_diarios,
        "pagina_diaria": pagina, "paginas_diarias": paginas_diarias,
        "por_pagina_diaria": por_pagina, "desde_diario": desde, "hasta_diario": hasta,
        "dias_preset": dias_preset,
        "detalle_id": detalle_id, "reporte_detalle": reporte_detalle,
        "resumen_diario": resumen_diario,
        "campos_graficos_diarios": campos_graficos_diarios,
        "graficos_diarios": graficos_diarios,
        "resumen_pruebas": resumen_pruebas,
        "pruebas": pruebas,
        "asistencias": asistencias,
        "presentes": presentes,
        "cuenta": cobranza.estado_cuenta(db, atleta),
        "pagos": pagos,
        # Solo viene con valor justo después del alta o de un reseteo.
        "password_nueva": password_nueva,
    })
    if password_nueva:
        respuesta.delete_cookie(_COOKIE_PASSWORD, path=_ruta_ficha(atleta_id))
    return respuesta


@router.get("/{atleta_id}/editar", response_class=HTMLResponse)
async def editar(atleta_id: int, request: Request, db: Session = Depends(get_db)):
    user = get_current_profesor(request, db)
    atleta = _obtener(db, atleta_id)
    return templates.TemplateResponse(request, "panel/atleta_form.html", {
        "user": user, "atleta": atleta, "pruebas": pruebas, "hoy": hoy(),
    })


@router.post("/{atleta_id}/editar", response_class=HTMLResponse)
async def guardar_edicion(
    atleta_id: int,
    request: Request,
    full_name: str = Form(""),
    email: str = Form(""),
    fecha_nacimiento: str = Form(""),
    documento: str = Form(""),
    telefono: str = Form(""),
    categoria: str = Form(""),
    prueba_principal: str = Form(""),
    fecha_alta: str = Form(""),
    contacto_emergencia: str = Form(""),
    observaciones_medicas: str = Form(""),
    cuota_mensual: str = Form(""),
    cobro_desde: str = Form(""),
    db: Session = Depends(get_db),
):
    user = get_current_profesor(request, db)
    atleta = _obtener(db, atleta_id)

    errores = []
    if not full_name.strip():
        errores.append("El nombre y apellido son obligatorios.")
    if len(email.strip()) > 255:
        errores.append("El correo es demasiado largo.")
    if errores:
        return templates.TemplateResponse(request, "panel/atleta_form.html", {
            "user": user, "atleta": atleta, "pruebas": pruebas, "hoy": hoy(),
            "errores": errores,
        }, status_code=422)

    atleta.full_name = _texto(full_name, 150)
    atleta.email = email.strip().lower() or None
    atleta.fecha_nacimiento = _fecha(fecha_nacimiento)
    atleta.documento = _texto(documento, 20)
    atleta.telefono = _texto(telefono, 30)
    atleta.categoria = _texto(categoria, 40)
    atleta.prueba_principal = _texto(prueba_principal, 40)
    atleta.fecha_alta = _fecha(fecha_alta) or atleta.fecha_alta
    atleta.contacto_emergencia = _texto(contacto_emergencia, 150)
    atleta.observaciones_medicas = observaciones_medicas.strip() or None
    atleta.cuota_mensual = _monto(cuota_mensual)
    atleta.cobro_desde = _fecha(cobro_desde) or atleta.cobro_desde
    # El email repetido lo frena el índice único, no el chequeo de arriba: entre
    # que se consulta y que se graba puede entrar otro. El alta ya lo contemplaba;
    # la edición se caía con un 500.
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return templates.TemplateResponse(request, "panel/atleta_form.html", {
            "user": user, "atleta": atleta, "pruebas": pruebas, "hoy": hoy(),
            "errores": ["Ese correo ya está en uso por otro atleta."],
        }, status_code=422)
    return RedirectResponse(url=f"/atletas/{atleta.id}", status_code=302)


@router.post("/{atleta_id}/password", response_class=HTMLResponse)
async def resetear_password(atleta_id: int, request: Request,
                            db: Session = Depends(get_db)):
    """Genera una contraseña provisoria nueva para el atleta que se la olvidó.

    Es la operación más frecuente de soporte del club, y no hay mail configurado:
    el profesor la genera acá y se la dice. Queda obligado a cambiarla al entrar.
    """
    get_current_profesor(request, db)
    atleta = _obtener(db, atleta_id)
    nueva = _password_provisoria()
    atleta.hashed_password = hash_password(nueva)
    atleta.debe_cambiar_password = True
    db.commit()
    return _ficha_con_password(atleta.id, nueva)


@router.post("/{atleta_id}/estado", response_class=HTMLResponse)
async def cambiar_estado(atleta_id: int, request: Request,
                         db: Session = Depends(get_db)):
    """Da de baja o reactiva a un atleta.

    Nunca se borra: sus partes, marcas y pagos son el historial del club, y
    borrar a alguien que vuelve el año siguiente es perder todo su seguimiento.
    Un atleta inactivo no cuenta para las estadísticas ni para la cobranza.
    """
    get_current_profesor(request, db)
    atleta = _obtener(db, atleta_id)
    atleta.is_active = not atleta.is_active
    db.commit()
    return RedirectResponse(url=f"/atletas/{atleta.id}", status_code=302)
