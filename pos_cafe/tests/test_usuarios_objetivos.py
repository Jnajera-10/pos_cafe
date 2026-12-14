"""Pruebas de usuarios, roles, ventas por empleado y objetivos.

Se ejecutan con una base SQLite temporal (no tocan la real):
    python -m unittest discover -s tests -v
"""
import os
import sys
import tempfile
import unittest
from datetime import datetime, timedelta

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(_tmp, "prueba.db")
os.environ.pop("RENDER", None)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import app as pos  # noqa: E402  (la base se prepara al importar)
import datos  # noqa: E402


datos.cargar(pos)
pos.app.config["USA_COCINA"] = True
db = pos.db


def cliente(usuario, clave):
    c = pos.app.test_client()
    r = c.post("/login", data={"usuario": usuario, "clave": clave})
    assert r.status_code == 302, "no pudo iniciar sesión " + usuario
    return c


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        pos.app.config["TESTING"] = True
        with pos.app.app_context():
            for nombre, usuario, rol in [("Ana Pérez", "ana", pos.ROL_RECEPCIONISTA), ("Admin Dos", "admin2", pos.ROL_ADMIN)]:
                if not pos.Usuario.query.filter_by(usuario=usuario).first():
                    u = pos.Usuario(nombre=nombre, usuario=usuario, rol=rol)
                    u.set_clave("clave123")
                    db.session.add(u)
            db.session.commit()
            cls.ids = {u.usuario: u.id for u in pos.Usuario.query.all()}
            cls.producto = pos.Producto.query.filter(~pos.Producto.variantes.any()).first()  # sin tamaños: más simple
            cls.precio = cls.producto.precio

    def setUp(self):
        with pos.app.app_context():
            for m in (pos.ObjetivoHistorial, pos.Objetivo, pos.PagoVenta, pos.VentaDetalle, pos.MovimientoInventario,
                      pos.Venta, pos.MovimientoCaja, pos.CajaSesion):
                m.query.delete()
            pos.Insumo.query.update({"stock": 1_000_000})  # estas pruebas venden mucho: que el inventario no las frene
            for u in pos.Usuario.query.all():
                u.activo = True
                if u.usuario == "admin2":
                    u.rol = pos.ROL_ADMIN
            db.session.commit()
        self.admin = cliente("admin", "admin123")
        self.carlos = cliente("carlos", "cajero123")
        self.ana = cliente("ana", "clave123")
        self.admin.post("/caja/abrir", data={"fondo": "100000"})

    def vender(self, c, cantidad=1, **extra):
        cuerpo = {"items": [{"id": self.producto.id, "cantidad": cantidad}], "metodo_pago": "Tarjeta", "tipo": "Mesa", **extra}
        return c.post("/api/ventas", json=cuerpo)

    def objetivo(self, periodo="dia", monto="1000000", usuario=""):
        return self.admin.post("/objetivos", data={"periodo": periodo, "monto": monto, "usuario": usuario})


class TestPermisos(Base):
    def test_recepcionista_no_entra_a_paginas_ni_apis_de_administrador(self):
        otro = self.ids["ana"]
        for url in ["/equipo", "/objetivos", "/usuarios", "/dashboard", f"/equipo/{otro}"]:
            self.assertEqual(self.carlos.get(url).status_code, 403, url)
        for url in ["/api/equipo", f"/api/equipo/{otro}/rendimiento", f"/api/equipo/{otro}/ventas",
                    "/api/objetivos/cumplimiento", "/api/objetivos/1/historial", "/api/dashboard"]:
            r = self.carlos.get(url)
            self.assertEqual(r.status_code, 403, url)
            self.assertIn("error", r.get_json(), url)

    def test_recepcionista_no_puede_modificar_objetivos_ni_usuarios(self):
        self.objetivo()
        with pos.app.app_context():
            oid = pos.Objetivo.query.first().id
        for url, data in [("/objetivos", {"periodo": "dia", "monto": "5"}), (f"/objetivos/{oid}/editar", {"monto": "1"}),
                          (f"/objetivos/{oid}/estado", {}), (f"/usuarios/{self.ids['ana']}/editar", {"nombre": "x", "usuario": "x", "rol": "Administrador"}),
                          (f"/usuarios/{self.ids['ana']}/eliminar", {}), ("/usuarios", {"nombre": "x", "usuario": "x", "clave": "123456", "rol": "Administrador"})]:
            self.assertEqual(self.carlos.post(url, data=data).status_code, 403, url)
        with pos.app.app_context():
            self.assertEqual(pos.Objetivo.query.first().monto, 1000000)
            self.assertEqual(db.session.get(pos.Usuario, self.ids["ana"]).rol, pos.ROL_RECEPCIONISTA)

    def test_sin_sesion_no_hay_acceso(self):
        anon = pos.app.test_client()
        for url in ["/api/mi/rendimiento", "/api/mi/ventas", "/api/equipo", "/api/pedidos"]:
            self.assertEqual(anon.get(url).status_code, 302, url)


class TestAislamientoDeVentas(Base):
    def setUp(self):
        super().setUp()
        self.vender(self.carlos, 2)
        self.vender(self.ana, 1)
        self.vender(self.ana, 3)

    def test_historial_propio_solo_muestra_lo_suyo(self):
        c = self.carlos.get("/api/mi/ventas").get_json()
        a = self.ana.get("/api/mi/ventas").get_json()
        self.assertEqual((c["cantidad"], c["total"]), (1, 2 * self.precio))
        self.assertEqual((a["cantidad"], a["total"]), (2, 4 * self.precio))
        self.assertTrue(set(v["id"] for v in c["ventas"]).isdisjoint(v["id"] for v in a["ventas"]))

    def test_parametros_para_ver_a_otro_se_ignoran(self):
        otro = self.ids["ana"]
        for url in [f"/api/mi/ventas?usuario={otro}", f"/api/mi/ventas?uid={otro}&usuario_id={otro}",
                    f"/api/mi/rendimiento?usuario={otro}&uid={otro}"]:
            d = self.carlos.get(url).get_json()
            if "ventas" in d:
                self.assertEqual(d["cantidad"], 1, url)
            else:
                self.assertEqual(d["usuario"]["id"], self.ids["carlos"], url)
                self.assertEqual(d["periodos"]["dia"]["total"], 2 * self.precio, url)

    def test_lista_de_pedidos_solo_trae_los_propios(self):
        pedidos = self.carlos.get("/api/pedidos").get_json()["pedidos"]
        self.assertEqual(len(pedidos), 1)
        self.assertEqual(pedidos[0]["total"], 2 * self.precio)
        self.assertEqual(len(self.admin.get("/api/pedidos").get_json()["pedidos"]), 3)

    def test_cocina_ve_todos_pero_sin_dinero_ajeno(self):
        pedidos = self.carlos.get("/api/pedidos?activos=1").get_json()["pedidos"]
        self.assertEqual(len(pedidos), 3)
        for p in pedidos:
            if p["cajero"]:  # solo trae vendedor y total en los propios
                self.assertEqual(p["total"], 2 * self.precio)
            else:
                self.assertIsNone(p["total"])
                self.assertIsNone(p["metodo"])
        self.assertEqual(sum(1 for p in pedidos if p["total"] is None), 2)

    def test_cambiar_estado_de_pedido_ajeno_no_devuelve_su_importe(self):
        with pos.app.app_context():
            ajena = pos.Venta.query.filter_by(usuario_id=self.ids["ana"]).first().id
        r = self.carlos.post(f"/api/pedidos/{ajena}/estado", json={"estado": "En preparación"})
        self.assertEqual(r.status_code, 200)
        self.assertIsNone(r.get_json()["pedido"]["total"])

    def test_ventas_hoy_se_limita_al_usuario(self):
        self.assertEqual(self.carlos.get("/api/ventas/hoy").get_json(), {"cantidad": 1, "total": 2 * self.precio})
        self.assertEqual(self.admin.get("/api/ventas/hoy").get_json()["cantidad"], 3)

    def test_historial_de_cierres_de_caja_es_solo_de_quien_cerro(self):
        self.admin.post("/caja/cerrar", data={"contado": "0"})
        self.assertNotIn("Historial de cierres", "")  # el admin cerró; carlos no cerró nada
        html_carlos = self.carlos.get("/caja").get_data(as_text=True)
        self.assertIn("Aún no hay cierres registrados", html_carlos)
        self.assertNotIn("Aún no hay cierres registrados", self.admin.get("/caja").get_data(as_text=True))


class TestVentaYVendedor(Base):
    def test_el_vendedor_es_quien_inicio_sesion_aunque_envie_otro(self):
        r = self.vender(self.carlos, usuario_id=self.ids["ana"], usuario="ana", cajero="Ana", vendedor_id=self.ids["ana"])
        self.assertEqual(r.status_code, 201)
        with pos.app.app_context():
            self.assertEqual(db.session.get(pos.Venta, r.get_json()["ticket"]).usuario_id, self.ids["carlos"])

    def test_la_venta_queda_registrada_aunque_se_cierre_la_sesion(self):
        r = self.vender(self.carlos)
        self.carlos.get("/logout")
        self.assertEqual(self.carlos.get("/api/mi/ventas").status_code, 302)
        otra = cliente("carlos", "cajero123")
        self.assertEqual(otra.get("/api/mi/ventas").get_json()["cantidad"], 1)
        self.assertEqual(r.get_json()["ticket"], otra.get("/api/mi/ventas").get_json()["ventas"][0]["id"])

    def test_mismo_token_no_duplica_la_venta_ni_el_inventario(self):
        with pos.app.app_context():
            antes = pos.MovimientoInventario.query.count()
        r1, r2 = self.vender(self.carlos, token="abc123"), self.vender(self.carlos, token="abc123")
        self.assertEqual((r1.status_code, r2.status_code), (201, 200))
        self.assertEqual(r1.get_json()["ticket"], r2.get_json()["ticket"])
        self.assertTrue(r2.get_json()["repetida"])
        with pos.app.app_context():
            self.assertEqual(pos.Venta.query.count(), 1)
            receta = len([r for r in db.session.get(pos.Producto, self.producto.id).receta if not r.solo_llevar])  # tipo Mesa: sin empaque
            self.assertEqual(pos.MovimientoInventario.query.count() - antes, receta)
        self.assertEqual(self.carlos.get("/api/mi/rendimiento").get_json()["periodos"]["dia"]["total"], self.precio)

    def test_dos_peticiones_simultaneas_con_el_mismo_token_registran_una_sola_venta(self):
        """Simula la carrera: la otra petición inserta la venta justo antes de que lo haga esta."""
        import sqlite3
        from sqlalchemy import event
        ruta, hecho = pos.app.config["SQLALCHEMY_DATABASE_URI"].replace("sqlite:///", ""), []

        def colarse(mapper, conexion, venta):
            if venta.token == "carrera" and not hecho:
                hecho.append(1)
                raw = sqlite3.connect(ruta)
                raw.execute("INSERT INTO ventas (usuario_id, token, total, estado, fecha) VALUES (?, 'carrera', 100, 'Pendiente', ?)",
                            (self.ids["carlos"], pos.ahora_co().isoformat(sep=" ")))
                raw.commit()
                raw.close()
        event.listen(pos.Venta, "before_insert", colarse)
        try:
            r = self.vender(self.carlos, token="carrera")
        finally:
            event.remove(pos.Venta, "before_insert", colarse)
        self.assertEqual(hecho, [1])
        self.assertEqual((r.status_code, r.get_json().get("repetida")), (200, True))
        with pos.app.app_context():
            self.assertEqual(pos.Venta.query.count(), 1)
            self.assertEqual(pos.MovimientoInventario.query.filter_by(tipo="Venta").count(), 0)  # no descontó inventario dos veces

    def test_un_token_ajeno_no_devuelve_la_venta_de_otro(self):
        self.vender(self.carlos, token="solo-de-carlos")
        r = self.vender(self.ana, token="solo-de-carlos")
        self.assertEqual(r.status_code, 409)
        with pos.app.app_context():
            self.assertEqual(pos.Venta.query.count(), 1)

    def test_venta_sin_token_sigue_funcionando(self):
        self.assertEqual(self.vender(self.carlos).status_code, 201)
        self.assertEqual(self.vender(self.carlos).status_code, 201)

    def test_pedido_anulado_no_cuenta(self):
        t = self.vender(self.carlos, 2).get_json()["ticket"]
        self.vender(self.carlos, 1)
        self.assertEqual(self.admin.post(f"/api/pedidos/{t}/estado", json={"estado": "Cancelado"}).status_code, 200)
        d = self.carlos.get("/api/mi/rendimiento").get_json()["periodos"]["dia"]
        self.assertEqual((d["ventas"], d["total"], d["ticket"]), (1, self.precio, self.precio))
        fila = next(e for e in self.admin.get("/api/equipo?periodo=dia").get_json()["empleados"] if e["id"] == self.ids["carlos"])
        self.assertEqual((fila["transacciones"], fila["total"]), (1, self.precio))


class TestObjetivos(Base):
    def test_calculo_del_ejemplo_del_enunciado(self):
        a = pos.avance(3_200_000, 5_000_000)
        self.assertEqual((a["pct"], a["pendiente"], a["cumplido"]), (64.0, 1_800_000, False))
        self.assertTrue(pos.avance(5_000_000, 5_000_000)["cumplido"])
        self.assertEqual(pos.avance(4_999_999, 5_000_000)["pct"], 99.9)  # nunca muestra 100 % sin haber llegado

    def test_ventanas_de_periodo(self):
        v = pos.ventana
        d = datetime(2026, 12, 11)  # viernes
        self.assertEqual(v("dia", d), (d, d + timedelta(days=1)))
        self.assertEqual(v("semana", d)[0], datetime(2026, 12, 7))  # lunes
        self.assertEqual(v("semana", datetime(2026, 12, 13))[1], datetime(2026, 12, 14))  # domingo cierra la semana
        self.assertEqual(v("quincena", datetime(2026, 12, 15)), (datetime(2026, 12, 1), datetime(2026, 12, 16)))
        self.assertEqual(v("quincena", datetime(2026, 12, 16)), (datetime(2026, 12, 16), datetime(2027, 1, 1)))
        self.assertEqual(v("mes", datetime(2026, 12, 31)), (datetime(2026, 12, 1), datetime(2027, 1, 1)))
        self.assertEqual(v("mes", datetime(2028, 2, 10))[1], datetime(2028, 3, 1))  # bisiesto

    def test_meta_individual_y_general_con_progreso(self):
        self.objetivo("dia", str(10 * self.precio), usuario="")  # general
        self.objetivo("dia", str(4 * self.precio), usuario=str(self.ids["carlos"]))  # propia de Carlos
        self.vender(self.carlos, 1)
        self.vender(self.ana, 1)
        c = self.carlos.get("/api/mi/rendimiento").get_json()["objetivos"]
        a = self.ana.get("/api/mi/rendimiento").get_json()["objetivos"]
        self.assertEqual((c[0]["origen"], c[0]["monto"], c[0]["pct"], c[0]["pendiente"]), ("individual", 4 * self.precio, 25.0, 3 * self.precio))
        self.assertEqual((a[0]["origen"], a[0]["monto"], a[0]["pct"]), ("equipo", 10 * self.precio, 10.0))

    def test_recepcionista_sin_objetivo_ve_lista_vacia(self):
        self.assertEqual(self.carlos.get("/api/mi/rendimiento").get_json()["objetivos"], [])

    def test_aviso_de_felicitacion_solo_al_cruzar_el_100(self):
        self.objetivo("dia", str(2 * self.precio), usuario=str(self.ids["carlos"]))
        self.assertEqual(self.vender(self.carlos, 1).get_json()["metas_logradas"], [])
        logro = self.vender(self.carlos, 1).get_json()["metas_logradas"]
        self.assertEqual([m["periodo"] for m in logro], ["Día"])
        self.assertEqual(self.vender(self.carlos, 1).get_json()["metas_logradas"], [])  # ya estaba cumplida
        self.assertTrue(self.carlos.get("/api/mi/rendimiento").get_json()["objetivos"][0]["cumplido"])

    def test_historial_conserva_cada_cambio_y_no_reescribe_el_pasado(self):
        self.objetivo("mes", "1000", usuario=str(self.ids["ana"]))
        with pos.app.app_context():
            o = pos.Objetivo.query.first()
            oid = o.id
        self.admin.post(f"/objetivos/{oid}/editar", data={"monto": "2000", "nota": "subió"})
        self.admin.post(f"/objetivos/{oid}/estado")
        self.admin.post(f"/objetivos/{oid}/estado")
        h = self.admin.get(f"/api/objetivos/{oid}/historial").get_json()["historial"]
        self.assertEqual([x["accion"] for x in h], ["Reactivado", "Desactivado", "Modificado", "Creado"])
        self.assertEqual((h[2]["anterior"], h[2]["nuevo"], h[2]["nota"]), (1000, 2000, "subió"))
        with pos.app.app_context():
            o = pos.db.session.get(pos.Objetivo, oid)
            self.assertIsNone(pos.monto_vigente(o, datetime(2000, 1, 1)))  # antes de existir
            primero = o.historial[0].fecha
            self.assertEqual(pos.monto_vigente(o, primero), 1000)  # lo que regía al crearse
            self.assertEqual(pos.monto_vigente(o, pos.ahora_co() + timedelta(seconds=5)), 2000)

    def test_objetivo_desactivado_no_aplica_y_no_se_duplica(self):
        self.objetivo("dia", "5000", usuario=str(self.ids["ana"]))
        self.assertIn("Ya existe", self._flash(self.objetivo("dia", "9000", usuario=str(self.ids["ana"]))))
        with pos.app.app_context():
            oid = pos.Objetivo.query.first().id
        self.admin.post(f"/objetivos/{oid}/estado")
        self.assertEqual(self.ana.get("/api/mi/rendimiento").get_json()["objetivos"], [])
        self.objetivo("dia", "9000", usuario=str(self.ids["ana"]))  # reactiva la misma fila
        with pos.app.app_context():
            self.assertEqual(pos.Objetivo.query.count(), 1)
            o = pos.Objetivo.query.first()
            self.assertEqual((o.monto, o.activo), (9000, True))

    def test_validaciones(self):
        for datos in [{"periodo": "año", "monto": "100"}, {"periodo": "dia", "monto": "0"}, {"periodo": "dia", "monto": "-5"},
                      {"periodo": "dia", "monto": "abc"}, {"periodo": "dia", "monto": "inf"}, {"periodo": "dia", "monto": "99999999999999"},
                      {"periodo": "dia", "monto": "100", "usuario": "99999"}]:
            r = self.admin.post("/objetivos", data=datos)
            self.assertEqual(r.status_code, 302, datos)
        with pos.app.app_context():
            self.assertEqual(pos.Objetivo.query.count(), 0)

    def _flash(self, resp):
        with self.admin.session_transaction() as s:
            return " ".join(m for _, m in s.get("_flashes", []))


class TestPanelAdministrador(Base):
    def setUp(self):
        super().setUp()
        self.vender(self.carlos, 3)
        self.vender(self.ana, 1)
        self.vender(self.ana, 1)
        self.objetivo("mes", str(10 * self.precio), usuario="")

    def test_tabla_comparativa_con_datos_reales(self):
        d = self.admin.get("/api/equipo?periodo=mes").get_json()
        filas = {e["id"]: e for e in d["empleados"]}
        c, a = filas[self.ids["carlos"]], filas[self.ids["ana"]]
        self.assertEqual((c["dia"], c["semana"], c["mes"], c["transacciones"], c["ticket"]), (3 * self.precio,) * 3 + (1, 3 * self.precio))
        self.assertEqual((a["mes"], a["transacciones"], a["ticket"]), (2 * self.precio, 2, self.precio))
        self.assertEqual(c["objetivo"]["pct"], 30.0)
        self.assertEqual(d["empleados"][0]["id"], self.ids["carlos"])  # ordenado por ventas
        self.assertEqual(d["resumen"], {"total": 5 * self.precio, "transacciones": 3, "ticket": round(5 * self.precio / 3), "lider": "Carlos M."})

    def test_filtros_de_empleado_periodo_y_fechas(self):
        solo = self.admin.get(f"/api/equipo?periodo=dia&usuarios={self.ids['ana']}").get_json()["empleados"]
        self.assertEqual([e["id"] for e in solo], [self.ids["ana"]])
        ayer = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")
        self.assertEqual(self.admin.get(f"/api/equipo?periodo=dia&fecha={ayer}").get_json()["resumen"]["total"], 0)
        hoy = datetime.now().strftime("%Y-%m-%d")
        r = self.admin.get(f"/api/equipo?periodo=rango&desde={hoy}&hasta={hoy}").get_json()
        self.assertEqual(r["resumen"]["total"], 5 * self.precio)
        self.assertTrue(all(e["objetivo"] is None for e in r["empleados"]))
        self.assertEqual(self.admin.get("/api/equipo?periodo=rango&desde=2026-12-10&hasta=2026-12-01").status_code, 400)
        self.assertEqual(self.admin.get("/api/equipo?periodo=siglo").status_code, 400)

    def test_admin_ve_el_historial_de_cualquier_empleado(self):
        d = self.admin.get(f"/api/equipo/{self.ids['ana']}/ventas").get_json()
        self.assertEqual((d["cantidad"], d["total"]), (2, 2 * self.precio))
        self.assertEqual(self.admin.get(f"/api/equipo/{self.ids['ana']}/rendimiento").get_json()["usuario"]["nombre"], "Ana Pérez")
        self.assertEqual(self.admin.get("/api/equipo/99999/rendimiento").status_code, 404)

    def test_cumplimiento_en_tiempo_real(self):
        d = self.admin.get("/api/objetivos/cumplimiento").get_json()
        c = next(e for e in d["empleados"] if e["id"] == self.ids["carlos"])
        self.assertEqual(c["metas"]["mes"]["pct"], 30.0)
        self.assertIsNone(c["metas"]["dia"])

    def test_historial_paginado_y_filtrado(self):
        for _ in range(25):
            self.vender(self.carlos)
        p1 = self.carlos.get("/api/mi/ventas").get_json()
        p2 = self.carlos.get("/api/mi/ventas?pagina=2").get_json()
        self.assertEqual((len(p1["ventas"]), p1["paginas"], p1["cantidad"]), (20, 2, 26))
        self.assertEqual(len(p2["ventas"]), 6)
        self.assertEqual(self.carlos.get("/api/mi/ventas?desde=2000-01-01&hasta=2000-01-02").get_json()["cantidad"], 0)


class TestUsuarios(Base):
    def test_crear_editar_y_cambiar_clave(self):
        self.admin.post("/usuarios", data={"nombre": "Luis", "usuario": "Luis", "clave": "secreta1", "rol": "Recepcionista"})
        luis = cliente("luis", "secreta1")
        self.assertEqual(luis.get("/usuarios").status_code, 403)
        with pos.app.app_context():
            uid = pos.Usuario.query.filter_by(usuario="luis").first().id
        self.admin.post(f"/usuarios/{uid}/editar", data={"nombre": "Luis G.", "usuario": "luisg", "rol": "Administrador", "clave": "nuevaclave"})
        self.assertEqual(cliente("luisg", "nuevaclave").get("/usuarios").status_code, 200)  # ahora es admin
        self.admin.post(f"/usuarios/{uid}/editar", data={"nombre": "Luis G.", "usuario": "luisg", "rol": "Recepcionista", "clave": ""})
        self.assertEqual(cliente("luisg", "nuevaclave").get("/usuarios").status_code, 403)  # clave intacta, rol cambió

    def test_no_permite_usuario_repetido_ni_clave_corta(self):
        self.admin.post(f"/usuarios/{self.ids['ana']}/editar", data={"nombre": "Ana", "usuario": "carlos", "rol": "Recepcionista"})
        self.admin.post(f"/usuarios/{self.ids['ana']}/editar", data={"nombre": "Ana", "usuario": "ana", "rol": "Recepcionista", "clave": "123"})
        with pos.app.app_context():
            self.assertEqual(db.session.get(pos.Usuario, self.ids["ana"]).usuario, "ana")
            self.assertTrue(db.session.get(pos.Usuario, self.ids["ana"]).check_clave("clave123"))

    def test_desactivar_cierra_la_sesion_abierta(self):
        self.assertEqual(self.ana.get("/api/mi/rendimiento").status_code, 200)
        self.admin.post(f"/usuarios/{self.ids['ana']}/estado")
        self.assertEqual(self.ana.get("/api/mi/rendimiento").status_code, 302)
        self.assertEqual(self.ana.post("/api/ventas", json={"items": []}).status_code, 302)
        r = pos.app.test_client().post("/login", data={"usuario": "ana", "clave": "clave123"})
        self.assertEqual(r.status_code, 200)  # vuelve al formulario con error

    def test_no_se_elimina_quien_ya_vendio_pero_si_quien_no(self):
        self.vender(self.ana)
        self.admin.post(f"/usuarios/{self.ids['ana']}/eliminar")
        with pos.app.app_context():
            self.assertIsNotNone(db.session.get(pos.Usuario, self.ids["ana"]))
        self.admin.post("/usuarios", data={"nombre": "Temp", "usuario": "temp", "clave": "123456", "rol": "Recepcionista"})
        with pos.app.app_context():
            tid = pos.Usuario.query.filter_by(usuario="temp").first().id
        self.objetivo("dia", "5000", usuario=str(tid))
        self.admin.post(f"/usuarios/{tid}/eliminar")
        with pos.app.app_context():
            self.assertIsNone(db.session.get(pos.Usuario, tid))
            self.assertEqual(pos.Objetivo.query.filter_by(usuario_id=tid).count(), 0)

    def test_siempre_queda_un_administrador_activo(self):
        with pos.app.app_context():
            pos.Usuario.query.filter_by(usuario="admin2").update({"activo": False})
            db.session.commit()
        otro = self.ids["admin2"]
        self.admin.post(f"/usuarios/{self.ids['admin']}/estado")  # no puede desactivarse a sí mismo
        self.admin.post(f"/usuarios/{self.ids['admin']}/eliminar")
        self.admin.post(f"/usuarios/{self.ids['admin']}/editar", data={"nombre": "Administrador", "usuario": "admin", "rol": "Recepcionista"})
        with pos.app.app_context():
            u = db.session.get(pos.Usuario, self.ids["admin"])
            self.assertEqual((u.rol, u.activo), (pos.ROL_ADMIN, True))
        # con otro admin activo sí se puede degradar a uno de los dos
        with pos.app.app_context():
            pos.Usuario.query.filter_by(usuario="admin2").update({"activo": True})
            db.session.commit()
        self.admin.post(f"/usuarios/{otro}/editar", data={"nombre": "Admin Dos", "usuario": "admin2", "rol": "Recepcionista"})
        with pos.app.app_context():
            self.assertEqual(db.session.get(pos.Usuario, otro).rol, pos.ROL_RECEPCIONISTA)
        # y entonces el que queda no se puede degradar
        self.admin.post(f"/usuarios/{self.ids['admin']}/editar", data={"nombre": "Administrador", "usuario": "admin", "rol": "Recepcionista"})
        with pos.app.app_context():
            self.assertEqual(db.session.get(pos.Usuario, self.ids["admin"]).rol, pos.ROL_ADMIN)


class TestPaginas(Base):
    def test_las_paginas_cargan_y_el_menu_depende_del_rol(self):
        for url in ["/usuarios", "/objetivos", "/equipo", f"/equipo/{self.ids['ana']}", "/dashboard", "/", "/caja", "/pedidos"]:
            self.assertEqual(self.admin.get(url).status_code, 200, url)
        for url in ["/mi-rendimiento", "/", "/caja", "/pedidos", "/cocina", "/inventario"]:
            self.assertEqual(self.carlos.get(url).status_code, 200, url)
        menu_c = self.carlos.get("/").get_data(as_text=True)
        self.assertIn("/mi-rendimiento", menu_c)
        self.assertNotIn("/equipo", menu_c)
        self.assertNotIn("/objetivos", menu_c)
        self.assertIn("/objetivos", self.admin.get("/").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
