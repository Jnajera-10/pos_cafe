"""Sabores de un mismo producto, cada uno con su stock."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("DATABASE_URL", "sqlite:///" + os.path.join(tempfile.mkdtemp(), "opciones.db"))
os.environ.pop("RENDER", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as pos  # noqa: E402
import datos  # noqa: E402

datos.cargar(pos)
db = pos.db


class TestSabores(unittest.TestCase):
    def setUp(self):
        self.c = pos.app.test_client()
        self.c.post("/login", data={"usuario": "admin", "clave": "admin123"})
        self.c.post("/caja/abrir", data={"fondo": "0"})
        with pos.app.app_context():
            self.cat = pos.Categoria.query.filter_by(slug="bebidas").one().id
        self.nombre = "Gatorade " + self.id()[-30:]
        self.guardar("/productos/nuevo", [("", "Tropical", 5), ("", "Menta", 2)])
        with pos.app.app_context():
            p = pos.Producto.query.filter_by(nombre=self.nombre).one()
            self.pid = p.id
            self.tropical, self.menta = [v.id for v in p.variantes]

    def tearDown(self):
        with pos.app.app_context():  # la base se comparte con las otras pruebas
            pos.db.session.get(pos.Producto, self.pid).activo = False
            pos.db.session.get(pos.Producto, self.pid).controla_stock = False
            pos.db.session.commit()

    def guardar(self, url, filas):
        return self.c.post(url, data={
            "nombre": self.nombre, "precio": "4000", "categoria": str(self.cat), "activo": "on", "opcion": "Sabor",
            "controla_stock": "on", "stock": "0", "stock_minimo": "0", "var_id": [str(f[0]) for f in filas], "var_nombre": [f[1] for f in filas],
            "var_stock": [str(f[2]) for f in filas], "var_minimo": ["1"] * len(filas),
            "var_extra": ["0"] * len(filas), "var_factor": ["1"] * len(filas)})

    def stocks(self):
        with pos.app.app_context():
            p = db.session.get(pos.Producto, self.pid)
            return p.stock, {v.nombre: v.stock for v in p.variantes}

    def vender(self, sabor, cantidad):
        return self.c.post("/api/ventas", json={"items": [{"id": self.pid, "variante": sabor, "cantidad": cantidad}],
                                                "metodo_pago": "Tarjeta"})

    def test_cada_sabor_cuenta_aparte_y_la_anulacion_devuelve(self):
        self.assertEqual(self.stocks(), (7, {"Tropical": 5, "Menta": 2}))
        r = self.vender(self.menta, 3)
        self.assertEqual(r.status_code, 400)
        self.assertIn("Menta: solo quedan 2", r.get_json()["error"])
        ticket = self.vender(self.menta, 2).get_json()["ticket"]
        self.assertEqual(self.stocks(), (5, {"Tropical": 5, "Menta": 0}))
        self.c.post(f"/api/pedidos/{ticket}/estado", json={"estado": "Cancelado"})
        self.assertEqual(self.stocks(), (7, {"Tropical": 5, "Menta": 2}))

    def test_editar_conserva_ids_y_quitar_un_sabor_ajusta_el_total(self):
        self.guardar(f"/productos/{self.pid}", [(self.tropical, "Tropical", 8)])
        self.assertEqual(self.stocks(), (8, {"Tropical": 8}))
        with pos.app.app_context():
            self.assertEqual(db.session.get(pos.Producto, self.pid).variantes[0].id, self.tropical)

    def test_movimiento_de_inventario_y_paginas(self):
        self.c.post("/inventario/producto", data={"producto": f"{self.pid}:{self.menta}", "tipo": "Entrada",
                                                  "cantidad": "10"})
        self.assertEqual(self.stocks(), (17, {"Tropical": 5, "Menta": 12}))
        for url in ["/inventario", "/productos", f"/productos/{self.pid}", "/api/dashboard", "/api/catalogo"]:
            self.assertEqual(self.c.get(url).status_code, 200, url)


class TestPermisoInventario(unittest.TestCase):
    def test_la_recepcionista_crea_insumos_y_registra_movimientos(self):
        c = pos.app.test_client()
        c.post("/login", data={"usuario": "carlos", "clave": "cajero123"})
        c.post("/inventario/insumo", data={"nombre": "Vasos prueba", "unidad": "und", "stock_minimo": "5",
                                           "costo_unitario": "100", "stock_inicial": "20"})
        with pos.app.app_context():
            i = pos.Insumo.query.filter_by(nombre="Vasos prueba").one()
            self.assertEqual(i.stock, 20)
        self.assertIn(b"Registrar en inventario", c.get("/inventario").data)
        self.assertEqual(c.get("/productos").status_code, 200)
        self.assertNotIn(b"Guardar adicional", c.get("/productos").data)

    def test_registrar_en_inventario_para_vender_crea_el_producto(self):
        c = pos.app.test_client()
        c.post("/login", data={"usuario": "carlos", "clave": "cajero123"})
        with pos.app.app_context():
            cat = pos.Categoria.query.filter_by(slug="bebidas").one().id
        c.post("/inventario/insumo", data={"nombre": "Hit prueba", "vender": "on", "precio": "3000",
               "categoria": str(cat), "stock_minimo": "1", "sabor": ["Mora", "Mango"], "sabor_stock": ["4", "6"]})
        with pos.app.app_context():
            p = pos.Producto.query.filter_by(nombre="Hit prueba").one()
            self.assertEqual((p.precio, p.stock, [v.stock for v in p.variantes]), (3000, 10, [4, 6]))
            self.assertIsNone(pos.Insumo.query.filter_by(nombre="Hit prueba").first())
            pid, p.activo, p.controla_stock = p.id, False, False
            pos.db.session.commit()
        self.assertEqual(c.get("/productos/nuevo").status_code, 200)
        r = c.post(f"/productos/{pid}", data={"nombre": "Hit prueba", "precio": "3500", "categoria": str(cat), "stock": "0",
                                             "stock_minimo": "0"})
        self.assertEqual(r.status_code, 302)
        with pos.app.app_context():
            self.assertEqual(pos.db.session.get(pos.Producto, pid).precio, 3500)

    def test_un_solo_formulario_mueve_productos_y_sabores(self):
        c = pos.app.test_client()
        c.post("/login", data={"usuario": "carlos", "clave": "cajero123"})
        with pos.app.app_context():
            p = pos.Producto(nombre="Jugo prueba", precio=0, activo=False, controla_stock=True, stock=0,
                             categoria=pos.Categoria.query.first(), variantes=[pos.Variante(nombre="Mora", stock=0)])
            pos.db.session.add(p)
            pos.db.session.commit()
            pid, vid = p.id, p.variantes[0].id
        self.assertIn(f'value="{pid}:{vid}"'.encode(), c.get("/inventario").data)
        for tipo, cant, queda in [("Entrada", "10", 10), ("Merma", "2", 8), ("Ajuste", "5", 5)]:
            c.post("/inventario/movimiento", data={"item": f"{pid}:{vid}", "tipo": tipo, "cantidad": cant})
            with pos.app.app_context():
                self.assertEqual(pos.db.session.get(pos.Variante, vid).stock, queda, tipo)
        with pos.app.app_context():
            pos.db.session.get(pos.Producto, pid).controla_stock = False
            pos.db.session.commit()


class TestControles(unittest.TestCase):
    def setUp(self):
        self.admin, self.recep = pos.app.test_client(), pos.app.test_client()
        self.admin.post("/login", data={"usuario": "admin", "clave": "admin123"})
        self.recep.post("/login", data={"usuario": "carlos", "clave": "cajero123"})
        self.admin.post("/caja/abrir", data={"fondo": "0"})
        with pos.app.app_context():
            self.cat = pos.Categoria.query.first().id

    def crear(self, nombre):
        return self.admin.post("/productos/nuevo", data={"nombre": nombre, "precio": "2000", "categoria": str(self.cat),
                                                         "activo": "on", "stock": "0", "stock_minimo": "0"})

    def producto(self, nombre):
        with pos.app.app_context():
            return pos.Producto.query.filter_by(nombre=nombre).one().id

    def vender(self, cliente, pid, descuento=0):
        return cliente.post("/api/ventas", json={"items": [{"id": pid, "cantidad": 1}], "metodo_pago": "Tarjeta",
                                                 "descuento_pct": descuento})

    def test_no_hay_stock_negativo(self):
        self.admin.post("/inventario/insumo", data={"nombre": "Leche control", "unidad": "ml", "stock_minimo": "0",
                                                    "costo_unitario": "1", "stock_inicial": "100"})
        with pos.app.app_context():
            iid = pos.Insumo.query.filter_by(nombre="Leche control").one().id
        self.admin.post("/inventario/movimiento", data={"item": f"insumo:{iid}", "tipo": "Merma", "cantidad": "500"})
        with pos.app.app_context():
            self.assertEqual(pos.db.session.get(pos.Insumo, iid).stock, 100)

    def test_no_se_repiten_nombres(self):
        self.crear("Unico control")
        self.crear("UNICO CONTROL")
        with pos.app.app_context():
            self.assertEqual(sum(p.nombre.lower() == "unico control" for p in pos.Producto.query), 1)

    def test_descuento_limitado_para_recepcion(self):
        self.crear("Descuento control")
        pid = self.producto("Descuento control")
        self.assertEqual(self.vender(self.recep, pid, 100).status_code, 403)
        self.assertEqual(self.vender(self.recep, pid, 10).status_code, 201)
        self.assertEqual(self.vender(self.admin, pid, 100).status_code, 201)

    def test_no_se_anula_con_la_caja_cerrada(self):
        self.crear("Cierre control")
        ticket = self.vender(self.admin, self.producto("Cierre control")).get_json()["ticket"]
        self.admin.post("/caja/cerrar", data={"contado": "0"})
        r = self.admin.post(f"/api/pedidos/{ticket}/estado", json={"estado": "Cancelado"})
        self.admin.post("/caja/abrir", data={"fondo": "0"})
        self.assertEqual(r.status_code, 409)

    def test_editar_no_devuelve_el_stock_vendido_mientras_tanto(self):
        datos = {"nombre": "Formulario viejo", "precio": "2000", "categoria": str(self.cat), "activo": "on",
                 "controla_stock": "on", "stock": "10", "stock_antes": "0", "stock_minimo": "0"}
        self.admin.post("/productos/nuevo", data=datos)
        pid = self.producto("Formulario viejo")
        self.vender(self.admin, pid)

        def guardar(**cambios):
            self.admin.post(f"/productos/{pid}", data={**datos, "stock_antes": "10", **cambios})
            with pos.app.app_context():
                return pos.db.session.get(pos.Producto, pid).stock

        self.assertEqual(guardar(precio="2500"), 9)  # solo cambió el precio
        self.assertEqual(guardar(stock="20"), 20)    # sí escribió un conteo nuevo
        with pos.app.app_context():
            pos.db.session.get(pos.Producto, pid).controla_stock = False
            pos.db.session.commit()

    def test_devolucion_de_una_caja_cerrada(self):
        self.crear("Devolver control")
        pid = self.producto("Devolver control")
        with pos.app.app_context():
            p = pos.db.session.get(pos.Producto, pid)
            p.controla_stock, p.stock = True, 5
            pos.db.session.commit()
        ticket = self.admin.post("/api/ventas", json={"items": [{"id": pid, "cantidad": 2}],
                                                      "metodo_pago": "Efectivo"}).get_json()["ticket"]
        self.admin.post("/caja/cerrar", data={"contado": "4000"})
        self.admin.post("/caja/abrir", data={"fondo": "10000"})

        def estado():
            with pos.app.app_context():
                v = pos.db.session.get(pos.Venta, ticket)
                egresos = pos.MovimientoCaja.query.filter(pos.MovimientoCaja.concepto.like(f"%#{ticket:04d}%")).all()
                return v.estado, pos.db.session.get(pos.Producto, pid).stock, [m.monto for m in egresos]

        self.assertIn(b"Confirmar devoluci", self.admin.get(f"/caja?ticket={ticket}").data)
        self.assertEqual(self.recep.post("/caja/devolucion", data={"ticket": ticket}).status_code, 403)
        for _ in range(2):  # repetirla no devuelve dos veces
            self.admin.post("/caja/devolucion", data={"ticket": ticket, "motivo": "dañado"})
        self.assertEqual(estado(), ("Cancelado", 5, [4000]))
        with pos.app.app_context():
            pos.db.session.get(pos.Producto, pid).controla_stock = False
            pos.db.session.commit()

    def test_sin_cocina_la_venta_queda_entregada(self):
        self.crear("Entrega directa")
        antes, pos.app.config["USA_COCINA"] = pos.app.config["USA_COCINA"], False
        try:
            t = self.vender(self.recep, self.producto("Entrega directa")).get_json()["ticket"]
            with pos.app.app_context():
                self.assertEqual(pos.db.session.get(pos.Venta, t).estado, "Entregado")
            self.assertEqual(self.recep.get("/cocina").status_code, 302)
            self.assertNotIn(b'title="Cocina"', self.recep.get("/").data)
            self.assertEqual(self.recep.get("/manifest.webmanifest").status_code, 200)
            r = self.admin.post(f"/api/pedidos/{t}/estado", json={"estado": "Cancelado"})
            self.assertEqual(r.status_code, 200)  # se puede seguir anulando
        finally:
            pos.app.config["USA_COCINA"] = antes
