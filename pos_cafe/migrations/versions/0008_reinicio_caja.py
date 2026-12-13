"""reinicio de la caja y de las ventas de prueba (una sola vez)

Revision ID: 0008_reinicio_caja
Revises: 0007_opciones_vaciado
Create Date: 2026-12-12 23:00:00.000000

"""
from alembic import op


revision = '0008_reinicio_caja'
down_revision = '0007_opciones_vaciado'
branch_labels = None
depends_on = None


def upgrade():
    # BORRADO (no se puede deshacer): aperturas y cierres de caja, sus movimientos, las ventas y los pedidos.
    # No toca productos, stock, insumos, usuarios, objetivos ni auditoría.
    op.execute('UPDATE movimientos_inventario SET venta_id = NULL')
    op.execute('UPDATE movimientos_producto SET venta_id = NULL')
    tablas = ('pagos_venta', 'venta_detalles', 'pedidos_suspendidos', 'ventas', 'movimientos_caja', 'caja_sesiones')
    for tabla in tablas:
        op.execute('DELETE FROM ' + tabla)
    # Los tickets vuelven a empezar en 1 (SQLite lo hace solo; PostgreSQL necesita reiniciar el contador)
    if op.get_bind().dialect.name == 'postgresql':
        for tabla in tablas:
            op.execute("SELECT setval(pg_get_serial_sequence('%s', 'id'), 1, false)" % tabla)


def downgrade():
    pass  # lo borrado no vuelve
