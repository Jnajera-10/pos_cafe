"""Pruebas del stock propio de los productos.

    python -m unittest discover -s tests -v
"""
import os
import sys
import tempfile
import unittest

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_tmp, "prueba_stock.db")
os.environ.pop("RENDER", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as pos  # noqa: E402

db = pos.db


def cliente(usuario, clave):
    c = pos.app.test_client()
    assert c.post("/login", data={"usuario": usuario, "clave": clave}).status_code == 302
    return c


class TestStockProductos(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pos.app.config["TESTING"] = True

    def setUp(self):
        with pos.app.app_context():
            for m in (pos.MovimientoProducto, pos.MovimientoInventario, pos.PagoVenta, pos.VentaDetalle, pos.Venta,
                      pos.MovimientoCaja, pos.CajaSesion):
                m.query.delete()
            q = pos.Producto.query.filter(~pos.Producto.variantes.any(), ~pos.Producto.receta.any()).first() \
                or pos.Producto.query.filter(~pos.Producto.variantes.any()).first()
            q.controla_stock, q.stock, q.stock_minimo = True, 10, 3
            db.session.commit()
            self.pid = q.id
        self.admin = cliente("admin", "admin123")
        self.admin.post("/caja/abrir", data={"fondo": "100000"})

    def tearDown(self):
        # La base se comparte con las otras pruebas: deja todos los productos como estaban (sin control de stock)
        with pos.app.app_context():
            pos.MovimientoProducto.query.delete()
            pos.Producto.query.update({"controla_stock": False, "stock": 0, "stock_minimo": 0})
            db.session.commit()

    def stock(self):
        with pos.app.app_context():
            return db.session.get(pos.Producto, self.pid).stock

    def vender(self, cantidad):
        return self.admin.post("/api/ventas", json={"items": [{"id": self.pid, "cantidad": cantidad}],
                                                    "metodo_pago": "Tarjeta", "tipo": "Mesa"})

    def test_la_venta_descuenta_y_deja_movimiento(self):
        r = self.vender(3)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(self.stock(), 7)
        with pos.app.app_context():
            m = pos.MovimientoProducto.query.one()
            self.assertEqual((m.tipo, m.cantidad, m.stock_resultante), ("Venta", -3, 7))

    def test_anular_devuelve_las_unidades(self):
        vid = self.vender(4).get_json()["ticket"]
        self.assertEqual(self.stock(), 6)
        r = self.admin.post(f"/api/pedidos/{vid}/estado", json={"estado": "Cancelado"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(self.stock(), 10)

    def test_catalogo_informa_el_stock_solo_si_se_controla(self):
        prods = {p["id"]: p for p in self.admin.get("/api/catalogo").get_json()["productos"]}
        self.assertEqual(prods[self.pid]["stock"], 10)
        otros = [p for i, p in prods.items() if i != self.pid]
        self.assertTrue(all(p["stock"] is None for p in otros))

    def test_no_deja_vender_mas_de_lo_que_hay(self):
        r = self.vender(11)  # hay 10
        self.assertEqual(r.status_code, 400)
        self.assertIn("solo quedan 10", r.get_json()["error"])
        self.assertEqual(self.stock(), 10)
        with pos.app.app_context():
            self.assertEqual(pos.Venta.query.count(), 0)
            self.assertEqual(pos.MovimientoProducto.query.count(), 0)

    def test_deja_vender_justo_lo_que_hay_y_luego_queda_agotado(self):
        self.assertEqual(self.vender(10).status_code, 201)
        self.assertEqual(self.stock(), 0)
        r = self.vender(1)
        self.assertEqual(r.status_code, 400)
        self.assertIn("agotado", r.get_json()["error"])
        self.assertEqual(self.stock(), 0)

    def test_suma_las_lineas_repetidas_del_mismo_producto(self):
        cuerpo = {"items": [{"id": self.pid, "cantidad": 6}, {"id": self.pid, "cantidad": 6}],
                  "metodo_pago": "Tarjeta", "tipo": "Mesa"}
        self.assertEqual(self.admin.post("/api/ventas", json=cuerpo).status_code, 400)  # 12 > 10
        self.assertEqual(self.stock(), 10)

    def test_una_orden_con_un_producto_agotado_no_registra_nada_de_las_demas_lineas(self):
        with pos.app.app_context():
            otro = pos.Producto.query.filter(pos.Producto.id != self.pid, ~pos.Producto.variantes.any(),
                                             ~pos.Producto.receta.any()).first()
            otro = otro or pos.Producto.query.filter(pos.Producto.id != self.pid, ~pos.Producto.variantes.any()).first()
            otro_id = otro.id
        cuerpo = {"items": [{"id": otro_id, "cantidad": 1}, {"id": self.pid, "cantidad": 99}],
                  "metodo_pago": "Tarjeta", "tipo": "Mesa"}
        self.assertEqual(self.admin.post("/api/ventas", json=cuerpo).status_code, 400)
        with pos.app.app_context():
            self.assertEqual(pos.Venta.query.count(), 0)
            self.assertEqual(pos.MovimientoInventario.query.filter_by(tipo="Venta").count(), 0)

    def test_stock_negativo_heredado_tambien_bloquea(self):
        with pos.app.app_context():
            db.session.get(pos.Producto, self.pid).stock = -2
            db.session.commit()
        self.assertEqual(self.vender(1).status_code, 400)

    def test_entrada_merma_y_ajuste(self):
        mov = lambda tipo, cant: self.admin.post("/inventario/producto", data={"producto": self.pid, "tipo": tipo, "cantidad": cant})
        mov("Entrada", "5"); self.assertEqual(self.stock(), 15)
        mov("Merma", "2"); self.assertEqual(self.stock(), 13)
        mov("Ajuste", "8"); self.assertEqual(self.stock(), 8)
        mov("Entrada", "1.5"); self.assertEqual(self.stock(), 8)  # no acepta fracciones
        mov("Merma", "-1"); self.assertEqual(self.stock(), 8)

    def test_producto_sin_control_no_se_toca(self):
        with pos.app.app_context():
            q = pos.Producto.query.filter(pos.Producto.id != self.pid, ~pos.Producto.variantes.any()).first()
            otro = q.id
            self.assertFalse(q.controla_stock)
        self.admin.post("/api/ventas", json={"items": [{"id": otro, "cantidad": 2}], "metodo_pago": "Tarjeta", "tipo": "Mesa"})
        with pos.app.app_context():
            self.assertEqual(db.session.get(pos.Producto, otro).stock, 0)
            self.assertEqual(pos.MovimientoProducto.query.count(), 0)

    def test_formulario_activa_el_control_y_edita_el_conteo(self):
        with pos.app.app_context():
            q = pos.Producto.query.filter(pos.Producto.id != self.pid, ~pos.Producto.variantes.any()).first()
            otro, cat = q.id, q.categoria_id
            base = {"nombre": q.nombre, "precio": q.precio, "categoria": cat, "activo": "on"}
        r = self.admin.post(f"/productos/{otro}", data={**base, "controla_stock": "on", "stock": "12", "stock_minimo": "4"})
        self.assertEqual(r.status_code, 302)
        with pos.app.app_context():
            q = db.session.get(pos.Producto, otro)
            self.assertEqual((q.controla_stock, q.stock, q.stock_minimo), (True, 12, 4))
        self.admin.post(f"/productos/{otro}", data={**base, "controla_stock": "on", "stock": "9", "stock_minimo": "4"})
        with pos.app.app_context():
            self.assertEqual(db.session.get(pos.Producto, otro).stock, 9)
            self.assertEqual(pos.MovimientoProducto.query.filter_by(producto_id=otro).order_by(pos.MovimientoProducto.id).all()[-1].tipo, "Ajuste")
        r = self.admin.post(f"/productos/{otro}", data={**base, "controla_stock": "on", "stock": "-3", "stock_minimo": "4"})
        self.assertEqual(r.status_code, 200)  # número inválido: vuelve al formulario sin guardar

    def test_paginas_cargan_y_el_dashboard_incluye_productos_bajos(self):
        antes = self.admin.get("/api/dashboard").get_json()["stock_bajo"]["cantidad"]
        self.vender(8)  # queda 2, mínimo 3
        for url in ["/inventario", "/productos", f"/productos/{self.pid}"]:
            self.assertEqual(self.admin.get(url).status_code, 200, url)
        despues = self.admin.get("/api/dashboard").get_json()["stock_bajo"]["cantidad"]
        self.assertEqual(despues, antes + 1)  # el producto bajo se suma a los insumos bajos


if __name__ == "__main__":
    unittest.main()
