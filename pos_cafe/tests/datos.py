"""Catálogo mínimo SOLO para las pruebas (la aplicación arranca sin productos)."""


def cargar(pos):
    with pos.app.app_context():
        if pos.Producto.query.first():
            return
        cafe = pos.Categoria.query.filter_by(slug="cafe").one()
        grano = pos.Insumo(nombre="Café en grano", unidad="g", stock=1000, stock_minimo=100, costo_unitario=60)
        pos.db.session.add(grano)
        pos.db.session.add(pos.Producto(nombre="Espresso", precio=4000, categoria=cafe,
                                        receta=[pos.RecetaItem(insumo=grano, cantidad=18)]))
        pos.db.session.add(pos.Producto(nombre="Galleta", precio=3000, categoria=cafe))
        pos.db.session.commit()
