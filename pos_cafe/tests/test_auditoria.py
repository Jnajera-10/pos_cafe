"""Pruebas de la auditoría: qué se registra, que solo la vean administradores y que no se pueda alterar.

    python -m unittest discover -s tests -v
"""
import os
import sys
import tempfile
import unittest

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_tmp, "prueba.db")
os.environ.pop("RENDER", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as pos  # noqa: E402
import datos  # noqa: E402
datos.cargar(pos)


db = pos.db


def cliente(usuario, clave):
    c = pos.app.test_client()
    r = c.post("/login", data={"usuario": usuario, "clave": clave})
    assert r.status_code == 302, "no pudo iniciar sesión " + usuario
    return c


def filas(**filtro):
    with pos.app.app_context():
        return [(a.accion, a.modulo, a.detalle, a.usuario_nombre, a.usuario_id)
                for a in pos.Auditoria.query.filter_by(**filtro).order_by(pos.Auditoria.id).all()]


class TestAuditoria(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pos.app.config["TESTING"] = True
        with pos.app.app_context():
            u = pos.Usuario(nombre="Ana Pérez", usuario="ana", rol=pos.ROL_RECEPCIONISTA)
            u.set_clave("clave123")
            db.session.add(u)
            db.session.commit()
        cls.admin = cliente("admin", "admin123")
        cls.ana = cliente("ana", "clave123")
        cls.admin.post("/caja/abrir", data={"fondo": "100000"})

    @classmethod
    def tearDownClass(cls):
        """Todas las pruebas comparten una base temporal: deja todo como lo encontró (sin ventas, cajas, metas
        ni usuarios extra; sobre todo, sin un segundo administrador que falsee otras pruebas)."""
        with pos.app.app_context():
            for m in (pos.ObjetivoHistorial, pos.Objetivo, pos.PagoVenta, pos.VentaDetalle, pos.MovimientoInventario,
                      pos.MovimientoProducto, pos.Venta, pos.MovimientoCaja, pos.CajaSesion):
                m.query.delete()
            pos.Usuario.query.filter(pos.Usuario.usuario.in_(["beto", "temp"])).delete(synchronize_session=False)
            db.session.commit()

    # ---------- quién puede verla ----------
    def test_un_recepcionista_no_puede_ver_ni_exportar(self):
        self.assertEqual(self.ana.get("/auditoria").status_code, 403)
        self.assertEqual(self.ana.get("/auditoria/exportar").status_code, 403)

    def test_sin_sesion_pide_iniciar_sesion(self):
        anon = pos.app.test_client()
        self.assertEqual(anon.get("/auditoria").status_code, 302)
        self.assertIn("/login", anon.get("/auditoria/exportar").headers["Location"])

    def test_el_administrador_la_ve(self):
        r = self.admin.get("/auditoria")
        self.assertEqual(r.status_code, 200)
        self.assertIn("Auditoría".encode(), r.data)

    def test_el_menu_solo_la_muestra_a_administradores(self):
        self.assertIn(b'title="Auditor', self.admin.get("/pedidos").data)
        self.assertNotIn(b'title="Auditor', self.ana.get("/pedidos").data)

    def test_es_de_solo_lectura(self):
        for regla in pos.app.url_map.iter_rules():
            if "auditoria" in regla.rule:
                self.assertEqual(regla.methods - {"HEAD", "OPTIONS"}, {"GET"}, regla.rule)

    # ---------- qué se registra ----------
    def test_registra_inicio_de_sesion_y_el_intento_fallido(self):
        c = pos.app.test_client()
        c.post("/login", data={"usuario": "ana", "clave": "mala"})
        c.post("/login", data={"usuario": "fantasma", "clave": "x"})
        det = [f[2] for f in filas(accion="Inicio de sesión fallido")]
        self.assertTrue(any("ana" in d and "contraseña incorrecta" in d for d in det))
        self.assertTrue(any("fantasma" in d and "no existe" in d for d in det))
        self.assertTrue(filas(accion="Inicio de sesión"))

    def test_registra_la_venta_con_su_descuento(self):
        with pos.app.app_context():
            pid = pos.Producto.query.filter(~pos.Producto.variantes.any()).first().id
        r = self.admin.post("/api/ventas", json={"items": [{"id": pid, "cantidad": 1}], "metodo_pago": "Tarjeta",
                                                 "tipo": "Mesa", "descuento_pct": 10})
        self.assertEqual(r.status_code, 201)
        ticket = f"#{r.get_json()['ticket']:04d}"
        det = [f[2] for f in filas(accion="Venta registrada")]
        self.assertTrue(any(ticket in d and "descuento 10%" in d for d in det))

    def test_una_venta_rechazada_no_deja_rastro(self):
        antes = len(filas(accion="Venta registrada"))
        self.admin.post("/api/ventas", json={"items": [], "metodo_pago": "Tarjeta"})
        self.assertEqual(len(filas(accion="Venta registrada")), antes)

    def test_registra_anulaciones_y_el_intento_sin_permiso(self):
        with pos.app.app_context():
            pid = pos.Producto.query.filter(~pos.Producto.variantes.any()).first().id
        t = self.admin.post("/api/ventas", json={"items": [{"id": pid, "cantidad": 1}], "metodo_pago": "Tarjeta"}).get_json()["ticket"]
        self.assertEqual(self.ana.post(f"/api/pedidos/{t}/estado", json={"estado": "Cancelado"}).status_code, 403)
        self.assertTrue(any(f"#{t:04d}" in (f[2] or "") for f in filas(accion="Intento de anular pedido sin permiso")))
        self.assertEqual(self.admin.post(f"/api/pedidos/{t}/estado", json={"estado": "Cancelado"}).status_code, 200)
        self.assertTrue(any(f"#{t:04d}" in (f[2] or "") for f in filas(accion="Pedido anulado")))

    def test_registra_el_acceso_denegado(self):
        self.assertEqual(self.ana.get("/usuarios").status_code, 403)
        self.assertTrue(any("/usuarios" in (f[2] or "") and f[3] == "Ana Pérez" for f in filas(accion="Acceso denegado")))

    def test_cambios_de_usuario_y_de_rol_sin_guardar_contrasenas(self):
        self.admin.post("/usuarios", data={"nombre": "Beto Ruiz", "usuario": "beto", "clave": "secreto99", "rol": pos.ROL_RECEPCIONISTA})
        with pos.app.app_context():
            uid = pos.Usuario.query.filter_by(usuario="beto").first().id
        self.admin.post(f"/usuarios/{uid}/editar", data={"nombre": "Beto Ruiz", "usuario": "beto", "rol": pos.ROL_ADMIN, "clave": "otraclave88"})
        self.admin.post(f"/usuarios/{uid}/estado")
        det = " | ".join(f[2] or "" for f in filas(modulo="Usuarios"))
        self.assertIn("rol Recepcionista", det)
        self.assertIn("rol «Recepcionista» → «Administrador»", det)
        self.assertIn("contraseña cambiada", det)
        self.assertTrue(filas(accion="Usuario desactivado"))
        with pos.app.app_context():  # ninguna contraseña, ni escrita ni cifrada, llega al registro
            todo = " ".join(f"{a.accion} {a.detalle}" for a in pos.Auditoria.query.all())
        self.assertNotIn("secreto99", todo)
        self.assertNotIn("otraclave88", todo)
        self.assertNotIn("pbkdf2", todo)
        self.assertNotIn("scrypt", todo)

    def test_el_rastro_sobrevive_si_se_elimina_la_cuenta(self):
        self.admin.post("/usuarios", data={"nombre": "Temporal", "usuario": "temp", "clave": "clave123", "rol": pos.ROL_RECEPCIONISTA})
        t = cliente("temp", "clave123")
        t.get("/logout")
        with pos.app.app_context():
            uid = pos.Usuario.query.filter_by(usuario="temp").first().id
        self.admin.post(f"/usuarios/{uid}/eliminar")
        with pos.app.app_context():
            self.assertIsNone(db.session.get(pos.Usuario, uid))
        self.assertTrue(any(f[3] == "Temporal" and f[4] == uid for f in filas(accion="Inicio de sesión")))
        self.assertTrue(any("Temporal" in (f[2] or "") for f in filas(accion="Usuario eliminado")))

    def test_registra_caja_productos_inventario_y_objetivos(self):
        self.admin.post("/caja/movimiento", data={"tipo": "Egreso", "monto": "5000", "concepto": "Hielo"})
        self.assertTrue(any("Hielo" in (f[2] or "") for f in filas(modulo="Caja")))
        self.admin.post("/categorias", data={"nombre": "Helados prueba"})
        self.assertTrue(filas(accion="Categoría creada"))
        self.admin.post("/objetivos", data={"periodo": "dia", "monto": "200000", "usuario": ""})
        self.assertTrue(any("Todo el equipo" in (f[2] or "") for f in filas(modulo="Objetivos")))
        with pos.app.app_context():
            insumo = pos.Insumo.query.first().id
        self.admin.post("/inventario/movimiento", data={"insumo": insumo, "tipo": "Entrada", "cantidad": "5"})
        self.assertTrue(filas(accion="Insumo: entrada"))

    def test_editar_producto_anota_el_cambio_de_precio(self):
        with pos.app.app_context():
            p = pos.Producto.query.filter(~pos.Producto.variantes.any(), ~pos.Producto.receta.any()).first()
            pid, nombre, precio, cat = p.id, p.nombre, p.precio, p.categoria_id
        self.admin.post(f"/productos/{pid}", data={"nombre": nombre, "precio": str(precio + 500), "categoria": cat, "activo": "on",
                                                  "stock": "0", "stock_minimo": "0"})
        det = [f[2] for f in filas(accion="Producto editado")]
        self.assertTrue(any(nombre in d and "precio" in d and "→" in d for d in det))

    # ---------- consulta y exportación ----------
    def test_filtra_por_modulo_y_por_texto(self):
        self.admin.post("/categorias", data={"nombre": "Zzzfiltro"})
        r = self.admin.get("/auditoria?modulo=Productos&q=zzzfiltro")
        self.assertIn(b"Zzzfiltro", r.data)
        self.assertNotIn("Inicio de sesión fallido".encode(), r.data)
        self.assertIn(b"No hay registros", self.admin.get("/auditoria?q=esto-no-existe-jamas").data)

    def test_parametros_raros_no_rompen_la_pagina(self):
        for url in ["/auditoria?pagina=-5", "/auditoria?pagina=abc", "/auditoria?pagina=99999", "/auditoria?desde=basura&usuario=x%27%3B--",
                    "/auditoria?modulo=<script>", "/auditoria?q=%25%5F"]:
            self.assertEqual(self.admin.get(url).status_code, 200, url)

    def test_exporta_csv_y_neutraliza_formulas(self):
        self.admin.post("/categorias", data={"nombre": "=HYPERLINK(1)"})
        r = self.admin.get("/auditoria/exportar?q=hyperlink")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/csv", r.headers["Content-Type"])
        self.assertIn("attachment", r.headers["Content-Disposition"])
        texto = r.data.decode("utf-8-sig")
        self.assertTrue(texto.startswith("Fecha,Usuario,Rol,Módulo,Acción,Detalle,IP"))
        self.assertIn("'=HYPERLINK(1)", texto)
        self.assertNotIn(",=HYPERLINK", texto)
        self.assertTrue(filas(accion="Auditoría exportada"))

    def test_hay_mas_de_una_pagina_y_navega(self):
        with pos.app.app_context():
            for i in range(pos.POR_PAGINA_AUD + 5):
                db.session.add(pos.Auditoria(modulo="Acceso", accion=f"Relleno {i}", fecha=pos.ahora_co()))
            db.session.commit()
        r = self.admin.get("/auditoria?q=relleno")
        self.assertIn(b"p\xc3\xa1gina 1 de 2", r.data)
        self.assertIn(b"Siguiente", r.data)
        self.assertIn(b"p\xc3\xa1gina 2 de 2", self.admin.get("/auditoria?q=relleno&pagina=2").data)


if __name__ == "__main__":
    unittest.main()
