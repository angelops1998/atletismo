"""Add daily perceived effort independently of historical sessions."""
from alembic import op
import sqlalchemy as sa

revision = "c6d8e9f102ab"
down_revision = "b395c7281e4a"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("partes_diarios") as batch:
        batch.add_column(sa.Column("rpe_diario", sa.Integer(), nullable=True))
        batch.create_check_constraint("ck_partes_rpe_diario", "rpe_diario IS NULL OR rpe_diario BETWEEN 1 AND 10")


def downgrade():
    raise RuntimeError("Downgrade bloqueado para conservar el RPE diario.")
