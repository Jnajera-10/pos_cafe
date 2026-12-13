"""stock por sabor o tamaño, y vaciado de productos e inventario (una sola vez)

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

    # VACIADO (no se puede deshacer). Las ventas, la caja, los usuarios y las categorías se conservan:
    # cada venta guarda el nombre y el precio de lo que se vendió.
    op.execute('UPDATE venta_detalles SET producto_id = NULL')
    op.execute('UPDATE adicionales SET insumo_id = NULL, reemplaza_id = NULL, insumo_cantidad = 0')
    for tabla in ('pedidos_suspendidos', 'movimientos_producto', 'movimientos_inventario', 'receta_items',
                  'variantes', 'producto_imagenes', 'productos', 'insumos'):
        op.execute('DELETE FROM ' + tabla)


def downgrade():
    # Lo borrado no vuelve; solo se quitan las columnas nuevas.
    with op.batch_alter_table('movimientos_producto', schema=None) as batch_op:
        batch_op.drop_column('variante')
        batch_op.drop_column('variante_id')
    with op.batch_alter_table('productos', schema=None) as batch_op:
        batch_op.drop_column('opcion')
    with op.batch_alter_table('variantes', schema=None) as batch_op:
        batch_op.drop_column('stock_minimo')
        batch_op.drop_column('stock')
