"""Arma los puntos de los gráficos; el SVG lo dibuja el template.

No se usa ninguna librería de gráficos. La app se ve sobre todo en el celular del
atleta y del profesor: sumar 100 kB de JavaScript para dibujar cuatro líneas es
el tipo de cosa que hace que la página no abra con mala señal. Un <svg> generado
por Jinja pesa unos pocos bytes, se ve nítido en cualquier pantalla y se imprime
bien.

Todas las funciones devuelven coordenadas ya escaladas a un viewBox fijo, así el
template solo tiene que interpolar strings.
"""
from datetime import date, timedelta
from typing import Sequence, Optional

ANCHO = 600
ALTO = 180
MARGEN_X = 8
MARGEN_Y = 12


def _escala(valores: Sequence[Optional[float]]) -> tuple[float, float]:
    """Mínimo y máximo del eje Y, con un poco de aire arriba y abajo.

    Si todos los valores son iguales, se abre un rango artificial: sin esto la
    línea quedaría pegada al borde o se dividiría por cero.
    """
    limpios = [float(v) for v in valores if v is not None]
    if not limpios:
        return 0.0, 1.0
    minimo, maximo = min(limpios), max(limpios)
    if minimo == maximo:
        return minimo - 1, maximo + 1
    aire = (maximo - minimo) * 0.15
    return minimo - aire, maximo + aire


def calendario_observado(fechas: Sequence[date]) -> list[date]:
    """Fechas de observación más un marcador fechado por cada intervalo ausente."""
    calendario = []
    for fecha in fechas:
        if calendario and (fecha - calendario[-1]).days > 1:
            calendario.append(calendario[-1] + timedelta(days=1))
        calendario.append(fecha)
    return calendario


def linea_diaria(por_fecha, **opciones) -> dict:
    fechas = calendario_observado(sorted(por_fecha))
    return linea([por_fecha.get(fecha) for fecha in fechas], fechas=fechas, **opciones)


def comparar_lineas(series: Sequence[dict], *, desde: date | None = None, hasta: date | None = None,
                    ancho: int = ANCHO, alto: int = 155,
                    minimo: float | None = None, maximo: float | None = None) -> dict:
    """Superpone hasta cuatro series sobre un eje calendario, escala y unidad comunes."""
    todas_fechas = sorted({f for s in series for f in s["por_fecha"]})
    if desde is not None and hasta is not None and desde <= hasta:
        dias = (hasta - desde).days + 1
        fechas = [desde + timedelta(days=i) for i in range(dias)]
    elif todas_fechas:
        fechas = calendario_observado(todas_fechas)
    else:
        fechas = []

    if not fechas or not series:
        return {
            "series": [], "min": 0, "max": 1, "medio": 0.5,
            "ancho": ancho, "alto": alto, "tiene_datos": False,
            "fecha_min": desde, "fecha_max": hasta,
            "y_max_px": MARGEN_Y, "y_medio": round(alto / 2, 2),
            "y_min_px": alto - MARGEN_Y,
        }

    todos_valores = [
        float(s["por_fecha"][f])
        for s in series
        for f in fechas
        if s["por_fecha"].get(f) is not None
    ]
    auto_min, auto_max = _escala(todos_valores)
    y_min = auto_min if minimo is None else float(minimo)
    y_max = auto_max if maximo is None else float(maximo)
    if y_max <= y_min:
        y_max = y_min + 1

    util_x = ancho - MARGEN_X * 2
    util_y = alto - MARGEN_Y * 2
    posiciones = [f.toordinal() for f in fechas]
    amplitud = posiciones[-1] - posiciones[0]

    def x_de(i: int) -> float:
        proporcion = (posiciones[i] - posiciones[0]) / amplitud if amplitud else 0.5
        return MARGEN_X + util_x * proporcion

    def y_de(v: float) -> float:
        return MARGEN_Y + util_y * (1 - (float(v) - y_min) / (y_max - y_min))

    salida = []
    for idx, s in enumerate(series):
        por_fecha = s["por_fecha"]
        puntos, segmentos, actual = [], [], []
        observados = 0
        for i, fecha in enumerate(fechas):
            v = por_fecha.get(fecha)
            if v is None:
                if len(actual) > 1:
                    segmentos.append(actual)
                actual = []
                continue
            observados += 1
            p = {
                "x": round(x_de(i), 2),
                "y": round(y_de(v), 2),
                "valor": v,
                "es_cero": float(v) == 0.0,
                "fecha": fecha,
            }
            puntos.append(p)
            actual.append(p)
        if len(actual) > 1:
            segmentos.append(actual)
        salida.append({
            "nombre": s["nombre"],
            "clase": f"serie-{idx + 1}",
            "observados": observados,
            "segmentos": [" ".join(f"{p['x']},{p['y']}" for p in seg) for seg in segmentos],
            "puntos": puntos,
            "solo_puntos": not segmentos,
        })

    return {
        "series": salida,
        "min": round(y_min, 2),
        "max": round(y_max, 2),
        "medio": round((y_min + y_max) / 2, 2),
        "ancho": ancho,
        "alto": alto,
        "y_max_px": MARGEN_Y,
        "y_medio": round(MARGEN_Y + util_y / 2, 2),
        "y_min_px": round(MARGEN_Y + util_y, 2),
        "tiene_datos": bool(todos_valores),
        "fecha_min": fechas[0],
        "fecha_max": fechas[-1],
    }


def linea(valores: Sequence[Optional[float]], *, ancho: int = ANCHO, alto: int = ALTO,
          minimo: float | None = None, maximo: float | None = None,
          fechas: Sequence[date] | None = None) -> dict:
    """Serie de puntos para un gráfico de líneas.

    Los None (períodos sin observación) NO se interpolan: cortan la línea en
    segmentos. Dibujar una recta sobre una fecha sin datos haría creer que hubo
    un registro, que es justo lo contrario de lo que se quiere mostrar.
    """
    n = len(valores)
    posiciones = [fecha.toordinal() for fecha in fechas] if fechas is not None else range(n)
    if len(posiciones) != n:
        raise ValueError("Cada valor debe tener una posición.")
    if n == 0:
        return {
            "segmentos": [], "puntos": [], "min": 0, "max": 1, "medio": 0.5,
            "ancho": ancho, "alto": alto, "solo_puntos": True,
            "tiene_datos": False, "tiene_fechas": fechas is not None,
            "fecha_min": None, "fecha_max": None,
            "y_max_px": MARGEN_Y, "y_medio": round(alto / 2, 2),
            "y_min_px": alto - MARGEN_Y,
        }

    auto_min, auto_max = _escala(valores)
    y_min = auto_min if minimo is None else float(minimo)
    y_max = auto_max if maximo is None else float(maximo)
    if y_max == y_min:
        y_max = y_min + 1

    util_x = ancho - MARGEN_X * 2
    util_y = alto - MARGEN_Y * 2

    amplitud = posiciones[-1] - posiciones[0]

    def x_de(i: int) -> float:
        proporcion = (posiciones[i] - posiciones[0]) / amplitud if amplitud else 0.5
        return MARGEN_X + util_x * proporcion

    def y_de(v: float) -> float:
        return MARGEN_Y + util_y * (1 - (float(v) - y_min) / (y_max - y_min))

    puntos, segmentos, actual = [], [], []
    for i, v in enumerate(valores):
        if v is None:
            if len(actual) > 1:
                segmentos.append(actual)
            actual = []
            puntos.append(None)
            continue
        p = {
            "x": round(x_de(i), 2),
            "y": round(y_de(v), 2),
            "valor": v,
            "es_cero": float(v) == 0.0,
            "i": i,
        }
        if fechas is not None:
            p["fecha"] = fechas[i]
        puntos.append(p)
        actual.append(p)
    if len(actual) > 1:
        segmentos.append(actual)

    return {
        "segmentos": [" ".join(f"{p['x']},{p['y']}" for p in seg) for seg in segmentos],
        "puntos": puntos,
        "min": round(y_min, 2),
        "max": round(y_max, 2),
        "medio": round((y_min + y_max) / 2, 2),
        "ancho": ancho,
        "alto": alto,
        "y_max_px": MARGEN_Y,
        "y_medio": round(MARGEN_Y + util_y / 2, 2),
        "y_min_px": round(MARGEN_Y + util_y, 2),
        "tiene_datos": any(p is not None for p in puntos),
        "tiene_fechas": fechas is not None,
        "fecha_min": fechas[0] if fechas else None,
        "fecha_max": fechas[-1] if fechas else None,
        # Una sola lectura no dibuja línea: el template pinta igual el punto para
        # que el atleta que recién arranca vea que su dato quedó registrado.
        "solo_puntos": not segmentos,
    }


def barras(valores: Sequence[Optional[float]], *, maximo: float | None = None,
           ancho: int = ANCHO, alto: int = ALTO,
           etiquetas: Sequence[str] | None = None) -> dict:
    """Barras verticales desde el piso del gráfico (carga semanal, ingresos)."""
    n = len(valores)
    if etiquetas is not None and len(etiquetas) != n:
        raise ValueError("Cada barra debe tener su etiqueta.")
    if n == 0:
        return {
            "barras": [], "min": 0, "max": 1, "medio": 0.5,
            "ancho": ancho, "alto": alto, "piso": MARGEN_Y + (alto - MARGEN_Y * 2),
            "y_tope": MARGEN_Y, "y_medio": round(alto / 2, 2),
            "tiene_datos": False,
        }

    limpios = [float(v) for v in valores if v is not None]
    tope = float(maximo) if maximo is not None else (max(limpios) * 1.15 if limpios else 1)
    if tope <= 0:
        tope = 1

    util_x = ancho - MARGEN_X * 2
    util_y = alto - MARGEN_Y * 2
    paso = util_x / n
    grosor = max(paso * 0.55, 3)

    salida = []
    for i, v in enumerate(valores):
        valor = 0.0 if v is None else float(v)
        altura = util_y * min(max(valor, 0.0) / tope, 1)
        barra = {
            "x": round(MARGEN_X + paso * i + (paso - grosor) / 2, 2),
            "y": round(MARGEN_Y + util_y - altura, 2),
            "w": round(grosor, 2),
            "h": round(max(altura, 0), 2),
            "valor": v,
            "vacia": v is None,
            "es_cero": v is not None and valor == 0.0,
            "i": i,
        }
        if etiquetas is not None:
            barra["etiqueta"] = etiquetas[i]
        salida.append(barra)
    return {
        "barras": salida,
        "min": 0,
        "max": round(tope, 2),
        "medio": round(tope / 2, 2),
        "ancho": ancho,
        "alto": alto,
        "piso": MARGEN_Y + util_y,
        "y_tope": MARGEN_Y,
        "y_medio": round(MARGEN_Y + util_y / 2, 2),
        "tiene_datos": bool(limpios),
    }


def dispersion(pares: Sequence[tuple[float, float]], *, ancho: int = ANCHO,
               alto: int = ALTO) -> dict:
    """Nube de puntos para cruzar dos variables (bienestar contra rendimiento).

    Es el gráfico que contesta la pregunta del profesor: "¿las semanas en que
    duermen bien rinden más?". Ve la relación aunque no haya una fórmula detrás.
    """
    if not pares:
        return {"puntos": [], "ancho": ancho, "alto": alto}
    xs = [p[0] for p in pares]
    ys = [p[1] for p in pares]
    x_min, x_max = _escala(xs)
    y_min, y_max = _escala(ys)
    util_x = ancho - MARGEN_X * 2
    util_y = alto - MARGEN_Y * 2

    puntos = [{
        "x": round(MARGEN_X + util_x * (x - x_min) / (x_max - x_min), 2),
        "y": round(MARGEN_Y + util_y * (1 - (y - y_min) / (y_max - y_min)), 2),
        "vx": x, "vy": y,
    } for x, y in pares]
    return {"puntos": puntos, "ancho": ancho, "alto": alto,
            "x_min": round(x_min, 2), "x_max": round(x_max, 2),
            "y_min": round(y_min, 2), "y_max": round(y_max, 2)}


def correlacion(pares: Sequence[tuple[float, float]]) -> float | None:
    """Coeficiente de Pearson, redondeado. None si hay menos de 4 pares.

    Con tres puntos cualquier par de variables "correlaciona": pedir un mínimo
    evita mostrarle al profesor una relación que es puro ruido.
    """
    if len(pares) < 4:
        return None
    n = len(pares)
    xs = [float(p[0]) for p in pares]
    ys = [float(p[1]) for p in pares]
    mx, my = sum(xs) / n, sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = sum((x - mx) ** 2 for x in xs) ** 0.5
    dy = sum((y - my) ** 2 for y in ys) ** 0.5
    if not dx or not dy:
        return None
    return round(num / (dx * dy), 2)
