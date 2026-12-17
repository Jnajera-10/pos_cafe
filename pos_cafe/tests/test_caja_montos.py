"""Caja: se puede registrar cualquier monto en pesos, incluido retirar exactamente todo el efectivo."""
import os
import re
import sys
import tempfile
import unittest

os.environ.setdefault("DATABASE_URL", "sqlite:///" + os.path.join(tempfile.mkdtemp(), "caja.db"))
os.environ.pop("RENDER", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as pos  # noqa: E402
import datos  # noqa: E402

datos.cargar(pos)


class TestCajaMontos(unittest.TestCase):
    def test_retirar_exactamente_lo_que_hay(self):
        c = pos.app.test_client()
        c.post("/login", data={"usuario": "admin", "clave": "admin123"})
        c.post("/caja/abrir", data={"fondo": "0"})
        html = c.get("/caja").get_data(as_text=True)
        for campo in ("monto", "contado"):
            self.assertIn('step="1"', re.search(rf'<input[^>]*name="{campo}"[^>]*>', html).group())
        with pos.app.app_context():
            hay = pos.resumen_caja(pos.caja_actual())["esperado"]
        c.post("/caja/movimiento", data={"tipo": "Ingreso", "monto": "130000", "concepto": "prueba"})
        c.post("/caja/movimiento", data={"tipo": "Retiro", "monto": str(hay + 130000), "concepto": "todo"})
        with pos.app.app_context():
            self.assertEqual(pos.resumen_caja(pos.caja_actual())["esperado"], 0)


if __name__ == "__main__":
    unittest.main()
