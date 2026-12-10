"""Carga RPE-sesión diaria, separada de las sesiones históricas."""
from bisect import bisect_right
from collections import defaultdict
from datetime import date, timedelta

from .fechas_registro import MAX_DIAS_RANGO
from .grafico import calendario_observado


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


def resumen_carga(registros, atletas, desde, hasta, *, altas=None):
    """Suma observada y total condicionado a medir todos los días aplicables."""
    atletas = set(atletas)
    altas = altas or {}
    registros = sorted(
        (dict(r, carga=carga_medida(r["entreno_hoy"], r["rpe_diario"], r["duracion_total_min"]))
         for r in registros if r["atleta_id"] in atletas
         and (desde is None or r["fecha"] >= desde) and (hasta is None or r["fecha"] <= hasta)),
        key=lambda r: (r["fecha"], r["atleta_id"]),
    )
    por_semana, por_fecha = defaultdict(list), defaultdict(list)
    tiene_periodo = desde is not None and hasta is not None
    omitir_semanas = tiene_periodo and (hasta - desde).days >= MAX_DIAS_RANGO
    aplicables = []
    observadas = [r["carga"] for r in registros if r["carga"] is not None]
    inicios = sorted(altas.get(a) or date.min for a in atletas)

    def esperados(inicio, fin):
        return sum(max(0, (fin - max(alta, inicio)).days + 1) for alta in inicios)

    for r in registros:
        fecha = r["fecha"]
        valores = por_fecha[fecha]
        if fecha < (altas.get(r["atleta_id"]) or date.min):
            continue
        if tiene_periodo and not omitir_semanas:
            por_semana[fecha - timedelta(days=fecha.weekday())].append(r["carga"])
        valores.append(r["carga"])
        aplicables.append(r["carga"])

    semanas = []
    total_periodo = None
    if tiene_periodo and atletas:
        total_periodo = total_completo(aplicables, esperados(desde, hasta))
    if tiene_periodo and atletas and not omitir_semanas:
        for ordinal in range(desde.toordinal() - desde.weekday(), hasta.toordinal() + 1, 7):
            lunes = date.fromordinal(ordinal)
            fin = date.fromordinal(min(ordinal + 6, date.max.toordinal()))
            valores = por_semana[lunes]
            cantidad = esperados(lunes, fin)
            completa = desde <= lunes and ordinal + 6 <= hasta.toordinal()
            semanas.append(dict(desde=lunes, hasta=fin,
                                total=total_completo(valores, cantidad) if completa else None,
                                medidos=sum(v is not None for v in valores), esperados=cantidad))
    por_dia = {fecha: total_completo(valores, bisect_right(inicios, fecha))
               for fecha, valores in por_fecha.items()}
    fechas = calendario_observado(sorted(por_dia))
    return dict(registros=registros, semanas=semanas, semanas_omitidas=omitir_semanas,
                max_dias_semanas=MAX_DIAS_RANGO,
                serie=[por_dia.get(f) for f in fechas], fechas_serie=fechas,
                registrada=sum(observadas) if observadas else None,
                medidos=len(observadas), total_periodo=total_periodo, desde=desde, hasta=hasta)
