"""Series cronológicas de marcas agrupadas por prueba."""
from collections import defaultdict

from . import grafico, pruebas


def records_personales(intentos):
    """Identifica mejoras estrictas sobre marcas cronológicamente anteriores de una prueba."""
    mejor = None
    records = set()
    for marca in intentos:
        if mejor is None:
            mejor = marca.valor
        elif pruebas.es_mejora(marca.prueba, marca.valor, mejor):
            records.add(marca.id)
            mejor = marca.valor
    return records


def por_prueba(marcas):
    grupos = defaultdict(list)
    for marca in sorted(marcas, key=lambda m: (m.fecha, m.id)):
        grupos[marca.prueba].append(marca)

    resumen = []
    for clave, intentos in grupos.items():
        valores = [m.valor for m in intentos]
        unidad = pruebas.unidad(clave)
        serie = grafico.linea(valores, fechas=[m.fecha for m in intentos], alto=130)
        for punto in serie["puntos"]:
            punto["etiqueta"] = pruebas.formatear(clave, punto["valor"])
        resumen.append({
            "clave": clave,
            "nombre": pruebas.nombre(clave),
            "unidad": unidad,
            "decimales": pruebas.decimales(clave),
            "mejor": pruebas.mejor(clave, valores),
            "ultima": intentos[-1],
            "cantidad": len(intentos),
            "marcas": intentos,
            "records_personales": records_personales(intentos),
            "grafico": serie,
            "progreso": pruebas.progreso_pct(clave, valores[-1], valores[0]) if len(valores) > 1 else None,
        })
    return sorted(resumen, key=lambda r: (r["ultima"].fecha, r["ultima"].id), reverse=True)
