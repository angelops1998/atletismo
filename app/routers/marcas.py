"""Marcas: los resultados de cada atleta en cada prueba."""
from datetime import date
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode, urlsplit
from fastapi import APIRouter, Depends, Request, Form, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from sqlalchemy.orm import Session

from ..templates_config import templates
from ..database import get_db
from ..auth import get_current_profesor
from ..models.user import User
from ..models.marca import Marca
from ..services import pruebas, resumen_marcas
from ..services.fechas_registro import entero_consulta
from ..tiempo import fecha_razonable, hoy
from ..urls import con_parametro, ruta_interna

router = APIRouter(prefix="/marcas", tags=["marcas"])

# Topes de lo que se puede cargar. El de la marca es el de la columna
# (Numeric(8,3)): pasarse hace que Postgres corte con "numeric field overflow" y,
# sin nadie que lo atrape, eso termina en un 500 pelado en la cara del profesor.
# El del viento es físico y bastante más chico que la columna: arriba de 20 m/s no
# se corre, así que un 150 no es un dato, es un dedazo, y guardarlo callado
# arruina la lectura de la marca (una con más de +2.0 no es homologable).
VALOR_MAXIMO = Decimal("99999.999")
VIENTO_MAXIMO = Decimal("20")


def _valor(texto: str, clave: str) -> Decimal | None:
    """Acepta '12.34', '12,34', '4:32.10' para las pruebas largas y '1:45:30'
    para la marcha de 21 km.

    Nadie anota un 1500 en segundos: el profesor lo escribe en minutos como lo
    ve en el cronómetro, y se guarda en segundos porque es lo único que se puede
    promediar y graficar. Los puntos de las combinadas se aceptan con o sin el
    punto de miles ("6.850" y "6850" son lo mismo).
    """
    texto = (texto or "").strip().replace(",", ".")
    if not texto:
        return None
    try:
        if ":" in texto:
            partes = texto.split(":")
            if len(partes) > 3:
                return None
            total = Decimal(0)
            for parte in partes:
                total = total * 60 + Decimal(parte)
            return total
        if pruebas.unidad(clave) == "pts":
            return Decimal(texto.replace(".", ""))
        return Decimal(texto)
    except (InvalidOperation, ValueError):
        return None


def _record_guardado(db: Session, valor):
    if not valor:
        return False
    try:
        marca_id = entero_consulta(valor, "marca")
    except ValueError:
        return False
    marca = db.get(Marca, marca_id)
    if marca is None:
        return False
    intentos = (db.query(Marca).filter(Marca.atleta_id == marca.atleta_id, Marca.prueba == marca.prueba)
                .order_by(Marca.fecha, Marca.id))
    return marca.id in resumen_marcas.records_personales(intentos)


@router.get("", response_class=HTMLResponse)
async def lista(request: Request, db: Session = Depends(get_db)):
    user = get_current_profesor(request, db)
    prueba = (request.query_params.get("prueba") or "").strip()
    atleta_raw = request.query_params.get("atleta_id")
    contexto = (request.query_params.get("contexto") or "").strip()
    if contexto not in ("", "competencia", "entrenamiento"):
        contexto = ""
    try:
        atleta_id = entero_consulta(atleta_raw, "atleta") if atleta_raw not in (None, "") else None
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    consulta = (db.query(Marca, User).join(User, User.id == Marca.atleta_id))
    if pruebas.existe(prueba):
        consulta = consulta.filter(Marca.prueba == prueba)
    if atleta_id is not None:
        consulta = consulta.filter(Marca.atleta_id == atleta_id)
    if contexto == "competencia":
        consulta = consulta.filter(Marca.es_competencia.is_(True))
    elif contexto == "entrenamiento":
        consulta = consulta.filter(Marca.es_competencia.is_(False))
    filas = consulta.order_by(Marca.fecha.desc(), Marca.id.desc()).limit(100).all()

    # Con una prueba elegida se arma el ranking del club: es la vista que el
    # profesor usa para armar la posta o decidir quién va a la competencia.
    #
    # Va con su propia consulta y SIN límite, a propósito. Antes se armaba sobre
    # `filas`, que trae solo las 100 más recientes para la tabla de arriba: pasadas
    # las 100 marcas de una prueba, el atleta cuyo mejor registro era de temporadas
    # anteriores desaparecía del ranking, y al que quedaba se le mostraba como
    # "mejor" lo mejor de lo reciente. Justo al revés de para qué sirve la pantalla.
    ranking = []
    if pruebas.existe(prueba):
        ranking_q = (db.query(Marca, User)
                     .join(User, User.id == Marca.atleta_id)
                     .filter(Marca.prueba == prueba))
        if contexto == "competencia":
            ranking_q = ranking_q.filter(Marca.es_competencia.is_(True))
        elif contexto == "entrenamiento":
            ranking_q = ranking_q.filter(Marca.es_competencia.is_(False))
        historial = ranking_q.order_by(Marca.fecha, Marca.id).all()
        mejores: dict[int, Marca] = {}
        nombres: dict[int, User] = {}
        for marca, atleta in historial:
            nombres[atleta.id] = atleta
            actual = mejores.get(atleta.id)
            if actual is None or pruebas.es_mejora(prueba, marca.valor, actual.valor):
                mejores[atleta.id] = marca
        ranking = sorted(
            ({"atleta": nombres[aid], "marca": m} for aid, m in mejores.items()),
            key=lambda r: r["marca"].valor,
            reverse=not pruebas.menor_es_mejor(prueba))

    filtros_volver = []
    if pruebas.existe(prueba):
        filtros_volver.append(("prueba", prueba))
    if atleta_id is not None:
        filtros_volver.append(("atleta_id", str(atleta_id)))
    if contexto:
        filtros_volver.append(("contexto", contexto))
    volver_actual = f"/marcas?{urlencode(filtros_volver)}" if filtros_volver else "/marcas"

    return templates.TemplateResponse(request, "panel/marcas.html", {
        "user": user,
        "filas": filas,
        "ranking": ranking,
        "prueba": prueba,
        "atleta_id": atleta_id,
        "contexto": contexto,
        "volver_actual": volver_actual,
        "pruebas": pruebas,
        "pruebas_meta": pruebas.metadatos(),
        "grupos": pruebas.grupos(),
        "categorias": pruebas.CATEGORIAS,
        "atletas": db.query(User).filter(User.role == "atleta", User.is_active.is_(True))
                     .order_by(User.full_name, User.username).all(),
        "hoy": hoy(),
        "error": request.query_params.get("error"),
        "record_guardado": _record_guardado(db, request.query_params.get("marca_guardada")),
    })


@router.post("", response_class=HTMLResponse)
async def registrar(
    request: Request,
    atleta_id: int = Form(...),
    prueba: str = Form(""),
    fecha: str = Form(""),
    valor: str = Form(""),
    viento: str = Form(""),
    es_competencia: str = Form(""),
    competencia: str = Form(""),
    lugar: str = Form(""),
    nota: str = Form(""),
    volver: str = Form(""),
    db: Session = Depends(get_db),
):
    get_current_profesor(request, db)
    if not db.query(User).filter(User.id == atleta_id, User.role == "atleta").first():
        raise HTTPException(status_code=404, detail="No existe ese atleta.")

    destino_base = ruta_interna(volver, "/marcas")
    if not pruebas.existe(prueba):
        return RedirectResponse(
            url=con_parametro(destino_base, "error", "prueba", quitar=("marca_guardada",)),
            status_code=302,
        )

    numero = _valor(valor, prueba)
    if numero is None or numero <= 0 or numero > VALOR_MAXIMO:
        return RedirectResponse(
            url=con_parametro(destino_base, "error", "valor", quitar=("marca_guardada",)),
            status_code=302,
        )

    fecha_texto = (fecha or "").strip()
    if fecha_texto:
        try:
            cuando = date.fromisoformat(fecha_texto)
        except ValueError:
            return RedirectResponse(
                url=con_parametro(destino_base, "error", "fecha", quitar=("marca_guardada",)),
                status_code=302,
            )
        if cuando.isoformat() != fecha_texto or not fecha_razonable(cuando):
            return RedirectResponse(
                url=con_parametro(destino_base, "error", "fecha", quitar=("marca_guardada",)),
                status_code=302,
            )
    else:
        cuando = hoy()

    aire = None
    if viento.strip():
        try:
            aire = Decimal(viento.strip().replace(",", "."))
        except InvalidOperation:
            return RedirectResponse(
                url=con_parametro(destino_base, "error", "viento", quitar=("marca_guardada",)),
                status_code=302,
            )
        if abs(aire) > VIENTO_MAXIMO:
            return RedirectResponse(
                url=con_parametro(destino_base, "error", "viento", quitar=("marca_guardada",)),
                status_code=302,
            )

    marca = Marca(
        atleta_id=atleta_id, prueba=prueba, fecha=cuando, valor=numero,
        viento=aire, es_competencia=es_competencia == "si",
        competencia=competencia.strip()[:120] or None,
        lugar=lugar.strip()[:120] or None,
        nota=nota.strip()[:200] or None,
    )
    db.add(marca)
    db.flush()
    marca_id = marca.id
    db.commit()
    destino = destino_base
    partes_url = urlsplit(destino)
    if partes_url.path == "/marcas" and _record_guardado(db, str(marca_id)):
        destino = con_parametro(destino, "marca_guardada", str(marca_id), quitar=("error",))
    return RedirectResponse(url=destino, status_code=302)


@router.post("/{marca_id}/borrar", response_class=HTMLResponse)
async def borrar(marca_id: int, request: Request, volver: str = Form(""),
                 db: Session = Depends(get_db)):
    get_current_profesor(request, db)
    marca = db.query(Marca).filter(Marca.id == marca_id).first()
    if not marca:
        raise HTTPException(status_code=404, detail="No existe esa marca.")
    db.delete(marca)
    db.commit()
    destino = ruta_interna(volver, "/marcas")
    return RedirectResponse(url=destino, status_code=302)
