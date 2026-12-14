"""sin preparación: los pedidos que quedaron en cola pasan a «Entregado» (no borra nada)

Revision ID: 0010_sin_preparacion
Revises: 0009_carga_bebidas
Create Date: 2026-12-14 12:00:00.000000

"""
from alembic import op


revision = '0010_sin_preparacion'
down_revision = '0009_carga_bebidas'
branch_labels = None
depends_on = None


def upgrade():
    op.execute("UPDATE ventas SET estado = 'Entregado', entregado_en = COALESCE(entregado_en, fecha) "
               "WHERE estado IN ('Pendiente', 'En preparación', 'Listo')")


def downgrade():
    pass
