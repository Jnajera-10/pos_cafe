"""Pruebas del stock del día y de la guía en PDF.

    python -m unittest discover -s tests -v
"""
import os
import sys
import tempfile
import unittest
from datetime import timedelta

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_tmp, "prueba_stock_dia.db")
os.environ.pop("RENDER", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as pos  # noqa: E402
import datos  # noqa: E402

datos.cargar(pos)
db = pos.db


def cliente(usuario, clave):
    c = pos.app.test_client()
    assert c.post("/login", data={"usuario": usuario, "clave": clave}).status_code == 302
    return c


class TestStockDia(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.recep, cls.admin = cliente("carlos", "cajero123"), cliente("admin", "admin123")
        with pos.app.app_context():
            hoy = pos.inicio_de_dia(pos.ahora_co())
            p = pos.Producto(nombre="Agua de prueba día", precio=2000, categoria=pos.Categoria.query.first(),
                             controla_stock=True, stock=0)
            db.session.add(p)
            db.session.flush()
            u = pos.Usuario.query.first().id

            def mov(cant, tipo, fecha):  # el stock queda como la suma de los movimientos
                p.stock += cant
                db.session.add(pos.MovimientoProducto(producto_id=p.id, tipo=tipo, cantidad=cant, stock_resultante=p.stock,
                                                      usuario_id=u, fecha=fecha))
            mov(10, "Entrada", hoy - timedelta(days=1, hours=-9))   # ayer: empieza con 10
            mov(5, "Entrada", hoy + timedelta(hours=1))             # hoy
            mov(-3, "Venta", hoy + timedelta(hours=2))
            mov(1, "Anulación", hoy + timedelta(hours=3))           # una venta anulada devuelve 1
            mov(-1, "Merma", hoy + timedelta(hours=4))
            mov(-2, "Ajuste", hoy + timedelta(hours=5))
            db.session.commit()
            cls.hoy = hoy

    def fila(self, dia, nombre="Agua de prueba día"):
        with pos.app.app_context():
            _, _, productos, _ = pos.stock_del_dia(dia)
            return next(f for f in productos if f.nombre == nombre)

    def test_hoy_empieza_con_lo_de_ayer_y_cuadra(self):
        f = self.fila(self.hoy)
        self.assertEqual((f.inicio, f.entradas, f.ventas, f.mermas, f.ajustes, f.cierre), (10, 5, -2, -1, -2, 10))
        self.assertEqual(f.inicio + f.entradas + f.ventas + f.mermas + f.ajustes, f.cierre)

    def test_ayer_cerro_con_lo_que_hoy_empezo(self):
        ayer, hoy = self.fila(self.hoy - timedelta(days=1)), self.fila(self.hoy)
        self.assertEqual((ayer.inicio, ayer.cierre), (0, 10))
        self.assertEqual(ayer.cierre, hoy.inicio)

    def test_dia_futuro_se_trata_como_hoy(self):
        with pos.app.app_context():
            dia, es_hoy, _, _ = pos.stock_del_dia(self.hoy + timedelta(days=5))
        self.assertTrue(es_hoy)
        self.assertEqual(dia, self.hoy)

    def test_insumos_cuadran(self):
        with pos.app.app_context():
            _, _, _, insumos = pos.stock_del_dia(self.hoy)
            for f in insumos:
                self.assertAlmostEqual(f.inicio + f.entradas + f.ventas + f.mermas + f.ajustes, f.cierre, places=1)

    def test_pagina_para_recepcionista_y_administrador(self):
        for c in (self.recep, self.admin):
            r = c.get("/inventario/dia")
            self.assertEqual(r.status_code, 200)
            self.assertIn("Agua de prueba día".encode(), r.data)
            self.assertEqual(c.get("/inventario/dia?dia=2020-01-01").status_code, 200)
            self.assertEqual(c.get("/inventario/dia?dia=basura").status_code, 200)
        self.assertIn(b"/inventario/dia", self.recep.get("/inventario").data)

    def test_guia_solo_para_recepcionistas_arriba_y_con_sesion(self):
        self.assertIn(b'class="guia"', self.recep.get("/").data)
        self.assertNotIn(b'class="guia"', self.admin.get("/").data)
        r = self.recep.get("/guia")
        self.assertEqual((r.status_code, r.mimetype), (200, "application/pdf"))
        self.assertTrue(r.data.startswith(b"%PDF"))
        self.assertEqual(pos.app.test_client().get("/guia").status_code, 302)  # sin sesión: al login


if __name__ == "__main__":
    unittest.main()
