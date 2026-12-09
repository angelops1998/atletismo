"""Escala de esfuerzo percibido (RPE Borg CR10) independiente del sistema semanal."""

# RPE (esfuerzo percibido) de 1 a 10, escala de Borg CR10, usada por el club.
# Cada número lleva su descriptor y pertenece a una franja de intensidad con su
# clase CSS para diferenciar visualmente el esfuerzo percibido.
# (desde, hasta, nombre de la franja, clase CSS)
RPE_FRANJAS = [
    (1, 1, "Muy liviano", "rpe-1"),
    (2, 3, "Liviano", "rpe-2"),
    (4, 5, "Moderado", "rpe-3"),
    (6, 7, "Vigoroso", "rpe-4"),
    (8, 10, "Muy vigoroso · máximo", "rpe-5"),
]

_RPE_TEXTOS = {
    1: "Muy liviano",
    2: "Liviano",
    3: "Algo fácil",
    4: "Moderado",
    5: "Moderado",
    6: "Algo duro",
    7: "Duro",
    8: "Muy duro",
    9: "Muy duro",
    10: "Máximo",
}

# (número, descriptor, clase CSS de su franja), del 1 al 10, para el formulario.
RPE_ESCALA = [
    (n, _RPE_TEXTOS[n], next(c for d, h, _t, c in RPE_FRANJAS if d <= n <= h))
    for n in range(1, 11)
]
