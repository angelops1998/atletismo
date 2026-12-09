from sqlalchemy import (Column, Integer, String, Boolean, Date, DateTime, Text,
                        Numeric, ForeignKey, UniqueConstraint, Index)
from sqlalchemy.sql import func
from ..database import Base


class ParteSemanal(Base):
    """Archivo histórico semanal (tabla ``partes_semanales``), aislado de todo flujo operativo.

    Reemplazado operativamente por el seguimiento diario (``ParteDiaria`` /
    ``partes_diarios``). Se conservan íntegramente filas, IDs, fechas (lunes de
    semana), campos exclusivos (nutrición, hidratación, suplementos, peso),
    escalas originales (1–5) y relaciones para preservar el historial y la
    integridad del esquema Alembic. No debe consultarse ni escribirse desde
    rutas o servicios operativos diarios.
    """
    __tablename__ = "partes_semanales"
    __table_args__ = (
        UniqueConstraint("atleta_id", "semana", name="uq_parte_atleta_semana"),
        Index("ix_partes_semana", "semana"),
    )

    id = Column(Integer, primary_key=True)
    atleta_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"),
                       index=True, nullable=False)
    # Lunes de la semana que describe el parte.
    semana = Column(Date, nullable=False)

    # --- Bienestar (1 = muy mal … 5 = muy bien) ---
    sueno_calidad = Column(Integer, nullable=False)     # ¿Cómo dormiste?
    # Nivel de energía. Ya no se pregunta (se reemplazó por el RPE) y no suma al
    # bienestar; queda para conservar lo que los atletas cargaron antes.
    fatiga = Column(Integer, nullable=True)
    dolor_muscular = Column(Integer, nullable=False)    # 5 = sin dolor
    estres = Column(Integer, nullable=False)            # 5 = tranquilo
    animo = Column(Integer, nullable=False)             # Ánimo general

    # --- Sueño ---
    horas_sueno = Column(Numeric(3, 1), nullable=True)  # promedio por noche

    # --- Alimentación ---
    comidas_dia = Column(Integer, nullable=True)
    alimentacion_calidad = Column(Integer, nullable=True)   # 1–5 contra el plan
    hidratacion_litros = Column(Numeric(3, 1), nullable=True)
    # Entrenar en ayunas es de los motivos más frecuentes de bajón en el
    # entrenamiento de la tarde, y el atleta no lo relaciona solo.
    come_antes_entrenar = Column(Boolean, nullable=True)
    suplementos = Column(String(200), nullable=True)

    # --- Cuerpo ---
    peso_kg = Column(Numeric(5, 2), nullable=True)

    # --- Carga de entrenamiento ---
    sesiones = Column(Integer, nullable=True)
    minutos_totales = Column(Integer, nullable=True)
    # Esfuerzo percibido 1–10 (RPE, escala de Borg modificada) histórico semanal.
    rpe = Column(Integer, nullable=True)

    # --- Molestias / lesiones ---
    molestias = Column(Boolean, nullable=False, default=False, server_default="false")
    molestia_zona = Column(String(80), nullable=True)
    molestia_dolor = Column(Integer, nullable=True)     # 0–10

    comentarios = Column(Text, nullable=True)

    enviado = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    actualizado = Column(DateTime(timezone=True), onupdate=func.now(), nullable=True)
