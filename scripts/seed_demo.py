"""Inicializador idempotente de datos del entorno demo local.

Crea las cuentas de demostración y un conjunto reducido de datos de ejemplo
sobre la base de datos dedicada ``atletismo_demo``. Nunca toca registros ajenos:
solo crea o actualiza registros cuya titularidad es claramente demo.

La titularidad demo se valida de forma estricta: nombre de usuario estable,
email de dominio dedicado ``@atletismo.demo.local`` y rol esperado. Nunca se
asume titularidad solo por el nombre de usuario, y nunca se sobrescribe ni se
elimina una cuenta que no supere esa validación.

Uso:
    python scripts/seed_demo.py                 # crea/actualiza los datos demo
    python scripts/seed_demo.py --borrar-demo   # borra SOLO los datos demo
                                                 (requiere --confirmar-borrar-demo)

No modifica datos ajenos al entorno de demostración.
"""

import sys
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.database import SessionLocal                      # noqa: E402
from app.models.user import User                           # noqa: E402
from app.models.parte_diaria import ParteDiaria            # noqa: E402
from app.models.sesion_entrenamiento import SesionEntrenamiento  # noqa: E402
from app.models.marca import Marca                         # noqa: E402
from app.models.asistencia import Asistencia               # noqa: E402
from app.models.pago import Pago                           # noqa: E402
from app.auth import hash_password, verify_password        # noqa: E402
from app.services import cobranza, pruebas                 # noqa: E402
from app.tiempo import hoy                                 # noqa: E402
from scripts.demo_db_identity import (              # noqa: E402
    DatabaseIdentityError,
    validate_before_write,
)

# --- Titularidad demo (marcador explícito, campo soportado) ---------------
DEMO_EMAIL_DOMAIN = "@atletismo.demo.local"

DEMO_PROFESOR = {
    "username": "demo_profesor",
    "password": "DemoProfe2026!",
    "full_name": "Profesor Demo",
    "role": "profesor",
}

DEMO_ATLETAS = [
    {
        "username": "demo_atleta1",
        "role": "atleta",
        "password": "DemoAtleta2026!",
        "full_name": "Lucía Demo",
        "categoria": "Juveniles",
        "prueba_principal": "100 m llanos",
        "cuota_mensual": Decimal("150.00"),
    },
    {
        "username": "demo_atleta2",
        "role": "atleta",
        "password": "DemoAtleta2026!",
        "full_name": "Mateo Demo",
        "categoria": "Mayores",
        "prueba_principal": "400 m llanos",
        "cuota_mensual": Decimal("150.00"),
    },
    {
        "username": "demo_atleta3",
        "role": "atleta",
        "password": "DemoAtleta2026!",
        "full_name": "Camila Demo",
        "categoria": "Juveniles",
        "prueba_principal": "Salto en largo",
        "cuota_mensual": Decimal("150.00"),
    },
]

DEMO_USERNAMES = {DEMO_PROFESOR["username"]} | {a["username"] for a in DEMO_ATLETAS}
DEMO_ATLETA_USERNAMES = {a["username"] for a in DEMO_ATLETAS}

HOY = hoy()
AYER = HOY - timedelta(days=1)
ALTA_DEMO = HOY - timedelta(days=28)
MES_ACTUAL = cobranza.primer_dia(HOY)


def _email_de(username: str) -> str:
    """Email de dominio dedicado: el marcador de titularidad demo."""
    return f"{username}{DEMO_EMAIL_DOMAIN}"


def _es_demo_owned(usuario: User, data: dict) -> bool:
    """Verifica que ``usuario`` sea exactamente la cuenta demo esperada.

    La titularidad exige coincidencia simultánea de username, email (dominio
    dedicado) y rol. Una coincidencia solo por username no basta.
    """
    email = (usuario.email or "").lower()
    return (
        usuario.username == data["username"]
        and email == _email_de(data["username"]).lower()
        and usuario.role == data["role"]
    )


def _es_entorno_demo(db) -> None:
    """Valida que la base de destino sea la dedicada al demo.

    Usa la validación unificada de ``scripts/demo_db_identity.py``:
    parseo estructural de la URL (no substrings) y verificación de la identidad
    del servidor realmente conectado. Rechaza cualquier base que no sea
    atletismo_demo en localhost.
    """
    from app.config import get_settings

    settings = get_settings()
    try:
        validate_before_write(db, settings.database_url)
    except DatabaseIdentityError as exc:
        # Mensaje sanitizado: nunca incluir la URL completa (puede tener credenciales).
        raise SystemExit(
            "[ERROR] " + str(exc) + "\n"
            "El initializer solo escribe sobre la base de demostración."
        )


def _ids_atletas_demo(db) -> list[int]:
    """IDs de atletas demo, identificados por email dominio dedicado + username
    estable + rol atleta (titularidad estricta)."""
    usernames = list(DEMO_ATLETA_USERNAMES)
    return [
        u.id for u in db.query(User)
        .filter(User.email.like(f"%{DEMO_EMAIL_DOMAIN}"))
        .filter(User.username.in_(usernames))
        .filter(User.role == "atleta")
        .all()
    ]


def _ensure_user(db, data: dict) -> User:
    """Crea o actualiza una cuenta demo de forma segura.

    - Si el username ya existe y NO es una cuenta demo verificada (username +
      email dominio dedicado + rol), se detiene la inicialización para no
      sobrescribir una cuenta ajena.
    - Si el username existe y es demo, se actualizan solo sus propios campos.
    - Si no existe, se crea.
    La contraseña solo se rehashea si la almacenada no verifica contra la
    contraseña demo esperada (idempotencia: no se modifica el registro
    innecesariamente en cada corrida).
    """
    usuario = db.query(User).filter(User.username == data["username"]).first()
    es_nuevo = usuario is None
    if es_nuevo:
        usuario = User(username=data["username"], role=data["role"])
        db.add(usuario)
    else:
        if not _es_demo_owned(usuario, data):
            raise SystemExit(
                f"[ERROR] El usuario '{data['username']}' ya existe pero no es una "
                "cuenta de demostración (email o rol no coinciden). No se "
                "sobreescribirá una cuenta ajena.\n"
                "El initializer solo crea o actualiza cuentas verificadas como demo."
            )

    # Titularidad verificada: actualizar solo campos de esta cuenta demo.
    usuario.email = _email_de(data["username"])
    usuario.full_name = data["full_name"]
    usuario.role = data["role"]
    usuario.is_active = True
    usuario.debe_cambiar_password = False
    # Rehashear solo si la contraseña almacenada no verifica (evita modificar
    # el registro en cada corrida idempotente).
    try:
        password_is_valid = verify_password(
            data["password"], usuario.hashed_password or ""
        )
    except (TypeError, ValueError):
        # New User rows have no hash until this initializer sets one; bcrypt
        # raises ValueError for an empty or malformed hash instead of returning
        # False. Treat that state as needing the demo password hash.
        password_is_valid = False
    if not password_is_valid:
        usuario.hashed_password = hash_password(data["password"])
    if es_nuevo:
        usuario.fecha_alta = HOY

    if data["role"] == "atleta":
        usuario.fecha_alta = min(usuario.fecha_alta or ALTA_DEMO, ALTA_DEMO)
        usuario.fecha_nacimiento = HOY - timedelta(days=365 * 17)
        usuario.documento = "12345678"
        usuario.telefono = "+591 70000000"
        usuario.categoria = data["categoria"]
        usuario.prueba_principal = data["prueba_principal"]
        usuario.contacto_emergencia = "Familiar Demo — +591 70000001"
        usuario.observaciones_medicas = "Cuenta de demostración del entorno local."
        usuario.cuota_mensual = data["cuota_mensual"]
        usuario.cobro_desde = MES_ACTUAL

    return usuario


def _borrar_datos_demo(db, atleta_ids: list[int], borrar_usuarios: bool = False) -> None:
    """Borra SOLO registros pertenecientes a atletas demo (titularidad explícita).

    Nunca borra registros ajenos. ParteDiaria borra sus sesiones en cascada a
    nivel de base de datos (ondelete=CASCADE).
    """
    if not atleta_ids:
        return
    for modelo in (ParteDiaria, Marca, Pago, Asistencia):
        db.query(modelo).filter(
            modelo.atleta_id.in_(atleta_ids)
        ).delete(synchronize_session=False)
    if borrar_usuarios:
        for uid in atleta_ids:
            u = db.query(User).get(uid)
            if u is not None and u.username in DEMO_ATLETA_USERNAMES:
                db.delete(u)
        profesor = db.query(User).filter(
            User.username == DEMO_PROFESOR["username"],
        ).first()
        if profesor is not None and _es_demo_owned(profesor, DEMO_PROFESOR):
            db.delete(profesor)


def _crear_partes_diarios(db, atletas: dict) -> None:
    """Registros diarios McLean recientes que cubren los escenarios de demo.

    1. demo_atleta1: parte McLean completo, entrenó + molestia en rodillas (y
       registro previo con sesiones históricas conservadas).
    2. demo_atleta2: parte McLean sin entrenamiento (descanso, 0 UA) + serie previa.
    3. demo_atleta3: SIN parte hoy (pendiente); reportó síntomas ayer.
    """
    a1 = atletas["demo_atleta1"]
    a2 = atletas["demo_atleta2"]
    a3 = atletas["demo_atleta3"]

    # Serie previa para demo_atleta1 y registro histórico conservado.
    p1_prev = ParteDiaria(
        atleta_id=a1.id, fecha=HOY - timedelta(days=3),
        version_cuestionario="mclean_1_5",
        mclean_sueno=4, mclean_fatiga=4, mclean_dolor_muscular=4, mclean_estres=4, mclean_animo=5,
        horas_sueno=Decimal("8.0"),
        hay_molestia=False, sintomas_enfermedad=False,
        entreno_hoy=True, tipo_entrenamiento_diario="aerobico",
        rpe_diario=5, duracion_total_min=50,
    )
    db.add(p1_prev)
    db.flush()
    db.add_all([
        SesionEntrenamiento(
            parte_diaria_id=p1_prev.id, orden=1,
            tipo_entrenamiento="velocidad_sprint", duracion_min=45, rpe=7,
            carga_sesion=45 * 7, comentarios_entrenamiento="Series de 60 m.",
        ),
        SesionEntrenamiento(
            parte_diaria_id=p1_prev.id, orden=2,
            tipo_entrenamiento="fuerza", duracion_min=60, rpe=6,
            carga_sesion=60 * 6, comentarios_entrenamiento="Tren inferior.",
        ),
    ])

    # 1. Parte McLean completo hoy, entrenó y reportó molestia.
    db.add(ParteDiaria(
        atleta_id=a1.id, fecha=HOY,
        version_cuestionario="mclean_1_5",
        mclean_sueno=4, mclean_fatiga=3, mclean_dolor_muscular=3, mclean_estres=4, mclean_animo=4,
        horas_sueno=Decimal("7.5"),
        hay_molestia=True, molestia_zona=["rodillas"], molestia_zona_otra=None,
        molestia_dolor=6, afecta_entrenamiento=2,
        sintomas_enfermedad=False, detalle_sintomas=None,
        comentarios="Sesión de velocidad y fuerza. Rodillas cargadas al final.",
        entreno_hoy=True, tipo_entrenamiento_diario="velocidad",
        rpe_diario=7, duracion_total_min=65,
    ))

    # 2. Parte McLean previo y descanso hoy (0 UA).
    db.add(ParteDiaria(
        atleta_id=a2.id, fecha=AYER,
        version_cuestionario="mclean_1_5",
        mclean_sueno=4, mclean_fatiga=4, mclean_dolor_muscular=4, mclean_estres=4, mclean_animo=4,
        horas_sueno=Decimal("7.5"),
        hay_molestia=False, sintomas_enfermedad=False,
        entreno_hoy=True, tipo_entrenamiento_diario="fuerza",
        rpe_diario=6, duracion_total_min=45,
    ))
    db.add(ParteDiaria(
        atleta_id=a2.id, fecha=HOY,
        version_cuestionario="mclean_1_5",
        mclean_sueno=5, mclean_fatiga=4, mclean_dolor_muscular=5, mclean_estres=4, mclean_animo=5,
        horas_sueno=Decimal("8.0"),
        hay_molestia=False, molestia_zona=None, molestia_zona_otra=None,
        molestia_dolor=None, afecta_entrenamiento=None,
        sintomas_enfermedad=False, detalle_sintomas=None,
        comentarios="Día de descanso, no entrené.",
        entreno_hoy=False,
    ))

    # 3. Sin parte hoy (falta de reporte). Ayer sí reportó síntomas.
    db.add(ParteDiaria(
        atleta_id=a3.id, fecha=AYER,
        version_cuestionario="mclean_1_5",
        mclean_sueno=2, mclean_fatiga=2, mclean_dolor_muscular=3, mclean_estres=3, mclean_animo=2,
        horas_sueno=Decimal("5.5"),
        hay_molestia=False, molestia_zona=None, molestia_zona_otra=None,
        molestia_dolor=None, afecta_entrenamiento=None,
        sintomas_enfermedad=True, detalle_sintomas="Fiebre y tos leve.",
        comentarios="No entrené por malestar.",
        entreno_hoy=False,
    ))

    # Fechas repartidas en períodos anteriores, con huecos consecutivos.
    for atleta in atletas.values():
        for dias_atras in (5, 8, 11, 15, 19, 23):
            db.add(ParteDiaria(
                atleta_id=atleta.id, fecha=HOY - timedelta(days=dias_atras),
                version_cuestionario="mclean_1_5",
                mclean_sueno=4, mclean_fatiga=4, mclean_dolor_muscular=4,
                mclean_estres=4, mclean_animo=4,
                horas_sueno=Decimal("8.0"), hay_molestia=False,
                sintomas_enfermedad=False, entreno_hoy=False,
            ))


def _crear_marcas(db, atletas: dict) -> None:
    """Unas marcas recientes por atleta (fechas pasadas, nunca futuras)."""
    plan = {
        "demo_atleta1": [("100m", Decimal("12.60"), HOY - timedelta(days=10))],
        "demo_atleta2": [("400m", Decimal("51.40"), HOY - timedelta(days=12))],
        "demo_atleta3": [("largo", Decimal("5.55"), HOY - timedelta(days=14))],
    }
    total = 0
    for username, items in plan.items():
        atleta = atletas[username]
        for prueba, valor, fecha in items:
            if not pruebas.existe(prueba):
                continue
            db.add(Marca(
                atleta_id=atleta.id, prueba=prueba, fecha=fecha,
                valor=valor, viento=None,
                es_competencia=False, competencia=None,
                lugar="Pista municipal", nota="Demo",
            ))
            total += 1
    print(f"Marcas creadas/actualizadas: {total}.")


def _crear_asistencias(db, atletas: dict) -> None:
    """Asistencias de los últimos días de entrenamiento (lun/mié/vié)."""
    total = 0
    for dias_atras in range(1, 11):
        dia = HOY - timedelta(days=dias_atras)
        if dia.weekday() not in (0, 2, 4):  # lunes, miércoles, viernes
            continue
        for atleta in atletas.values():
            db.add(Asistencia(atleta_id=atleta.id, fecha=dia, estado="presente"))
            total += 1
    print(f"Asistencias creadas/actualizadas: {total}.")


def _crear_pagos(db, atletas: dict) -> None:
    """Pagos del mes en curso.

    demo_atleta1 y demo_atleta3 al día; demo_atleta2 debe el mes en curso, para
    mostrar una deuda pendiente en el estado de cuenta.
    """
    pagados = {"demo_atleta1", "demo_atleta3"}
    total = 0
    for username, atleta in atletas.items():
        if username in pagados:
            db.add(Pago(
                atleta_id=atleta.id, periodo=MES_ACTUAL,
                fecha_pago=min(MES_ACTUAL + timedelta(days=5), HOY),
                monto=atleta.cuota_mensual, metodo="transferencia", nota="Demo",
            ))
            total += 1
    print(f"Pagos creados/actualizados: {total}.")


def main() -> None:
    borrar = "--borrar-demo" in sys.argv
    confirmar = "--confirmar-borrar-demo" in sys.argv

    if borrar and not confirmar:
        raise SystemExit(
            "El borrado de datos demo requiere --confirmar-borrar-demo.\n"
            "Uso: python scripts/seed_demo.py --borrar-demo --confirmar-borrar-demo"
        )

    db = SessionLocal()
    try:
        _es_entorno_demo(db)

        if borrar:
            atleta_ids = _ids_atletas_demo(db)
            _borrar_datos_demo(db, atleta_ids, borrar_usuarios=True)
            db.commit()
            print("Datos de demostración borrados (solo registros titularidad demo).")
            return

        # Cuentas de demostración (idempotente: crea o actualiza solo cuentas demo).
        _ensure_user(db, DEMO_PROFESOR)
        atletas = {a["username"]: _ensure_user(db, a) for a in DEMO_ATLETAS}
        db.flush()

        # Registros relacionados de demo: se reinician a un estado conocido.
        atleta_ids = [a.id for a in atletas.values()]
        _borrar_datos_demo(db, atleta_ids, borrar_usuarios=False)

        _crear_partes_diarios(db, atletas)
        _crear_marcas(db, atletas)
        _crear_asistencias(db, atletas)
        _crear_pagos(db, atletas)
        db.commit()

        print("\nDatos de demostración listos (base atletismo_demo, solo registros demo).")
        print("Cuentas de demostración (sin cambio de contraseña forzado):")
        print(f"  Profesor: {DEMO_PROFESOR['username']} (rol profesor)")
        for a in DEMO_ATLETAS:
            print(f"  Atleta:   {a['username']} (rol atleta)")
    finally:
        db.close()


if __name__ == "__main__":
    main()
