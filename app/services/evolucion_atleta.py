"""Lectura del parte actual y evolución personal con calendario diario."""
from datetime import date, timedelta
from statistics import mean

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models.parte_diaria import ParteDiaria
from ..models.user import User
from ..tiempo import hoy
from . import grafico
from .fechas_registro import estado_fecha
from .parte_diaria import carga_diaria, resumen_mclean


def parte_de_hoy(db: Session, atleta_id: int, *, fecha: date | None = None) -> ParteDiaria | None:
    return db.scalar(select(ParteDiaria).where(
        ParteDiaria.atleta_id == atleta_id, ParteDiaria.fecha == (fecha or hoy()),
    ))


def resumen(db: Session, atleta_id: int, hasta: date, *, dias: int, atleta: User | None = None) -> dict:
    desde = hasta - timedelta(days=dias - 1)
    atleta = atleta or db.get(User, atleta_id)
    hoy_local = hoy()
    partes = db.scalars(select(ParteDiaria).where(
        ParteDiaria.atleta_id == atleta_id, ParteDiaria.fecha.between(desde, hasta),
    ).order_by(ParteDiaria.fecha)).all()
    historial = [
        {
            "parte": parte,
            "mclean": resumen_mclean(parte),
            "carga": carga_diaria(parte),
            "editable": bool(atleta is not None and estado_fecha(atleta, parte.fecha, hoy_local) in ("aplicable", "alta_desconocida")),
        }
        for parte in partes
    ]
    por_fecha = {fila["parte"].fecha: fila for fila in historial}
    fechas = [desde + timedelta(days=i) for i in range(dias)]
    campos = {
        "mclean": {f: fila["mclean"]["suma"] for f, fila in por_fecha.items() if fila["mclean"]},
        "sueno": {f: fila["parte"].horas_sueno for f, fila in por_fecha.items()},
        "carga": {f: fila["carga"] for f, fila in por_fecha.items()},
    }
    limites = {"mclean": (5, 25), "sueno": (0, 24), "carga": (0, None)}
    graficos = {
        campo: grafico.linea([valores.get(f) for f in fechas], fechas=fechas,
                             minimo=limites[campo][0], maximo=limites[campo][1], alto=130)
        for campo, valores in campos.items() if any(v is not None for v in valores.values())
    }
    return {
        "desde": desde,
        "hasta": hasta,
        "dias": dias,
        "historial": historial,
        "historial_reciente": list(reversed(historial)),
        "graficos": graficos,
        "mclean_promedio": round(mean(campos["mclean"].values()), 1) if campos["mclean"] else None,
        "sueno_promedio": round(mean(campos["sueno"].values()), 1) if campos["sueno"] else None,
        "entrenaron": sum(1 for p in partes if p.entreno_hoy),
        "con_molestia": sum(1 for p in partes if p.hay_molestia),
    }
