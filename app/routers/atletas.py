"""Padrón de atletas: alta, ficha y edición. Todo esto es solo del profesor."""
from datetime import date, timedelta
from decimal import Decimal
import re
import secrets
import unicodedata

from fastapi import APIRouter, Depends, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..templates_config import templates
from ..database import get_db
from ..auth import get_current_profesor, hash_password, password_admite_bcrypt
from ..models.user import User
from ..models.marca import Marca
from ..models.pago import Pago
from ..models.asistencia import Asistencia
from ..services import cobranza, exportacion_semanal, grafico, pruebas, resumen_marcas, seguimiento_diario
from ..services.fechas_registro import completar_rango, entero_consulta, estado_fecha, fecha_consulta
from ..tiempo import ANIO_MINIMO, hoy, fecha_razonable

router = APIRouter(prefix="/atletas", tags=["atletas"])

def _respuesta_provisoria(request, user, atleta: User, password: str, *, motivo: str = "alta"):
    return templates.TemplateResponse(request, "panel/atleta_provisoria.html", {
        "user": user,
        "atleta": atleta,
        "atleta_id": atleta.id,
        "password_nueva": password,
        "motivo": motivo,
    }, headers={"Cache-Control": "private, no-store"})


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

    Los atletas entran a diario desde el celular: un usuario que se pueda dictar
    por teléfono y escribir sin errores baja mucho los logins fallidos. Si ya
    existe, se le agrega un número.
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


def _parsear_fecha_opcional(
    valor: str,
    nombre: str,
    *,
    exigir_razonable: bool = False,
) -> date | None:
    """Fecha opcional del formulario: None si está vacía, error si el formato no es válido.

    Si ``exigir_razonable`` es True, rechaza años fuera de ``fecha_razonable`` en lugar
    de descartarlos silenciosamente a None (evita borrar fechas existentes al editar).
    """
    texto = (valor or "").strip()
    if not texto:
        return None
    try:
        d = date.fromisoformat(texto)
    except ValueError as exc:
        raise ValueError(f"La fecha de {nombre} no es válida (usá formato AAAA-MM-DD).") from exc
    if d.isoformat() != texto:
        raise ValueError(f"La fecha de {nombre} no es válida (usá formato AAAA-MM-DD).")
    if not fecha_razonable(d):
        if exigir_razonable:
            raise ValueError(f"La fecha de {nombre} está fuera de un rango válido.")
        return None
    return d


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
    if len(busqueda) > 150 or len(categoria) > 40:
        raise HTTPException(status_code=422, detail="El filtro supera el tamaño permitido.")
    if estado_parte not in ("", "cargado", "pendiente", "entreno", "descanso", "no_aplica", "alta_desconocida"):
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
        estado_periodo = estado_fecha(a, fecha, hoy_local)
        estado_diario = "cargado" if parte is not None else (
            "pendiente" if estado_periodo == "aplicable" else estado_periodo
        )

        if estado_parte == "cargado" and parte is None:
            continue
        if estado_parte == "pendiente" and estado_diario != "pendiente":
            continue
        if estado_parte == "entreno" and not (parte is not None and parte.entreno_hoy):
            continue
        if estado_parte == "descanso" and not (parte is not None and not parte.entreno_hoy):
            continue
        if estado_parte == "no_aplica" and estado_periodo not in ("baja", "futura", "pre_alta"):
            continue
        if estado_parte == "alta_desconocida" and estado_periodo != "alta_desconocida":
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
            "pre_alta": a.fecha_alta is not None and fecha < a.fecha_alta,
            "alta_desconocida": a.fecha_alta is None,
            "estado_periodo": estado_periodo,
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
    if not password_admite_bcrypt(password):
        errores.append("La contraseña provisoria es demasiado larga.")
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

    alta = hoy()
    try:
        alta = fecha_consulta(fecha_alta.strip(), "alta", anio_minimo=ANIO_MINIMO) or alta
    except ValueError as exc:
        errores.append(str(exc))
    nacimiento = None
    try:
        nacimiento = _parsear_fecha_opcional(fecha_nacimiento, "nacimiento", exigir_razonable=True)
    except ValueError as exc:
        errores.append(str(exc))
    inicio_cobro = None
    try:
        # En el alta se conserva el fallback al mes de alta ante años inverosímiles
        # (ver test_un_cobro_desde_absurdo_no_se_guarda).
        inicio_cobro = _parsear_fecha_opcional(cobro_desde, "inicio de cobro", exigir_razonable=False)
    except ValueError as exc:
        errores.append(str(exc))
    if errores:
        return templates.TemplateResponse(request, "panel/atleta_form.html", {
            "user": user, "atleta": None, "pruebas": pruebas, "hoy": hoy(),
            "errores": errores, "form": await request.form(),
            "password_sugerida": _password_provisoria(),
        }, status_code=422)

    atleta = User(
        username=usuario,
        email=email.strip().lower() or None,
        hashed_password=hash_password(password),
        full_name=_texto(full_name, 150),
        role="atleta",
        debe_cambiar_password=True,
        fecha_nacimiento=nacimiento,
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
        cobro_desde=inicio_cobro or cobranza.primer_dia(alta),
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
            "form": await request.form(), "password_sugerida": _password_provisoria(),
        }, status_code=422)

    return _respuesta_provisoria(request, user, atleta, password, motivo="alta")


@router.get("/{atleta_id}", response_class=HTMLResponse)
async def ficha(atleta_id: int, request: Request, db: Session = Depends(get_db)):
    user = get_current_profesor(request, db)
    atleta = _obtener(db, atleta_id)

    hoy_local = hoy()
    dias_preset = request.query_params.get("dias")
    try:
        desde = seguimiento_diario.parsear_fecha_filtro(
            request.query_params.get("desde"), "desde")
        hasta = seguimiento_diario.parsear_fecha_filtro(
            request.query_params.get("hasta"), "hasta")
        fecha_consulta_ctx = seguimiento_diario.parsear_fecha_filtro(
            request.query_params.get("fecha"), "fecha")
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    try:
        if dias_preset not in (None, "", "7", "30", "90"):
            raise ValueError("Elegí un período válido.")
        if desde or hasta:
            desde, hasta = completar_rango(desde, hasta, hoy_local)
            dias_preset = ""
        elif dias_preset:
            desde = hoy_local - timedelta(days=int(dias_preset) - 1)
            hasta = hoy_local
        pagina = entero_consulta(request.query_params.get("pagina", "1"), "página", maximo=100_000)
        detalle_param = request.query_params.get("detalle")
        detalle_id = entero_consulta(detalle_param, "detalle") if detalle_param else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    por_pagina = 20
    reportes_diarios, total_reportes_diarios, pagina, paginas_diarias = seguimiento_diario.historial_atleta(
        db, atleta.id, desde=desde, hasta=hasta, pagina=pagina, por_pagina=por_pagina)
    if detalle_id is None and desde and hasta and desde == hasta and len(reportes_diarios) == 1:
        detalle_id = reportes_diarios[0].id
    parte_fecha_ctx = None
    estado_fecha_ctx = None
    if fecha_consulta_ctx is not None:
        estado_fecha_ctx = estado_fecha(atleta, fecha_consulta_ctx, hoy_local)
        partes_ctx = seguimiento_diario.reportes_de_fecha(db, fecha_consulta_ctx, [atleta.id])
        parte_fecha_ctx = partes_ctx[0] if partes_ctx else None
        if detalle_id is None and parte_fecha_ctx is not None:
            if any(r.id == parte_fecha_ctx.id for r in reportes_diarios):
                detalle_id = parte_fecha_ctx.id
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
        "fecha_consulta": fecha_consulta_ctx,
        "parte_fecha_consulta": parte_fecha_ctx,
        "estado_fecha_consulta": estado_fecha_ctx,
        "resumen_diario": resumen_diario,
        "campos_graficos_diarios": campos_graficos_diarios,
        "graficos_diarios": graficos_diarios,
        "resumen_pruebas": resumen_pruebas,
        "pruebas": pruebas,
        "asistencias": asistencias,
        "presentes": presentes,
        "cuenta": cobranza.estado_cuenta(db, atleta),
        "pagos": pagos,
        "telefono_whatsapp": re.sub(r"\D", "", atleta.telefono or ""),
        "pago_ok": request.query_params.get("ok") == "1",
        "pago_error": request.query_params.get("error"),
    })
    return respuesta


@router.get("/{atleta_id}/exportar")
async def exportar_atleta(
    atleta_id: int,
    request: Request,
    db: Session = Depends(get_db),
    _user=Depends(get_current_profesor),
):
    """Exporta en CSV (UTF-8 con BOM) el seguimiento diario o resumen de un atleta."""
    atleta = _obtener(db, atleta_id)
    hoy_local = hoy()
    params = request.query_params
    tipo = (params.get("tipo") or "diario").strip().lower()
    delimitador = (params.get("delimitador") or ";").strip() or ";"

    try:
        if tipo not in exportacion_semanal.TIPOS_EXPORTACION:
            raise ValueError("El tipo de exportación debe ser «diario» o «resumen».")
        if delimitador not in exportacion_semanal.DELIMITADORES_VALIDOS:
            raise ValueError("El delimitador CSV no es válido.")
        desde, hasta, _, _ = exportacion_semanal.resolver_periodo(
            desde_raw=params.get("desde"),
            hasta_raw=params.get("hasta"),
            dias_raw=params.get("dias"),
            semana_raw=params.get("semana"),
            hoy_local=hoy_local,
            dias_por_defecto=None,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    contenido = exportacion_semanal.exportar_csv(
        db,
        [atleta],
        desde,
        hasta,
        tipo=tipo,
        delimitador=delimitador,
        hoy_local=hoy_local,
    )
    nombre_archivo = exportacion_semanal.nombre_archivo_csv(
        tipo,
        desde,
        hasta,
        atleta=atleta,
    )
    return Response(
        content=contenido.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="{nombre_archivo}"',
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )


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
    alta = atleta.fecha_alta
    try:
        alta = fecha_consulta(fecha_alta.strip(), "alta", anio_minimo=ANIO_MINIMO) or alta
    except ValueError as exc:
        errores.append(str(exc))
    nacimiento = None
    try:
        nacimiento = _parsear_fecha_opcional(fecha_nacimiento, "nacimiento", exigir_razonable=True)
    except ValueError as exc:
        errores.append(str(exc))
    inicio_cobro = None
    try:
        inicio_cobro = _parsear_fecha_opcional(cobro_desde, "inicio de cobro", exigir_razonable=True)
    except ValueError as exc:
        errores.append(str(exc))
    if errores:
        return templates.TemplateResponse(request, "panel/atleta_form.html", {
            "user": user, "atleta": atleta, "pruebas": pruebas, "hoy": hoy(),
            "errores": errores, "form": await request.form(),
        }, status_code=422)

    atleta.full_name = _texto(full_name, 150)
    atleta.email = email.strip().lower() or None
    atleta.fecha_nacimiento = nacimiento
    atleta.documento = _texto(documento, 20)
    atleta.telefono = _texto(telefono, 30)
    atleta.categoria = _texto(categoria, 40)
    atleta.prueba_principal = _texto(prueba_principal, 40)
    atleta.fecha_alta = alta
    atleta.contacto_emergencia = _texto(contacto_emergencia, 150)
    atleta.observaciones_medicas = observaciones_medicas.strip() or None
    atleta.cuota_mensual = _monto(cuota_mensual)
    atleta.cobro_desde = inicio_cobro or atleta.cobro_desde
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
            "form": await request.form(),
        }, status_code=422)
    return RedirectResponse(url=f"/atletas/{atleta.id}", status_code=302)


@router.post("/{atleta_id}/password", response_class=HTMLResponse)
async def resetear_password(atleta_id: int, request: Request,
                            db: Session = Depends(get_db)):
    """Genera una contraseña provisoria nueva para el atleta que se la olvidó.

    Es la operación más frecuente de soporte del club, y no hay mail configurado:
    el profesor la genera acá y se la dice. Queda obligado a cambiarla al entrar.
    """
    user = get_current_profesor(request, db)
    atleta = _obtener(db, atleta_id)
    nueva = _password_provisoria()
    atleta.hashed_password = hash_password(nueva)
    atleta.debe_cambiar_password = True
    db.commit()
    return _respuesta_provisoria(request, user, atleta, nueva, motivo="reseteo")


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
