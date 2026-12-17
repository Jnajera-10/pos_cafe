"""combos: fecha y hora de vencimiento (columna opcional; los combos existentes no vencen)

Revision ID: 0012_combo_vence
Revises: 0011_combos
"""
from alembic import op
import sqlalchemy as sa


revision = '0012_combo_vence'
down_revision = '0011_combos'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('combos', sa.Column('vence', sa.DateTime(), nullable=True))


def downgrade():
    with op.batch_alter_table('combos') as tabla:
        tabla.drop_column('vence')
