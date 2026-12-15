"""combos: tablas nuevas (no modifica nada existente)

Revision ID: 0011_combos
Revises: 0010_sin_preparacion
Create Date: 2026-12-15 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = '0011_combos'
down_revision = '0010_sin_preparacion'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('combos',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('nombre', sa.String(100), nullable=False),
        sa.Column('precio', sa.Integer(), nullable=False),
        sa.Column('emoji', sa.String(10)),
        sa.Column('activo', sa.Boolean(), nullable=False, server_default=sa.true()))
    op.create_table('combo_items',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('combo_id', sa.Integer(), sa.ForeignKey('combos.id'), nullable=False),
        sa.Column('producto_id', sa.Integer(), sa.ForeignKey('productos.id'), nullable=False),
        sa.Column('variante_id', sa.Integer(), sa.ForeignKey('variantes.id')),
        sa.Column('cantidad', sa.Integer(), nullable=False, server_default='1'))


def downgrade():
    op.drop_table('combo_items')
    op.drop_table('combos')
