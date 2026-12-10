"""Carga datos de ejemplo para poder ver el sistema funcionando.

Sirve para probar y para mostrarle la app al profesor antes de que cargue a su
gente: las pantallas de panel, estadísticas y evolución no se entienden vacías.
Los datos están armados para que aparezca cada situación diaria que el sistema
registra (un atleta sin parte hoy, uno con molestia y dolor, uno con descanso
de 0 UA, uno con pocas horas de sueño y tres con cuotas adeudadas).

    python scripts/seed.py          # agrega los datos de ejemplo
    python scripts/seed.py --borrar # borra TODO y los vuelve a cargar
"""
import sys
import random
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import get_settings                        # noqa: E402
from app.database import SessionLocal                      # noqa: E402
from app.models.user import User                           # noqa: E402
from app.models.parte_diaria import ParteDiaria            # noqa: E402
from app.models.marca import Marca                         # noqa: E402
from app.models.pago import Pago                           # noqa: E402
from app.models.asistencia import Asistencia               # noqa: E402
from app.auth import hash_password                         # noqa: E402
from app.services import cobranza                          # noqa: E402
from app.tiempo import hoy                                 # noqa: E402
from scripts.demo_db_identity import (                     # noqa: E402
    DatabaseIdentityError,
    parse_and_validate_database_url,
    validate_before_write,
)

DIAS = 30
PASSWORD_DEMO = "atletismo123"
TIPOS_ENTRENAMIENTO = ("aerobico", "lactico", "velocidad", "fuerza")

# (nombre, usuario, categoría, prueba, cuota, perfil)
ATLETAS = [
    ("Lucía Fernández",   "lfernandez", "Juveniles", "100m",     150, "solida"),
    ("Mateo Rivas",       "mrivas",     "Mayores",   "400m",     150, "sobrecarga"),
    ("Camila Ortiz",      "cortiz",     "Juveniles", "largo",    150, "molestia"),
    ("Tomás Aguirre",     "taguirre",   "Mayores",   "1500m",    150, "solida"),
    ("Valentina Sosa",    "vsosa",      "Menores",   "100m",     150, "irregular"),
    ("Joaquín Medina",    "jmedina",    "Mayores",   "bala",     150, "duerme_poco"),
    ("Martina Cabrera",   "mcabrera",   "Juveniles", "800m",     150, "solida"),
    ("Benjamín Ledesma",  "bledesma",   "Menores",   "60m",      150, "sin_parte"),
    ("Julieta Paz",       "jpaz",       "Mayores",   "jabalina", 150, "solida"),
    ("Santiago Vera",     "svera",      "Juveniles", "200m",     150, "bajon"),
    ("Renata Molina",     "rmolina",    "Menores",   "alto",     150, "irregular"),
    ("Facundo Ríos",      "frios",      "Mayores",   "5000m",    150, "solida"),
]

PRUEBA_DE = {
    "lfernandez": ("100m", 12.60), "mrivas": ("400m", 51.40),
    "cortiz": ("largo", 5.55), "taguirre": ("1500m", 245.0),
    "vsosa": ("100m", 14.10), "jmedina": ("bala", 11.80),
    "mcabrera": ("800m", 138.0), "bledesma": ("60m", 8.40),
    "jpaz": ("jabalina", 38.60), "svera": ("200m", 24.30),
    "rmolina": ("alto", 1.52), "frios": ("5000m", 1010.0),
}


def nombre_prueba(clave: str) -> str:
    """El nombre que se muestra, igual que el que guarda el formulario de alta."""
    from app.services import pruebas
    return pruebas.nombre(clave)


def _es_entorno_demo(db=None) -> None:
    """Valida que el destino sea exclusivamente la base descartable local."""
    settings = get_settings()
    try:
        if db is None:
            parse_and_validate_database_url(settings.database_url)
        else:
            validate_before_write(db, settings.database_url)
    except DatabaseIdentityError as exc:
        raise SystemExit(
            "[ERROR] " + str(exc) + "\n"
            "El seed solo escribe sobre la base descartable de demostración."
        )


def limpiar(db) -> None:
    _es_entorno_demo(db)
    for modelo in (ParteDiaria, Marca, Pago, Asistencia):
        db.query(modelo).delete()
    db.query(User).delete()
    db.commit()
    print("Datos anteriores borrados.")


def crear_usuarios(db) -> dict:
    db.add(User(
        username="profe", email="profe@club.com",
        hashed_password=hash_password("profesor123"),
        full_name="Daniel Valenzuela", role="profesor", fecha_alta=hoy(),
    ))
    creados = {}
    for nombre, usuario, categoria, prueba, cuota, perfil in ATLETAS:
        alta = hoy() - timedelta(days=random.randint(90, 700))
        atleta = User(
            username=usuario,
            email=f"{usuario}@ejemplo.com",
            hashed_password=hash_password(PASSWORD_DEMO),
            full_name=nombre,
            role="atleta",
            fecha_nacimiento=hoy() - timedelta(days=random.randint(3300, 9500)),
            telefono=f"+591 {random.choice([6, 7])}{random.randint(1000000, 9999999)}",
            categoria=categoria,
            prueba_principal=nombre_prueba(prueba),
            fecha_alta=alta,
            contacto_emergencia=f"Familiar — +591 {random.choice([6, 7])}{random.randint(1000000, 9999999)}",
            cuota_mensual=Decimal(cuota),
            cobro_desde=cobranza.primer_dia(max(alta, hoy() - timedelta(days=150))),
        )
        db.add(atleta)
        creados[usuario] = (atleta, perfil)
    db.commit()
    print(f"Creados: 1 profesor y {len(creados)} atletas.")
    return creados


def perfil_dia(perfil: str, i: int, total: int, fecha) -> dict | None:
    """Los valores del parte diario McLean según el perfil del atleta."""
    es_hoy = i == total - 1
    entreno = fecha.weekday() != 6

    if perfil == "sin_parte" and es_hoy:
        return None
    if perfil == "irregular" and random.random() < 0.35:
        return None

    base = {
        "sueno": random.randint(3, 5),
        "fatiga": random.randint(3, 5),
        "dolor": random.randint(3, 5),
        "estres": random.randint(3, 5),
        "animo": random.randint(3, 5),
        "horas": round(random.uniform(7.0, 8.5), 1),
        "entreno": entreno,
        "tipo": random.choice(TIPOS_ENTRENAMIENTO) if entreno else None,
        "minutos": random.randint(45, 80) if entreno else None,
        "rpe": random.randint(4, 7) if entreno else None,
        "molestia": None,
        "sintomas": False,
    }

    if perfil == "duerme_poco":
        base["horas"] = round(random.uniform(5.2, 6.4), 1)
        base["sueno"] = random.randint(2, 3)

    if perfil == "sobrecarga" and entreno:
        if i >= total - 5:
            base["minutos"] = random.randint(85, 110)
            base["rpe"] = random.randint(8, 9)
            base["dolor"] = 2
            base["fatiga"] = 2
        else:
            base["minutos"] = random.randint(40, 55)
            base["rpe"] = random.randint(4, 6)

    if perfil == "molestia" and i >= total - 4:
        base["molestia"] = ([random.choice(["muslos", "tobillos", "rodillas"])], random.randint(5, 7), 2)
        base["dolor"] = 2

    if perfil == "bajon" and i >= total - 3:
        base.update({
            "sueno": 2, "fatiga": 2, "dolor": 1, "estres": 2, "animo": 2,
            "horas": round(random.uniform(5.0, 6.0), 1),
            "sintomas": es_hoy,
        })

    return base


def crear_partes(db, creados: dict) -> None:
    fecha_hoy = hoy()
    total = 0
    for _usuario, (atleta, perfil) in creados.items():
        for i in range(DIAS):
            dia = fecha_hoy - timedelta(days=DIAS - 1 - i)
            datos = perfil_dia(perfil, i, DIAS, dia)
            if datos is None:
                continue
            molestia = datos["molestia"]
            db.add(ParteDiaria(
                atleta_id=atleta.id,
                fecha=dia,
                version_cuestionario="mclean_1_5",
                mclean_sueno=datos["sueno"],
                mclean_fatiga=datos["fatiga"],
                mclean_dolor_muscular=datos["dolor"],
                mclean_estres=datos["estres"],
                mclean_animo=datos["animo"],
                horas_sueno=Decimal(str(datos["horas"])),
                entreno_hoy=datos["entreno"],
                tipo_entrenamiento_diario=datos["tipo"],
                rpe_diario=datos["rpe"],
                duracion_total_min=datos["minutos"],
                hay_molestia=molestia is not None,
                molestia_zona=molestia[0] if molestia else None,
                molestia_dolor=molestia[1] if molestia else None,
                afecta_entrenamiento=molestia[2] if molestia else None,
                sintomas_enfermedad=datos["sintomas"],
                detalle_sintomas="Congestión leve." if datos["sintomas"] else None,
                comentarios=("Día exigente, dormí poco." if datos["sueno"] <= 2 else None),
            ))
            total += 1
    db.commit()
    print(f"Cargados {total} partes diarios.")


def crear_marcas(db, creados: dict) -> None:
    """Marcas espaciadas sobre el período diario reciente."""
    fecha_hoy = hoy()
    total = 0
    for usuario, (atleta, _perfil) in creados.items():
        prueba, referencia = PRUEBA_DE[usuario]
        menor_es_mejor = prueba not in ("largo", "alto", "bala", "jabalina", "disco")
        for i in range(0, DIAS, 7):
            dia = fecha_hoy - timedelta(days=DIAS - 1 - i)
            parte = (db.query(ParteDiaria)
                     .filter(ParteDiaria.atleta_id == atleta.id,
                             ParteDiaria.fecha == dia).first())
            if parte is None:
                continue
            bienestar = sum([
                parte.mclean_sueno, parte.mclean_fatiga,
                parte.mclean_dolor_muscular, parte.mclean_estres, parte.mclean_animo,
            ])
            efecto = (bienestar - 15) / 10 * 1.6
            progreso = i / DIAS * 2.0
            ruido = random.uniform(-0.5, 0.5)
            pct = efecto + progreso + ruido
            valor = referencia * (1 - pct / 100) if menor_es_mejor else referencia * (1 + pct / 100)
            db.add(Marca(
                atleta_id=atleta.id, prueba=prueba,
                fecha=dia,
                valor=Decimal(str(round(valor, 2))),
                viento=Decimal(str(round(random.uniform(-1.5, 1.9), 1)))
                       if prueba in ("100m", "200m", "60m", "largo") else None,
                es_competencia=i % 14 == 0,
                competencia="Torneo Federativo" if i % 14 == 0 else None,
                lugar="Pista municipal",
            ))
            total += 1
    db.commit()
    print(f"Cargadas {total} marcas.")


def crear_asistencias(db, creados: dict) -> None:
    total = 0
    for dias_atras in range(1, 43):
        dia = hoy() - timedelta(days=dias_atras)
        if dia.weekday() not in (0, 2, 4):      # lunes, miércoles y viernes
            continue
        for _usuario, (atleta, perfil) in creados.items():
            if perfil == "irregular" and random.random() < 0.4:
                estado = random.choice(["ausente", "justificado"])
            elif random.random() < 0.12:
                estado = random.choice(["ausente", "justificado"])
            else:
                estado = "presente"
            db.add(Asistencia(atleta_id=atleta.id, fecha=dia, estado=estado))
            total += 1
    db.commit()
    print(f"Cargadas {total} asistencias.")


def crear_pagos(db, creados: dict) -> None:
    """Paga casi todo el mundo, menos tres: así se ve la pantalla de cobranza
    con deudores de uno, dos y tres meses."""
    morosos = {"vsosa": 1, "svera": 2, "rmolina": 3}
    total = 0
    for usuario, (atleta, _perfil) in creados.items():
        meses = cobranza.meses_entre(atleta.cobro_desde, hoy())
        saltear = morosos.get(usuario, 0)
        a_pagar = meses[:-saltear] if saltear else meses
        for mes in a_pagar:
            db.add(Pago(
                atleta_id=atleta.id, periodo=mes,
                fecha_pago=min(mes + timedelta(days=random.randint(1, 8)), hoy()),
                monto=atleta.cuota_mensual,
                metodo=random.choice(["efectivo", "transferencia"]),
            ))
            total += 1
    db.commit()
    print(f"Cargados {total} pagos.")


def main() -> None:
    _es_entorno_demo()
    random.seed(7)      # los mismos datos en cada corrida, para poder comparar
    db = SessionLocal()
    try:
        _es_entorno_demo(db)
        if "--borrar" in sys.argv:
            limpiar(db)
        elif db.query(User).count():
            sys.exit("Ya hay datos cargados. Usá --borrar para empezar de cero.")

        creados = crear_usuarios(db)
        crear_partes(db, creados)
        crear_marcas(db, creados)
        crear_asistencias(db, creados)
        crear_pagos(db, creados)

        print("\nListo. Entrá con:")
        print("  profesor -> usuario «profe», contraseña «profesor123»")
        print(f"  atleta   -> usuario «lfernandez», contraseña «{PASSWORD_DEMO}»")
    finally:
        db.close()


if __name__ == "__main__":
    main()
