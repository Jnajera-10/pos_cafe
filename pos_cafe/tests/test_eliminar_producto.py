"""Eliminar productos: lo puede hacer cualquier usuario y no altera las ventas ya hechas."""
import os
import sys
import tempfile
import unittest

os.environ.setdefault("DATABASE_URL", "sqlite:///" + os.path.join(tempfile.mkdtemp(), "eliminar.db"))
os.environ.pop("RENDER", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as pos  # noqa: E402
import datos  # noqa: E402

datos.cargar(pos)
db = pos.db


class TestEliminarProducto(unittest.TestCase):
    def setUp(self):
        with pos.app.app_context():
            if not pos.Usuario.query.filter_by(usuario="recep_del").first():
                u = pos.Usuario(nombre="Recep", usuario="recep_del", rol=pos.ROL_RECEPCIONISTA)
                u.set_clave("clave123")
                db.session.add(u)
                db.session.commit()
        self.c = pos.app.test_client()
        self.c.post("/login", data={"usuario": "recep_del", "clave": "clave123"})
        self.c.post("/caja/abrir", data={"fondo": "0"})

    def crear(self, nombre):
        with pos.app.app_context():
            p = pos.Producto(nombre=nombre, precio=1000, categoria=pos.Categoria.query.first(),
                             controla_stock=True, stock=5)
            db.session.add(p)
            db.session.commit()
            return p.id

    def test_recepcionista_elimina_y_la_venta_se_conserva(self):
        pid = self.crear("Borrable")
        r = self.c.post("/api/ventas", json={"items": [{"id": pid, "cantidad": 1}], "metodo_pago": "Tarjeta"})
        self.assertLess(r.status_code, 300)
        self.assertEqual(self.c.post(f"/productos/{pid}/eliminar").status_code, 302)
        with pos.app.app_context():
            self.assertIsNone(db.session.get(pos.Producto, pid))
            d = pos.VentaDetalle.query.filter_by(nombre="Borrable").one()
            self.assertIsNone(d.producto_id)
            venta = d.venta_id
        # la venta sigue apareciendo y se puede anular (solo administrador)
        a = pos.app.test_client()
        a.post("/login", data={"usuario": "admin", "clave": "admin123"})
        self.assertEqual(a.post(f"/api/pedidos/{venta}/estado", json={"estado": "Cancelado"}).status_code, 200)

    def test_no_elimina_si_esta_en_un_combo(self):
        pid = self.crear("En combo")
        with pos.app.app_context():
            c = pos.Combo(nombre="Combo del", precio=1500, items=[pos.ComboItem(producto_id=pid, cantidad=2)])
            db.session.add(c)
            db.session.commit()
            cid = c.id
        self.c.post(f"/productos/{pid}/eliminar")
        with pos.app.app_context():
            self.assertIsNotNone(db.session.get(pos.Producto, pid))
            db.session.delete(db.session.get(pos.Combo, cid))
            db.session.commit()


if __name__ == "__main__":
    unittest.main()
