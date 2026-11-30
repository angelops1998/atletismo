"""Carga RPE-sesión diaria; las sesiones históricas no se suman aquí."""
from collections import defaultdict
from datetime import timedelta


def carga_medida(entreno, rpe, duracion):
    if not entreno:
        return 0
    if rpe is None or duracion is None:
        return None
    return rpe * duracion


def total_completo(valores, esperados):
    valores = list(valores)
    if not esperados or len(valores) != esperados or any(v is None for v in valores):
        return None
    return sum(valores)


def resumen_carga(registros, atletas, desde, hasta):
    """Solo el rango consultado; semanas cortadas o con ausencias son incompletas."""
    atletas = set(atletas)
    registros = [dict(r, carga=carga_medida(r['entreno_hoy'], r['rpe_diario'], r['duracion_total_min']))
                 for r in registros if r['atleta_id'] in atletas]
    por_semana, por_fecha = defaultdict(list), defaultdict(list)
    for r in registros:
        lunes = r['fecha'] - timedelta(days=r['fecha'].weekday())
        por_semana[lunes].append(r['carga'])
        por_fecha[r['fecha']].append(r['carga'])
    semanas = []
    if desde is not None and hasta is not None and atletas:
        lunes = desde - timedelta(days=desde.weekday())
        while lunes <= hasta:
            fin = lunes + timedelta(days=6)
            valores = por_semana[lunes]
            semanas.append(dict(desde=lunes, hasta=fin, total=total_completo(valores, 7 * len(atletas)),
                                medidos=sum(v is not None for v in valores), esperados=7 * len(atletas)))
            lunes += timedelta(days=7)
    tendencia = []
    for fecha, valores in sorted(por_fecha.items()):
        tendencia.append(dict(fecha=fecha, carga=total_completo(valores, len(atletas))))
    serie = []
    anterior = None
    for punto in tendencia:
        if anterior is not None and (punto['fecha'] - anterior).days > 1:
            serie.append(None)
        serie.append(punto['carga'])
        anterior = punto['fecha']
    return dict(registros=registros, semanas=semanas, serie=serie)
