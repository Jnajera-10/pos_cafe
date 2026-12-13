"""carga de las bebidas contadas, sin precio y ocultas en la venta (una sola vez)

Revision ID: 0009_carga_bebidas
Revises: 0008_reinicio_caja
Create Date: 2026-12-12 23:45:00.000000

"""
from datetime import datetime, timedelta, timezone

from alembic import op
import sqlalchemy as sa


revision = '0009_carga_bebidas'
down_revision = '0008_reinicio_caja'
branch_labels = None
depends_on = None

MINIMO = 5
# (producto, [(sabor o None, unidades)])
BEBIDAS = [
    ('Gatorade', [('Tropical', 30), ('Blue Ice', 6), ('Mandarina', 6), ('Maracuyá', 5)]),
    ('Agua 600 ml', [(None, 60)]),
    ('Agua Cristal 1L', [(None, 9)]),
]


def upgrade():
    con = op.get_bind()

    def sql(texto, **datos):
        return con.execute(sa.text(texto), datos)

    # Solo en una base que ya se usa; una instalación nueva o de pruebas arranca vacía
    if not sql('SELECT COUNT(*) FROM usuarios').scalar():
        return
    cat = sql("SELECT id FROM categorias WHERE slug = 'bebidas' OR lower(nombre) = 'bebidas' ORDER BY id").scalar()
    if cat is None:
        sql("INSERT INTO categorias (slug, nombre, orden) VALUES ('bebidas', 'Bebidas', 1)")
        cat = sql("SELECT id FROM categorias WHERE slug = 'bebidas'").scalar()
    ahora = datetime.now(timezone(timedelta(hours=-5))).replace(tzinfo=None)

    for nombre, opciones in BEBIDAS:
        if sql('SELECT COUNT(*) FROM productos WHERE lower(nombre) = :n', n=nombre.lower()).scalar():
            continue  # ya lo registraron a mano: no se duplica
        sql('INSERT INTO productos (nombre, precio, emoji, activo, categoria_id, controla_stock, stock, stock_minimo, opcion) '
            'VALUES (:n, 0, :e, :no, :c, :si, :s, :m, :o)',
            n=nombre, e='🥤', no=False, c=cat, si=True, s=sum(u for _, u in opciones), m=MINIMO,
            o='Sabor' if opciones[0][0] else 'Tamaño')
        pid = sql('SELECT id FROM productos WHERE nombre = :n', n=nombre).scalar()
        for orden, (sabor, unidades) in enumerate(opciones):
            vid = None
            if sabor:
                sql('INSERT INTO variantes (producto_id, nombre, extra, factor, orden, stock, stock_minimo) '
                    'VALUES (:p, :n, 0, 1, :i, :s, :m)', p=pid, n=sabor, i=orden, s=unidades, m=MINIMO)
                vid = sql('SELECT id FROM variantes WHERE producto_id = :p AND nombre = :n', p=pid, n=sabor).scalar()
            sql('INSERT INTO movimientos_producto (producto_id, tipo, cantidad, stock_resultante, variante_id, variante, nota, fecha) '
                "VALUES (:p, 'Entrada', :u, :u, :v, :n, 'Stock inicial', :f)",
                p=pid, u=unidades, v=vid, n=sabor, f=ahora)


def downgrade():
    pass  # si se registró algo de más, se oculta o se corrige desde Productos
