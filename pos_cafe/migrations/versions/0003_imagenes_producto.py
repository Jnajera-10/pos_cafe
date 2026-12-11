"""fotos de productos

Revision ID: 0003_imagenes
Revises: 0002_inventario
Create Date: 2026-12-11 18:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0003_imagenes'
down_revision = '0002_inventario'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('producto_imagenes',
        sa.Column('producto_id', sa.Integer(), nullable=False),
        sa.Column('datos', sa.LargeBinary(), nullable=False),
        sa.ForeignKeyConstraint(['producto_id'], ['productos.id'], ),
        sa.PrimaryKeyConstraint('producto_id')
    )
    with op.batch_alter_table('productos', schema=None) as batch_op:
        batch_op.add_column(sa.Column('imagen_v', sa.Integer(), nullable=True))


def downgrade():
    with op.batch_alter_table('productos', schema=None) as batch_op:
        batch_op.drop_column('imagen_v')
    op.drop_table('producto_imagenes')
