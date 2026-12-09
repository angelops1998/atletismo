"""Cuántas consultas hace cada pantalla del profesor.

El panel, el padrón, la cobranza y las estadísticas muestran una fila por atleta.
Armadas de a una, cada fila iba a buscar sus propios datos y el costo de la
pantalla crecía con el club: con sesenta atletas, abrir el padrón eran 242
consultas. El profesor abre estas pantallas desde la pista, con el celular y a
veces con mala señal, así que no puede depender de cuánta gente haya.

Estos tests no miden tiempo —eso varía con la máquina— sino que el número de
consultas NO crezca con el padrón, que es la propiedad que se rompió antes.
"""
from datetime import timedelta
from decimal import Decimal

import pytest

from app.models.parte_diaria import ParteDiaria
from app.models.user import User
from app.auth import hash_password
from app.tiempo import hoy
from conftest import crear_usuario, entrar

PANTALLAS = ["/panel", "/atletas", "/pagos", "/estadisticas"]


def poblar(db, cuantos: int, desde: int = 0) -> None:
    """`cuantos` atletas con cuota, deuda y partes diarios McLean recientes."""
    clave = hash_password("x")
    fecha_base = hoy()
    atletas = [User(username=f"a{i}", full_name=f"Atleta {i:03d}", role="atleta",
                    hashed_password=clave, cuota_mensual=Decimal(150),
                    fecha_alta=fecha_base - timedelta(days=30),
                    cobro_desde=fecha_base.replace(day=1))
               for i in range(desde, desde + cuantos)]
    db.add_all(atletas)
    db.flush()
    db.add_all([ParteDiaria(
        atleta_id=a.id,
        fecha=fecha_base - timedelta(days=atras),
        version_cuestionario="mclean_1_5",
        mclean_sueno=4,
        mclean_fatiga=4,
        mclean_dolor_muscular=4,
        mclean_estres=4,
        mclean_animo=4,
        horas_sueno=Decimal("7.5"),
        entreno_hoy=True,
        tipo_entrenamiento_diario="aerobico",
        rpe_diario=6,
        duracion_total_min=50,
    ) for a in atletas for atras in range(7)])
    db.commit()


@pytest.fixture
def profe(db):
    return crear_usuario(db, username="profe", role="profesor")


@pytest.mark.parametrize("ruta", PANTALLAS)
def test_el_costo_no_crece_con_el_padron(client, db, profe, contar_consultas, ruta):
    entrar(client, profe)

    poblar(db, 5)
    with contar_consultas() as pocos:
        assert client.get(ruta).status_code == 200

    poblar(db, 25, desde=5)             # 30 atletas en total
    with contar_consultas() as muchos:
        assert client.get(ruta).status_code == 200

    assert muchos.total == pocos.total, (
        f"{ruta} hizo {pocos.total} consultas con 5 atletas y {muchos.total} con 30: "
        "la pantalla volvió a consultar de a un atleta por vez")


@pytest.mark.parametrize("ruta", PANTALLAS)
def test_ninguna_pantalla_pasa_de_un_puñado_de_consultas(client, db, profe,
                                                          contar_consultas, ruta):
    """Un techo absoluto, además del crecimiento: sirve para notar si alguien
    agrega una consulta suelta en un bucle nuevo."""
    entrar(client, profe)
    poblar(db, 30)
    with contar_consultas() as cuenta:
        client.get(ruta)
    assert cuenta.total <= 20, f"{ruta} hizo {cuenta.total} consultas"


class TestLosLotesDevuelvenLoMismo:
    """Las consultas por lote coinciden con las individuales y evitan viajes innecesarios."""

    def test_sin_ids_no_consulta_nada(self, db, contar_consultas):
        from app.services import cobranza
        with contar_consultas() as cuenta:
            assert cobranza.pagados_de(db, []) == {}
        assert cuenta.total == 0

    def test_estados_de_coincide_con_estado_cuenta(self, db):
        from datetime import date
        from app.models.pago import Pago
        from app.services import cobranza
        uno = crear_usuario(db, username="uno", cuota_mensual=Decimal(150),
                            cobro_desde=date(2026, 1, 1))
        otro = crear_usuario(db, username="otro", cuota_mensual=Decimal(200),
                             cobro_desde=date(2026, 2, 1))
        sin_cuota = crear_usuario(db, username="sincuota")
        db.add(Pago(atleta_id=uno.id, periodo=date(2026, 2, 1),
                    fecha_pago=date(2026, 2, 3), monto=Decimal(150)))
        db.commit()

        hasta = date(2026, 4, 15)
        lote = cobranza.estados_de(db, [uno, otro, sin_cuota], hasta)
        for atleta in (uno, otro, sin_cuota):
            assert lote[atleta.id] == cobranza.estado_cuenta(db, atleta, hasta)
