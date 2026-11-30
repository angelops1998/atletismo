"""Añadir duración total diaria sin convertir mediciones históricas."""
from alembic import op
import sqlalchemy as sa

revision = 'd7e9f103bc24'
down_revision = 'c6d8e9f102ab'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('partes_diarios') as batch:
        batch.add_column(sa.Column('duracion_total_min', sa.Integer(), nullable=True))
        batch.create_check_constraint('ck_partes_duracion_total_min',
                                      'duracion_total_min IS NULL OR duracion_total_min BETWEEN 1 AND 1440')


def downgrade():
    raise RuntimeError('Downgrade bloqueado para conservar las duraciones totales diarias.')
