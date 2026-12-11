"""usuarios, roles y objetivos de ventas

Revision ID: 0004_objetivos
Revises: 0003_imagenes
Create Date: 2026-12-11 20:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0004_objetivos'
down_revision = '0003_imagenes'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('objetivos',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('periodo', sa.String(length=10), nullable=False),
        sa.Column('usuario_id', sa.Integer(), nullable=True),
        sa.Column('monto', sa.Integer(), nullable=False),
        sa.Column('activo', sa.Boolean(), nullable=False),
        sa.Column('creado_por_id', sa.Integer(), nullable=True),
        sa.Column('creado_en', sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(['creado_por_id'], ['usuarios.id'], ),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    op.create_table('objetivos_historial',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('objetivo_id', sa.Integer(), nullable=False),
        sa.Column('fecha', sa.DateTime(), nullable=False),
        sa.Column('usuario_id', sa.Integer(), nullable=True),
        sa.Column('accion', sa.String(length=20), nullable=False),
        sa.Column('monto_anterior', sa.Integer(), nullable=True),
        sa.Column('monto_nuevo', sa.Integer(), nullable=False),
        sa.Column('activo_nuevo', sa.Boolean(), nullable=False),
        sa.Column('nota', sa.String(length=150), nullable=True),
        sa.ForeignKeyConstraint(['objetivo_id'], ['objetivos.id'], ),
        sa.ForeignKeyConstraint(['usuario_id'], ['usuarios.id'], ),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('ventas', schema=None) as batch_op:
        batch_op.add_column(sa.Column('token', sa.String(length=40), nullable=True))
        batch_op.create_index(batch_op.f('ix_ventas_token'), ['token'], unique=True)
        batch_op.create_index('ix_ventas_usuario_fecha', ['usuario_id', 'fecha'], unique=False)

    # El rol "Cajero" pasa a llamarse "Recepcionista" (mismos permisos, ahora limitados a sus propias ventas)
    op.execute("UPDATE usuarios SET rol = 'Recepcionista' WHERE rol = 'Cajero'")


def downgrade():
    op.execute("UPDATE usuarios SET rol = 'Cajero' WHERE rol = 'Recepcionista'")
    with op.batch_alter_table('ventas', schema=None) as batch_op:
        batch_op.drop_index('ix_ventas_usuario_fecha')
        batch_op.drop_index(batch_op.f('ix_ventas_token'))
        batch_op.drop_column('token')
    op.drop_table('objetivos_historial')
    op.drop_table('objetivos')
