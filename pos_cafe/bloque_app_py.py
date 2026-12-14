# ======================= STOCK DEL DÍA Y GUÍA DE RECEPCIÓN =======================
from flask import send_from_directory
GUIA_PDF = "guia_recepcion_bcoffe.pdf"  # vive en la carpeta docs/, junto a app.py


def inicio_de_dia(dia):
    return dia.replace(hour=0, minute=0, second=0, microsecond=0)


def _fila_stock_dia(nombre, actual, movs, ini, fin, unidad="und", decimales=0):
    """Una fila: con cuánto empezó el día, qué lo movió y con cuánto terminó.
    Se calcula hacia atrás desde el stock actual con el historial de movimientos, así que siempre cuadra:
    inicio + entradas + ventas + mermas + ajustes = cierre."""
    despues = sum(m.cantidad for m in movs if m.fecha >= fin)
    del_dia = [m for m in movs if ini <= m.fecha < fin]
    por_tipo = {}
    for m in del_dia:
        # una anulación devuelve unidades de una venta: se muestra junto a las ventas
        clave = "Venta" if m.tipo in ("Venta", "Anulación") else m.tipo
        por_tipo[clave] = por_tipo.get(clave, 0) + m.cantidad
    cierre = actual - despues
    inicio = cierre - sum(m.cantidad for m in del_dia)
    r = lambda v: round(v, decimales) if decimales else int(round(v))
    return SimpleNamespace(nombre=nombre, unidad=unidad, inicio=r(inicio), cierre=r(cierre),
                           entradas=r(por_tipo.get("Entrada", 0)), ventas=r(por_tipo.get("Venta", 0)),
                           mermas=r(por_tipo.get("Merma", 0)), ajustes=r(por_tipo.get("Ajuste", 0)))


def stock_del_dia(dia=None):
    """Con cuánto empezó y con cuánto terminó el stock de cada producto (y sabor) y de cada insumo en `dia`.
    Para hoy, «cierre» es el stock de ahora mismo. Devuelve (dia, es_hoy, productos, insumos)."""
    hoy = inicio_de_dia(ahora_co())
    dia = inicio_de_dia(dia) if dia else hoy
    dia = min(dia, hoy)  # no hay stock de días que no han llegado
    ini, fin = dia, dia + timedelta(days=1)

    movs_p = {}
    for m in MovimientoProducto.query.filter(MovimientoProducto.fecha >= ini).all():
        movs_p.setdefault((m.producto_id, m.variante_id), []).append(m)
    productos = []
    prods = Producto.query.filter(Producto.controla_stock.is_(True)).options(selectinload(Producto.variantes))
    for p in prods.order_by(Producto.nombre).all():
        for var, nombre, stock, _ in p.existencias():
            productos.append(_fila_stock_dia(nombre, stock, movs_p.get((p.id, var.id if var else None), []), ini, fin))

    movs_i = {}
    for m in MovimientoInventario.query.filter(MovimientoInventario.fecha >= ini).all():
        movs_i.setdefault(m.insumo_id, []).append(m)
    insumos = [_fila_stock_dia(i.nombre, i.stock or 0, movs_i.get(i.id, []), ini, fin, unidad=i.unidad, decimales=1)
               for i in Insumo.query.filter(Insumo.activo.is_(True)).order_by(Insumo.nombre).all()]
    return dia, dia == hoy, productos, insumos


@app.route("/inventario/dia")
@login_required
def stock_dia():
    dia, es_hoy, productos, insumos = stock_del_dia(parse_fecha(request.args.get("dia")))
    return render_template("stock_dia.html", activo="inventario", dia=dia, es_hoy=es_hoy,
                           hoy=inicio_de_dia(ahora_co()), anterior=dia - timedelta(days=1),
                           siguiente=None if es_hoy else dia + timedelta(days=1),
                           productos=productos, insumos=insumos)


@app.route("/guia")
@login_required
def guia():
    """La guía diaria de recepción en PDF: solo con sesión iniciada (no está en /static, que es público)."""
    return send_from_directory(os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs"), GUIA_PDF,
                               mimetype="application/pdf", download_name=GUIA_PDF)


