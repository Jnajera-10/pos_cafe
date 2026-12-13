"""auditoria: registro de quien hizo que y cuando

Revision ID: 0006_auditoria
Revises: 0005_stock_productos
Create Date: 2026-12-12 15:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = '0006_auditoria'
down_revision = '0005_stock_productos'
branch_labels = None
depends_on = None


def upgrade():
    # Sin llave foranea al usuario a proposito: el rastro debe sobrevivir si la cuenta se elimina.
    op.create_table('auditoria',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('fecha', sa.DateTime(), nullable=False),
        sa.Column('usuario_id', sa.Integer(), nullable=True),
        sa.Column('usuario_nombre', sa.String(length=80), nullable=True),
        sa.Column('usuario_rol', sa.String(length=20), nullable=True),
        sa.Column('modulo', sa.String(length=30), nullable=False),
        sa.Column('accion', sa.String(length=60), nullable=False),
        sa.Column('detalle', sa.String(length=255), nullable=True),
        sa.Column('ip', sa.String(length=45), nullable=True),
        sa.PrimaryKeyConstraint('id')
    )
    with op.batch_alter_table('auditoria', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_auditoria_fecha'), ['fecha'], unique=False)
        batch_op.create_index(batch_op.f('ix_auditoria_usuario_id'), ['usuario_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_auditoria_modulo'), ['modulo'], unique=False)


def downgrade():
    op.drop_table('auditoria')
