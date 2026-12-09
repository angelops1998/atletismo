"""Consultas y agregaciones para las pantallas docentes del parte diario."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, timedelta
from statistics import mean

from sqlalchemy import func, or_
from sqlalchemy.orm import Session, selectinload

from ..models.parte_diaria import ParteDiaria
from ..models.sesion_entrenamiento import SesionEntrenamiento
from ..models.user import User
from ..tiempo import hoy
from .carga_interna import carga_medida, resumen_carga, total_completo
from . import grafico


def _cargas(registros, atletas, desde, hasta, *, altas=None):
    result = resumen_carga(registros, atletas, desde, hasta, altas=altas)
    result["grafico"] = grafico.linea(result["serie"], fechas=result["fechas_serie"], minimo=0, alto=125)
    return result


def seleccionar_atletas(db: Session, *, atleta_ids=None, categoria=None,
                        activos=True, fecha_hasta=None) -> list[User]:
    """Padrón actual para consultas docentes. Los filtros nunca amplían el padrón."""
    query = db.query(User).filter(User.role == "atleta")
    if activos is not None:
        query = query.filter(User.is_active.is_(activos))
    if atleta_ids is not None:
        query = query.filter(User.id.in_(atleta_ids))
    if categoria is not None:
        query = query.filter(User.categoria == categoria)
    if fecha_hasta is not None:
        query = query.filter(or_(User.fecha_alta.is_(None), User.fecha_alta <= fecha_hasta))
    return query.order_by(User.full_name, User.username, User.id).all()


def _porcentaje(numerador, denominador):
    return round(100 * numerador / denominador, 1) if denominador else None


def cobertura_atleta(atleta, fechas, desde, hasta):
    """Cobertura nominal desde el alta conocida dentro del padrón activo actual."""
    alta = atleta.fecha_alta if atleta else None
    if alta is None or not atleta.is_active or desde is None or hasta is None:
        return {"registrados": None, "esperados": None, "porcentaje": None}
    inicio = max(alta, desde)
    esperados = max(0, (hasta - inicio).days + 1)
    registrados = sum(inicio <= fecha <= hasta for fecha in fechas)
    return {"registrados": registrados, "esperados": esperados,
            "porcentaje": _porcentaje(registrados, esperados)}


def indicadores_observados(registros, *, desde=None, hasta=None, alta=None):
    """Mediciones disponibles por parte; el descanso es una observación de carga."""
    entrenos = [r for r in registros if r["entreno_hoy"]]
    rpes = [r["rpe_diario"] for r in entrenos if r["rpe_diario"] is not None]
    cargas = [carga_medida(r["entreno_hoy"], r["rpe_diario"], r["duracion_total_min"]) for r in registros]
    medidas = [c for c in cargas if c is not None]
    inicio = max(desde, alta or desde) if desde is not None else None
    total = None
    if inicio is not None and hasta is not None and inicio <= hasta:
        total = total_completo(
            (c for r, c in zip(registros, cargas) if inicio <= r["fecha"] <= hasta),
            (hasta - inicio).days + 1,
        )
    return {
        "reportes": len(registros),
        "mclean_registrados": sum(r["mclean_suma"] is not None for r in registros),
        "sueno_registrados": sum(r["horas_sueno"] is not None for r in registros),
        "rpe_diario_promedio": round(float(mean(rpes)), 1) if rpes else None,
        "rpe_diario_registrados": len(rpes),
        "rpe_diario_sin_registro": len(entrenos) - len(rpes),
        "carga_registrada": sum(medidas) if medidas else None,
        "carga_medidos": len(medidas),
        "carga_total": total,
        "carga_mediciones_pct": _porcentaje(len(medidas), len(registros)),
        "entreno": len(entrenos),
        "no_entreno": len(registros) - len(entrenos),
        "molestias": sum(1 for r in registros if r["hay_molestia"]),
        "sintomas": sum(1 for r in registros if r["sintomas_enfermedad"]),
    }


_CARGA = (
    selectinload(ParteDiaria.entrenamiento_principal),
    selectinload(ParteDiaria.sesiones),
)
INDICADORES = (
    ("sueno_calidad", "Calidad del sueño"),
    ("fatiga", "Fatiga"),
    ("dolor_muscular", "Dolor muscular"),
    ("estres", "Estrés"),
    ("animo", "Ánimo"),
)


INDICADORES_MCLEAN = (
    ("mclean_sueno", "Calidad del sueño"), ("mclean_fatiga", "Fatiga"),
    ("mclean_dolor_muscular", "Dolor muscular"), ("mclean_estres", "Estrés"),
    ("mclean_animo", "Ánimo"),
)
TIPOS_DURACION = ("no_especificada", "trabajo_principal")


def resumen_sesiones(sesiones):
    """Agrega cada semántica por separado, usando siempre la carga guardada."""
    grupos = {}
    for tipo in TIPOS_DURACION:
        items = [s for s in sesiones if s.tipo_duracion == tipo]
        n = len(items)
        grupos[tipo] = {
            "cantidad": n, "minutos": sum(s.duracion_min for s in items),
            "duracion_promedio": round(mean(s.duracion_min for s in items), 1) if n else None,
            "rpe_promedio": round(mean(s.rpe for s in items), 1) if n else None,
            "carga": sum(s.carga_sesion for s in items),
            "carga_promedio": round(mean(s.carga_sesion for s in items), 1) if n else None,
        }
    return grupos


def parsear_fecha_filtro(valor: str | None, nombre: str) -> date | None:
    if not valor:
        return None
    try:
        parsed = date.fromisoformat(valor)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"La fecha «{nombre}» no es válida.") from exc
    if parsed.isoformat() != valor:
        raise ValueError(f"La fecha «{nombre}» debe usar AAAA-MM-DD.")
    return parsed


def reportes_de_fecha(db: Session, dia: date, atleta_ids: list[int] | None = None) -> list[ParteDiaria]:
    if atleta_ids is not None and not atleta_ids:
        return []
    query = (db.query(ParteDiaria)
             .join(User, User.id == ParteDiaria.atleta_id)
             .options(*_CARGA)
             .filter(ParteDiaria.fecha == dia))
    if atleta_ids is not None:
        query = query.filter(ParteDiaria.atleta_id.in_(atleta_ids))
    return query.order_by(ParteDiaria.atleta_id).all()


def ultimas_fechas(db: Session, atleta_ids: list[int]) -> dict[int, date]:
    if not atleta_ids:
        return {}
    return dict(db.query(ParteDiaria.atleta_id, func.max(ParteDiaria.fecha))
                .filter(ParteDiaria.atleta_id.in_(atleta_ids))
                .group_by(ParteDiaria.atleta_id).all())


def historial_atleta(
    db: Session, atleta_id: int, *, desde: date | None = None,
    hasta: date | None = None, pagina: int = 1, por_pagina: int = 20,
) -> tuple[list[ParteDiaria], int, int, int]:
    query = db.query(ParteDiaria).options(*_CARGA).filter(ParteDiaria.atleta_id == atleta_id)
    if desde:
        query = query.filter(ParteDiaria.fecha >= desde)
    if hasta:
        query = query.filter(ParteDiaria.fecha <= hasta)
    total = query.count()
    paginas = max(1, (total + por_pagina - 1) // por_pagina)
    pagina = min(pagina, paginas)
    rows = (query.order_by(ParteDiaria.fecha.desc(), ParteDiaria.id.desc())
            .offset((pagina - 1) * por_pagina).limit(por_pagina).all())
    return rows, total, pagina, paginas


def resumen_diario_atleta(
    db: Session, atleta_id: int, *, desde: date | None = None,
    hasta: date | None = None, atleta: User | None = None,
) -> dict:
    """Resumen y serie cronológica desde partes diarios del rango elegido.

    La consulta principal devuelve solo columnas escalares. Las sesiones se
    agregan aparte por fecha, evitando cargar el historial ORM completo para
    calcular tarjetas y gráficas. Cada sesión cuenta una vez; minutos y carga
    son sumas de los campos ya guardados en ``SesionEntrenamiento``.
    """
    campos = [campo for campo, _ in INDICADORES] + [campo for campo, _ in INDICADORES_MCLEAN] + ["mclean_suma", "mclean_promedio", "horas_sueno"]
    query = db.query(
        ParteDiaria.fecha.label("fecha"),
        ParteDiaria.atleta_id.label("atleta_id"),
        ParteDiaria.rpe_diario.label("rpe_diario"),
        ParteDiaria.duracion_total_min.label("duracion_total_min"),
        ParteDiaria.version_cuestionario.label("version_cuestionario"),
        *[getattr(ParteDiaria, campo).label(campo) for campo, _ in INDICADORES_MCLEAN],
        ParteDiaria.sueno_calidad.label("sueno_calidad"),
        ParteDiaria.fatiga.label("fatiga"),
        ParteDiaria.dolor_muscular.label("dolor_muscular"),
        ParteDiaria.estres.label("estres"),
        ParteDiaria.animo.label("animo"),
        ParteDiaria.horas_sueno.label("horas_sueno"),
        ParteDiaria.entreno_hoy.label("entreno_hoy"),
        ParteDiaria.hay_molestia.label("hay_molestia"),
        ParteDiaria.sintomas_enfermedad.label("sintomas_enfermedad"),
    ).filter(ParteDiaria.atleta_id == atleta_id)
    if desde:
        query = query.filter(ParteDiaria.fecha >= desde)
    if hasta:
        query = query.filter(ParteDiaria.fecha <= hasta)
    observaciones = [dict(row._mapping) for row in query.order_by(ParteDiaria.fecha).all()]
    for reporte in observaciones:
        valores = [reporte[campo] for campo, _ in INDICADORES_MCLEAN]
        suma = sum(valores) if reporte["version_cuestionario"] == "mclean_1_5" and all(v is not None for v in valores) else None
        reporte["mclean_suma"] = suma
        reporte["mclean_promedio"] = suma / 5 if suma is not None else None

    sesiones_query = (db.query(
        ParteDiaria.fecha.label("fecha"),
        ParteDiaria.entreno_hoy.label("entreno_hoy"),
        SesionEntrenamiento.tipo_duracion.label("tipo_duracion"),
        func.count(SesionEntrenamiento.id).label("cantidad"),
        func.sum(SesionEntrenamiento.duracion_min).label("minutos"),
        func.sum(SesionEntrenamiento.rpe).label("suma_rpe"),
        func.sum(SesionEntrenamiento.carga_sesion).label("carga"),
    ).join(SesionEntrenamiento, SesionEntrenamiento.parte_diaria_id == ParteDiaria.id)
        .filter(ParteDiaria.atleta_id == atleta_id))
    if desde:
        sesiones_query = sesiones_query.filter(ParteDiaria.fecha >= desde)
    if hasta:
        sesiones_query = sesiones_query.filter(ParteDiaria.fecha <= hasta)
    agrupadas = sesiones_query.group_by(ParteDiaria.fecha, ParteDiaria.entreno_hoy, SesionEntrenamiento.tipo_duracion).all()
    sesiones_por_fecha = defaultdict(dict)
    for row in agrupadas:
        sesiones_por_fecha[row.fecha][row.tipo_duracion] = {
            "cantidad": int(row.cantidad or 0), "minutos": int(row.minutos or 0),
            "suma_rpe": int(row.suma_rpe or 0), "carga": int(row.carga or 0),
        }
    for reporte in observaciones:
        reporte["sesiones"] = sesiones_por_fecha.get(reporte["fecha"], {})

    def promedio(campo: str) -> float | None:
        valores = [float(reporte[campo]) for reporte in observaciones if reporte[campo] is not None]
        return round(mean(valores), 1) if valores else None

    def resumen_por_estado(entreno_hoy):
        por_tipo = {}
        for tipo in TIPOS_DURACION:
            rows = [r for r in agrupadas if r.tipo_duracion == tipo and r.entreno_hoy == entreno_hoy]
            n = sum(int(r.cantidad or 0) for r in rows)
            por_tipo[tipo] = {
                "cantidad": n, "minutos": sum(int(r.minutos or 0) for r in rows),
                "rpe_promedio": round(sum(int(r.suma_rpe or 0) for r in rows) / n, 1) if n else None,
                "carga": sum(int(r.carga or 0) for r in rows),
            }
        return {"cantidad": sum(v["cantidad"] for v in por_tipo.values()), "por_tipo": por_tipo}
    fechas = [r["fecha"] for r in observaciones]
    fechas_serie = grafico.calendario_observado(fechas)
    por_fecha = {r["fecha"]: r for r in observaciones}
    series = {
        campo: [por_fecha.get(fecha, {}).get(campo) for fecha in fechas_serie]
        for campo in campos
    }
    inicio_carga = desde or (fechas[0] if fechas else None)
    fin_carga = hasta or (fechas[-1] if fechas else None)
    alta = atleta.fecha_alta if atleta else None
    indicadores = indicadores_observados(observaciones, desde=inicio_carga, hasta=fin_carga, alta=alta)
    cobertura = cobertura_atleta(atleta, fechas, desde or (atleta.fecha_alta if atleta else None),
                                 min(hasta, hoy()) if hasta else hoy())
    return {
        "reportes": indicadores["reportes"],
        "primera_fecha": fechas[0] if fechas else None,
        "ultima_fecha": fechas[-1] if fechas else None,
        "promedios": {campo: promedio(campo) for campo in campos},
        "molestias": indicadores["molestias"],
        "sintomas": indicadores["sintomas"],
        "entrenaron": indicadores["entreno"],
        "no_entrenaron": indicadores["no_entreno"],
        "indicadores": indicadores,
        "cobertura": cobertura,
        "sesiones": resumen_por_estado(True),
        "sesiones_descanso": resumen_por_estado(False),
        "observaciones": observaciones,
        "cargas": _cargas(observaciones, [atleta_id], inicio_carga, fin_carga, altas={atleta_id: alta}),
        "series": series,
        "fechas_serie": fechas_serie,
    }


def reportes_del_periodo(
    db: Session, desde: date, hasta: date, atleta_ids: list[int] | None = None,
) -> list[ParteDiaria]:
    if atleta_ids is not None and not atleta_ids:
        return []
    query = (db.query(ParteDiaria)
             .join(User, User.id == ParteDiaria.atleta_id)
             .options(*_CARGA)
             .filter(ParteDiaria.fecha >= desde, ParteDiaria.fecha <= hasta,
                     User.role == "atleta", User.is_active.is_(True)))
    if atleta_ids is not None:
        query = query.filter(ParteDiaria.atleta_id.in_(atleta_ids))
    return query.order_by(ParteDiaria.fecha, ParteDiaria.atleta_id).all()


def _promedio(reportes: list[ParteDiaria], campo: str) -> float | None:
    valores = [float(getattr(r, campo)) for r in reportes if getattr(r, campo) is not None]
    return round(mean(valores), 1) if valores else None


def _promedios_totales_mclean(reportes: list[ParteDiaria]) -> tuple[float | None, float | None]:
    totales = [sum(getattr(r, campo) for campo, _ in INDICADORES_MCLEAN)
               for r in reportes if r.version_cuestionario == "mclean_1_5"]
    return (round(mean(totales), 1), round(mean(totales) / 5, 1)) if totales else (None, None)


def _medicion(reporte):
    return {campo: getattr(reporte, campo) for campo in (
        "fecha", "atleta_id", "entreno_hoy", "rpe_diario", "duracion_total_min",
        "horas_sueno", "hay_molestia", "sintomas_enfermedad",
    )} | {"mclean_suma": (
        sum(getattr(reporte, campo) for campo, _ in INDICADORES_MCLEAN)
        if reporte.version_cuestionario == "mclean_1_5" else None
    )}


def resumen_reportes(reportes: list[ParteDiaria], atletas: list[User], desde: date, hasta: date) -> dict:
    """Agrega solo observaciones existentes; no completa reportes faltantes con ceros."""
    por_atleta: dict[int, list[ParteDiaria]] = defaultdict(list)
    por_dia: dict[date, list[ParteDiaria]] = defaultdict(list)
    sesiones_por_atleta: dict[int, list[SesionEntrenamiento]] = defaultdict(list)
    sesiones_descanso_por_atleta: dict[int, list[SesionEntrenamiento]] = defaultdict(list)
    for reporte in reportes:
        por_atleta[reporte.atleta_id].append(reporte)
        por_dia[reporte.fecha].append(reporte)

    zonas: Counter[str] = Counter()
    tipos: Counter[str] = Counter()
    sesiones: list[SesionEntrenamiento] = []
    sesiones_descanso: list[SesionEntrenamiento] = []
    for reporte in reportes:
        if reporte.hay_molestia:
            zonas.update(reporte.molestia_zona or [])
        if reporte.entreno_hoy and reporte.entrenamiento_principal:
            tipos[reporte.entrenamiento_principal.estructura_tipo] += 1
        if reporte.entreno_hoy:
            sesiones.extend(reporte.sesiones or [])
            sesiones_por_atleta[reporte.atleta_id].extend(reporte.sesiones or [])
        else:
            sesiones_descanso.extend(reporte.sesiones or [])
            sesiones_descanso_por_atleta[reporte.atleta_id].extend(reporte.sesiones or [])

    dias = (hasta - desde).days + 1
    hasta_cobertura = min(hasta, hoy())
    atletas_con_alta = [a for a in atletas if a.is_active and a.fecha_alta is not None]
    cobertura_por_atleta = {
        a.id: cobertura_atleta(a, (r.fecha for r in por_atleta.get(a.id, [])), desde, hasta_cobertura)
        for a in atletas
    }
    posibles = sum(cobertura_por_atleta[a.id]["esperados"] for a in atletas_con_alta) if atletas_con_alta else None
    registrados_cobertura = sum(cobertura_por_atleta[a.id]["registrados"] for a in atletas_con_alta)
    mediciones = {a.id: [_medicion(r) for r in por_atleta.get(a.id, [])] for a in atletas}
    indicadores = indicadores_observados([r for rows in mediciones.values() for r in rows])
    promedios = {campo: _promedio(reportes, campo) for campo, _ in INDICADORES}
    promedios["horas_sueno"] = _promedio(reportes, "horas_sueno")
    promedios_mclean = {campo: _promedio(reportes, campo) for campo, _ in INDICADORES_MCLEAN}
    mclean_reportes = [r for r in reportes if r.version_cuestionario == "mclean_1_5"]
    promedios_mclean["suma"], promedios_mclean["promedio"] = _promedios_totales_mclean(reportes)
    distribuciones_mclean = {campo: {v: sum(1 for r in mclean_reportes if getattr(r, campo) == v)
                                    for v in range(1, 6)} for campo, _ in INDICADORES_MCLEAN}
    distribuciones = {}
    for campo, _ in INDICADORES:
        conteo = Counter(getattr(r, campo) for r in reportes if getattr(r, campo) is not None)
        distribuciones[campo] = {valor: conteo.get(valor, 0) for valor in range(1, 11)}
    resumen_atletas = []
    for atleta in atletas:
        rows = por_atleta.get(atleta.id, [])
        sesiones_atleta = sesiones_por_atleta.get(atleta.id, [])
        suma, promedio_mclean = _promedios_totales_mclean(rows)
        resumen_atletas.append({
            "atleta": atleta,
            **indicadores_observados(mediciones[atleta.id], desde=desde, hasta=hasta, alta=atleta.fecha_alta),
            "cobertura": cobertura_por_atleta[atleta.id],
            "promedios": {campo: _promedio(rows, campo) for campo, _ in INDICADORES},
            "promedios_mclean": {campo: _promedio(rows, campo) for campo, _ in INDICADORES_MCLEAN},
            "mclean_suma": suma,
            "mclean_promedio": promedio_mclean,
            "sesiones_por_tipo": resumen_sesiones(sesiones_atleta),
            "horas_sueno": _promedio(rows, "horas_sueno"),
            "sesiones": len(sesiones_atleta),
            "sesiones_descanso": len(sesiones_descanso_por_atleta.get(atleta.id, [])),
        })
    resumen_atletas.sort(key=lambda fila: (fila["reportes"] == 0, fila["reportes"], fila["atleta"].nombre.lower()))

    tendencia = []
    for dia, rows in sorted(por_dia.items()):
        suma, promedio_mclean = _promedios_totales_mclean(rows)
        elegibles = {a.id for a in atletas_con_alta if a.fecha_alta <= dia <= hasta_cobertura}
        tendencia.append({
            "fecha": dia,
            "reportes": len(rows),
            "cobertura_esperados": len(elegibles) if atletas_con_alta and dia <= hasta_cobertura else None,
            "cobertura_registrados": sum(r.atleta_id in elegibles for r in rows),
            **{campo: _promedio(rows, campo) for campo, _ in INDICADORES},
            **{campo: _promedio(rows, campo) for campo, _ in INDICADORES_MCLEAN},
            "mclean_suma": suma,
            "mclean_promedio": promedio_mclean,
            "horas_sueno": _promedio(rows, "horas_sueno"),
            "molestias": sum(1 for r in rows if r.hay_molestia),
            "sintomas": sum(1 for r in rows if r.sintomas_enfermedad),
            "entreno": sum(1 for r in rows if r.entreno_hoy),
            "no_entreno": sum(1 for r in rows if not r.entreno_hoy),
        })

    nombres = {a.id: a.nombre for a in atletas}
    return {
        "cargas": _cargas([dict(r, nombre=nombres[r["atleta_id"]])
                           for rows in mediciones.values() for r in rows],
                          [a.id for a in atletas], desde, hasta, altas={a.id: a.fecha_alta for a in atletas}),
        "indicadores": indicadores,
        "total_reportes": len(reportes),
        "atletas_con_reporte": len(por_atleta),
        "atletas_sin_reporte": max(0, len(atletas) - len(por_atleta)),
        "dias_periodo": dias,
        "atletas_activos": len(atletas),
        "atletas_dia_posibles": posibles,
        "cobertura_registrados": registrados_cobertura,
        "atletas_sin_denominador": len(atletas) - len(atletas_con_alta),
        "cobertura_pct": _porcentaje(registrados_cobertura, posibles),
        "promedios": promedios,
        "promedios_mclean": promedios_mclean,
        "distribuciones_mclean": distribuciones_mclean,
        "distribuciones": distribuciones,
        "molestias": sum(1 for r in reportes if r.hay_molestia),
        "sintomas": sum(1 for r in reportes if r.sintomas_enfermedad),
        "entrenaron": sum(1 for r in reportes if r.entreno_hoy),
        "no_entrenaron": sum(1 for r in reportes if not r.entreno_hoy),
        "zonas": zonas.most_common(),
        "tipos": sorted(tipos.items()),
        "rpe_diario_promedio": indicadores["rpe_diario_promedio"],
        "rpe_diario_registrados": indicadores["rpe_diario_registrados"],
        "rpe_diario_sin_registro": indicadores["rpe_diario_sin_registro"],
        "tipos_diarios": Counter(r.tipo_entrenamiento_diario for r in reportes if r.tipo_entrenamiento_diario),
        "sesiones": {"cantidad": len(sesiones), "por_tipo": resumen_sesiones(sesiones),
                     "tipos_realizados": Counter(s.tipo_entrenamiento for s in sesiones)},
        "sesiones_descanso": {"cantidad": len(sesiones_descanso), "por_tipo": resumen_sesiones(sesiones_descanso)},
        "tendencia": tendencia,
        "filas_atletas": resumen_atletas,
    }


CATEGORIAS_ESTANDAR = (
    "Pequeños (5 a 8)",
    "Menores (10 a 13)",
    "Juveniles",
    "Mayores",
    "Máster",
)


def categorias_club(db: Session) -> list[str]:
    """Devuelve las categorías configuradas junto a las presentes en el padrón."""
    existentes = {
        c for (c,) in db.query(User.categoria)
        .filter(User.role == "atleta", User.categoria.isnot(None), User.categoria != "")
        .distinct().all()
    }
    ordenadas = list(CATEGORIAS_ESTANDAR)
    for cat in sorted(existentes):
        if cat not in ordenadas:
            ordenadas.append(cat)
    return ordenadas


def comparar_atletas(reportes: list[ParteDiaria], atletas: list[User], desde: date, hasta: date) -> dict:
    """Arma series comparativas de hasta cuatro atletas sin mezclar escalas."""
    por_atleta: dict[int, list[ParteDiaria]] = defaultdict(list)
    for r in reportes:
        por_atleta[r.atleta_id].append(r)

    series_mclean, series_sueno, series_carga, series_hist = [], [], [], []
    tiene_historico = False
    for a in atletas[:4]:
        rows = por_atleta.get(a.id, [])
        mclean_map, sueno_map, carga_map, hist_map = {}, {}, {}, {}
        for r in rows:
            if r.version_cuestionario == "mclean_1_5":
                vals = [getattr(r, c) for c, _ in INDICADORES_MCLEAN]
                if all(v is not None for v in vals):
                    mclean_map[r.fecha] = sum(vals)
            else:
                tiene_historico = True
                if r.sueno_calidad is not None:
                    hist_map[r.fecha] = float(r.sueno_calidad)
            if r.horas_sueno is not None:
                sueno_map[r.fecha] = float(r.horas_sueno)
            carga = carga_medida(r.entreno_hoy, r.rpe_diario, r.duracion_total_min)
            if carga is not None:
                carga_map[r.fecha] = carga
        series_mclean.append({"nombre": a.nombre, "por_fecha": mclean_map})
        series_sueno.append({"nombre": a.nombre, "por_fecha": sueno_map})
        series_carga.append({"nombre": a.nombre, "por_fecha": carga_map})
        series_hist.append({"nombre": a.nombre, "por_fecha": hist_map})

    return {
        "tiene_historico": tiene_historico,
        "graficos": {
            "mclean_suma": grafico.comparar_lineas(series_mclean, desde=desde, hasta=hasta, minimo=5, maximo=25),
            "horas_sueno": grafico.comparar_lineas(series_sueno, desde=desde, hasta=hasta, minimo=0, maximo=24),
            "carga": grafico.comparar_lineas(series_carga, desde=desde, hasta=hasta, minimo=0, maximo=None),
            "historico_sueno": grafico.comparar_lineas(series_hist, desde=desde, hasta=hasta, minimo=1, maximo=10) if tiene_historico else None,
        },
    }


def hora_mmss(segundos: int | None) -> str:
    if segundos is None:
        return "—"
    minutos, resto = divmod(int(segundos), 60)
    return f"{minutos:02d}:{resto:02d}"
