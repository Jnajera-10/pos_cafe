"""stock por sabor o tamaño, (antes también vaciaba productos e inventario)

Revision ID: 0007_opciones_vaciado
Revises: 0006_auditoria
Create Date: 2026-12-12 18:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


revision = '0007_opciones_vaciado'
down_revision = '0006_auditoria'
branch_labels = None
depends_on = None


def agregar(tabla, *columnas):
    """Agrega solo las columnas que falten."""
    hay = {c['name'] for c in sa.inspect(op.get_bind()).get_columns(tabla)}
    with op.batch_alter_table(tabla, schema=None) as batch_op:
        for c in columnas:
            if c.name not in hay:
                batch_op.add_column(c)


def upgrade():
    # Columnas que antes creaba la migración del catálogo (ya no existe)
    agregar('adicionales', sa.Column('reemplaza_id', sa.Integer(), nullable=True))
    agregar('receta_items', sa.Column('solo_llevar', sa.Boolean(), server_default=sa.false(), nullable=False))
    agregar('variantes',
            sa.Column('stock', sa.Integer(), server_default='0', nullable=False),
            sa.Column('stock_minimo', sa.Integer(), server_default='0', nullable=False))
    agregar('productos', sa.Column('opcion', sa.String(length=20), server_default='Tamaño', nullable=False))
    agregar('movimientos_producto',
            sa.Column('variante_id', sa.Integer(), nullable=True),
            sa.Column('variante', sa.String(length=40), nullable=True))
    with op.batch_alter_table('venta_detalles', schema=None) as batch_op:
        batch_op.alter_column('producto_id', existing_type=sa.Integer(), nullable=True)
    # El vaciado que hacía esta migración ya se usó y se quitó: aquí solo quedan las columnas.


def downgrade():
    with op.batch_alter_table('movimientos_producto', schema=None) as batch_op:
        batch_op.drop_column('variante')
        batch_op.drop_column('variante_id')
    with op.batch_alter_table('productos', schema=None) as batch_op:
        batch_op.drop_column('opcion')
    with op.batch_alter_table('variantes', schema=None) as batch_op:
        batch_op.drop_column('stock_minimo')
        batch_op.drop_column('stock')
