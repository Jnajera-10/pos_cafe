"""Pruebas de la app instalable (PWA): manifiesto, service worker, página sin conexión e íconos.

    python -m unittest discover -s tests -v
"""
import json
import os
import re
import sys
import tempfile
import unittest

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_tmp, "prueba_pwa.db")
os.environ.pop("RENDER", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as pos  # noqa: E402


class TestPWA(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pos.app.config["TESTING"] = True
        cls.anon = pos.app.test_client()

    def test_manifiesto_es_valido_y_publico(self):
        r = self.anon.get("/manifest.webmanifest")  # sin iniciar sesión
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.mimetype, "application/manifest+json")
        m = json.loads(r.data)
        self.assertEqual(m["display"], "standalone")
        self.assertEqual((m["start_url"], m["scope"]), ("/", "/"))
        self.assertEqual(m["short_name"], "b´coffe")
        usos = {(i["sizes"], i["purpose"]) for i in m["icons"]}
        self.assertIn(("192x192", "any"), usos)
        self.assertIn(("512x512", "any"), usos)
        self.assertIn(("512x512", "maskable"), usos)

    def test_todos_los_iconos_del_manifiesto_existen_y_tienen_su_tamano(self):
        from PIL import Image
        import io
        for i in json.loads(self.anon.get("/manifest.webmanifest").data)["icons"]:
            r = self.anon.get(i["src"])
            self.assertEqual(r.status_code, 200, i["src"])
            datos = r.data
            r.close()
            self.assertEqual(Image.open(io.BytesIO(datos)).size, tuple(int(x) for x in i["sizes"].split("x")), i["src"])

    def test_atajos_apuntan_a_paginas_reales(self):
        for a in json.loads(self.anon.get("/manifest.webmanifest").data)["shortcuts"]:
            self.assertIn(self.anon.get(a["url"]).status_code, (200, 302), a["url"])  # 302 = pide iniciar sesión

    def test_service_worker_se_sirve_desde_la_raiz_y_sin_cache(self):
        r = self.anon.get("/sw.js")
        self.assertEqual(r.status_code, 200)
        self.assertIn("javascript", r.mimetype)
        self.assertEqual(r.headers["Service-Worker-Allowed"], "/")
        self.assertEqual(r.headers["Cache-Control"], "no-cache")

    def test_service_worker_no_toca_la_api_ni_guarda_paginas(self):
        js = self.anon.get("/sw.js").get_data(as_text=True)
        self.assertIn('startsWith("/api/")', js)                 # la API nunca sale de la caché
        self.assertIn('req.method !== "GET"', js)                # ventas y formularios (POST) tampoco
        self.assertNotRegex(js, r'PRECARGA\s*=\s*\[[^\]]*"/(caja|cocina|pedidos|dashboard|"\s*[,\]])')  # sin HTML con datos

    def test_todo_lo_que_precarga_el_service_worker_existe(self):
        js = self.anon.get("/sw.js").get_data(as_text=True)
        lista = re.search(r"PRECARGA\s*=\s*\[(.*?)\];", js, re.S).group(1)
        rutas = re.findall(r'"(/[^"]+)"', lista)
        self.assertIn("/offline", rutas)
        for ruta in rutas:  # si una sola falla, addAll() cancela toda la instalación
            self.assertEqual(self.anon.get(ruta).status_code, 200, ruta)

    def test_pagina_sin_conexion_no_pide_login(self):
        r = self.anon.get("/offline")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Sin conexión", r.get_data(as_text=True))

    def test_login_y_pantallas_enlazan_el_manifiesto_y_el_boton_de_instalar(self):
        html = self.anon.get("/login").get_data(as_text=True)
        for esperado in ['rel="manifest"', "js/pwa.js", "data-instalar", "apple-touch-icon", 'name="theme-color"']:
            self.assertIn(esperado, html)
        c = pos.app.test_client()
        c.post("/login", data={"usuario": "admin", "clave": "admin123"})
        html = c.get("/caja").get_data(as_text=True)
        for esperado in ['rel="manifest"', "js/pwa.js", "data-instalar"]:
            self.assertIn(esperado, html)


if __name__ == "__main__":
    unittest.main()
