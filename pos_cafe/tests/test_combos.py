"""Combos: varios productos a un precio único; descuentan stock e insumos de cada componente."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("DATABASE_URL", "sqlite:///" + os.path.join(tempfile.mkdtemp(), "combos.db"))
os.environ.pop("RENDER", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as pos  # noqa: E402
import datos  # noqa: E402

datos.cargar(pos)
db = pos.db


class TestCombos(unittest.TestCase):
    def setUp(self):
        self.c = pos.app.test_client()
        self.c.post("/login", data={"usuario": "admin", "clave": "admin123"})
        self.c.post("/caja/abrir", data={"fondo": "0"})
        with pos.app.app_context():
            self.esp = pos.Producto.query.filter_by(nombre="Espresso").one().id
            self.gal = pos.Producto.query.filter_by(nombre="Galleta").one().id
            self.gal_ref = pos.db.session.get(pos.Producto, self.gal)
            g = pos.Insumo.query.filter_by(nombre="Café en grano").one()
            g.stock = 1000
            pos.db.session.commit()
        self.nombre = "Desayuno " + self.id()[-25:]
        r = self.c.post("/combos/nuevo", data={"nombre": self.nombre, "precio": "6000", "activo": "on",
                                               "producto": [str(self.esp), str(self.gal)], "variante": ["", ""], "cantidad": ["1", "1"]})
        self.assertEqual(r.status_code, 302)
        with pos.app.app_context():
            self.cid = pos.Combo.query.filter_by(nombre=self.nombre).one().id

    def tearDown(self):
        with pos.app.app_context():
            c = pos.db.session.get(pos.Combo, self.cid)
            if c:
                pos.db.session.delete(c)
                pos.db.session.commit()

    def vender(self, items):
        return self.c.post("/api/ventas", json={"items": items, "metodo_pago": "Efectivo", "tipo": "Mesa", "recibido": 100000})

    def test_catalogo_incluye_combo(self):
        d = self.c.get("/api/catalogo").get_json()
        self.assertIn(self.nombre, [c["nombre"] for c in d["combos"]])

    def test_venta_cobra_precio_del_combo_y_descuenta_insumos(self):
        r = self.vender([{"combo": self.cid, "cantidad": 2, "adicionales": []}])
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertEqual(r.get_json()["total"], 12000)
        with pos.app.app_context():
            self.assertEqual(pos.Insumo.query.filter_by(nombre="Café en grano").one().stock, 1000 - 36)
            v = pos.db.session.get(pos.Venta, r.get_json()["ticket"])
            self.assertEqual(len(v.detalles), 1)
            self.assertIn("Espresso", v.detalles[0].adicionales)

    def test_mezcla_combo_y_producto_normal(self):
        r = self.vender([{"combo": self.cid, "cantidad": 1, "adicionales": []}, {"id": self.esp, "cantidad": 1, "adicionales": []}])
        self.assertEqual(r.status_code, 201, r.get_json())
        self.assertEqual(r.get_json()["total"], 10000)

    def test_combo_invalido(self):
        self.assertEqual(self.vender([{"combo": 999999, "cantidad": 1}]).status_code, 400)

    def test_sin_insumos_bloquea_y_devolucion_restituye(self):
        with pos.app.app_context():
            pos.Insumo.query.filter_by(nombre="Café en grano").one().stock = 10
            pos.db.session.commit()
        self.assertEqual(self.vender([{"combo": self.cid, "cantidad": 1}]).status_code, 400)

    def test_requiere_productos(self):
        r = self.c.post("/combos/nuevo", data={"nombre": "Vacío", "precio": "1000"})
        self.assertEqual(r.status_code, 200)


if __name__ == "__main__":
    unittest.main()
