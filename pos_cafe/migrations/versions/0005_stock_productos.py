"""stock propio de los productos

Revision ID: 0005_stock_productos
Revises: 0004_objetivos
Create Date: 2026-12-12 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0005_stock_productos'
down_revision = '0004_objetivos'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('productos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('controla_stock', sa.Boolean(), server_default=sa.false(), nullable=False))
        batch_op.add_column(sa.Column('stock', sa.Integer(), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('stock_minimo', sa.Integer(), server_default='0', nullable=False))
    op.create_table('movimientos_producto',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('producto_id', sa.Integer(), nullable=False),
        sa.Column('tipo', sa.String(length=20), nullable=True),
        sa.Column('cantidad', sa.Integer(), nullable=True),
        sa.Column('stock_resultante', sa.Integer(), nullable=True),
        sa.Column('nota', sa.String(length=150), nullable=True),
        sa.Column('venta_id', sa.Integer(), nullable=True),
        sa.Column('usuario_id', sa.Integer(), nullable=True),
        sa.Column('fecha', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['producto_id'], ['productos.id'], ),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], ),
        sa.ForeignKeyConstraint(['venta_id'], ['ventas.id'], ),
        sa.PrimaryKeyConstraint('id')
    )


def downgrade():
    op.drop_table('movimientos_producto')
    with op.batch_alter_table('productos', schema=None) as batch_op:
        batch_op.drop_column('stock_minimo')
        batch_op.drop_column('stock')
        batch_op.drop_column('controla_stock')
