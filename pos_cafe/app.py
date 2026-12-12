import io
import os
import json
import math
from datetime import datetime, timedelta, timezone
from functools import wraps
from flask import Flask, render_template, jsonify, request, redirect, url_for, flash, abort, Response
from flask_sqlalchemy import SQLAlchemy
from flask_migrate import Migrate, upgrade as migrar, stamp
from sqlalchemy import inspect
from sqlalchemy.orm import selectinload
from sqlalchemy.exc import IntegrityError
from flask_login import LoginManager, UserMixin, login_user, logout_user, login_required, current_user
from werkzeug.security import generate_password_hash, check_password_hash

app = Flask(__name__)

def ahora_co():
    """Hora actual de Colombia (UTC-5, sin horario de verano), sin zona, para guardar en la base."""
    return datetime.now(timezone(timedelta(hours=-5))).replace(tzinfo=None)


EN_RENDER = bool(os.getenv("RENDER"))  # Render define esta variable automáticamente
SECRET_KEY = os.getenv("SECRET_KEY")
if not SECRET_KEY:
    if EN_RENDER:
        raise RuntimeError("Falta la variable de entorno SECRET_KEY en Render.")
    SECRET_KEY = "clave-solo-para-desarrollo-local"
app.config["SECRET_KEY"] = SECRET_KEY
db_url = os.getenv("DATABASE_URL", "sqlite:///pos_cafe.db")
# Forzar el driver psycopg2 (SQLAlchemy 2.1+ usaría psycopg v3 con "postgresql://")
for prefijo in ("postgres://", "postgresql://"):
    if db_url.startswith(prefijo):
        db_url = "postgresql+psycopg2://" + db_url[len(prefijo):]
        break
app.config["SQLALCHEMY_DATABASE_URI"] = db_url
if db_url.startswith("postgresql"):
    # Neon suspende la base cuando no hay actividad: revisa la conexión antes de usarla y recíclala
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {"pool_pre_ping": True, "pool_recycle": 280}
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["MAX_CONTENT_LENGTH"] = 8 * 1024 * 1024  # fotos de hasta 8 MB
db = SQLAlchemy(app)
migrate = Migrate(app, db, directory=os.path.join(os.path.dirname(os.path.abspath(__file__)), "migrations"),
                  render_as_batch=True)

login_manager = LoginManager(app)
login_manager.login_view = "login"
login_manager.login_message = "Inicia sesión para continuar."

IVA = 0.19
METODOS = ["Efectivo", "Tarjeta", "Nequi", "Daviplata", "Transferencia", "Pago mixto"]
TIPOS = ["Mesa", "Para llevar", "Domicilio"]
ROL_ADMIN, ROL_RECEPCIONISTA = "Administrador", "Recepcionista"
ROLES = [ROL_ADMIN, ROL_RECEPCIONISTA]
# Qué puede hacer cada rol. El control real está en los decoradores y en las consultas; esto es lo que se muestra en Usuarios.
PERMISOS = {
    ROL_ADMIN: ["Acceso completo al sistema", "Gestiona usuarios, roles y objetivos de venta",
                "Ve las ventas y estadísticas de todo el equipo", "Anula pedidos, administra productos e inventario"],
    ROL_RECEPCIONISTA: ["Vende en el punto de venta, caja, pedidos, cocina e inventario",
                        "Ve solo sus propias ventas, estadísticas e historial", "Consulta su objetivo y su avance",
                        "No ve ventas ni datos de otros empleados"],
}
# Períodos de los objetivos de ventas: clave -> etiqueta
PERIODOS = {"dia": "Día", "semana": "Semana", "quincena": "Quincena", "mes": "Mes"}
TIPOS_MOV = ["Ingreso", "Egreso", "Retiro"]
ESTADOS = ["Pendiente", "En preparación", "Listo", "Entregado", "Cancelado"]
SIGUIENTE = {"Pendiente": "En preparación", "En preparación": "Listo", "Listo": "Entregado"}
UNIDADES = ["g", "ml", "und"]
TIPOS_INV = ["Entrada", "Merma", "Ajuste"]  # los manuales; "Venta" y "Anulación" son automáticos
MIN_ATRASO = 15  # minutos para marcar un pedido como atrasado en cocina
METODOS_SIMPLES = [m for m in METODOS if m != "Pago mixto"]


# ======================= MODELOS =======================
class Usuario(UserMixin, db.Model):
    __tablename__ = "usuarios"
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), nullable=False)
    usuario = db.Column(db.String(40), unique=True, nullable=False)
    clave_hash = db.Column(db.String(255), nullable=False)
    rol = db.Column(db.String(20), default=ROL_RECEPCIONISTA)
    activo = db.Column(db.Boolean, default=True)

    @property
    def is_active(self):
        return self.activo

    @property
    def es_admin(self):
        return self.rol == ROL_ADMIN

    def set_clave(self, clave):
        self.clave_hash = generate_password_hash(clave)

    def check_clave(self, clave):
        return check_password_hash(self.clave_hash, clave)


categoria_adicional = db.Table(
    "categoria_adicional",
    db.Column("categoria_id", db.Integer, db.ForeignKey("categorias.id"), primary_key=True),
    db.Column("adicional_id", db.Integer, db.ForeignKey("adicionales.id"), primary_key=True),
)


class Categoria(db.Model):
    __tablename__ = "categorias"
    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(30), unique=True, nullable=False)
    nombre = db.Column(db.String(60), nullable=False)
    orden = db.Column(db.Integer, default=0)
    adicionales = db.relationship("Adicional", secondary=categoria_adicional, order_by="Adicional.id")


class Adicional(db.Model):
    """Extras que se pueden sumar a un producto: shot de espresso, leche de almendras..."""
    __tablename__ = "adicionales"
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(60), nullable=False)
    precio = db.Column(db.Integer, default=0)
    activo = db.Column(db.Boolean, default=True)
    insumo_id = db.Column(db.Integer, db.ForeignKey("insumos.id"))  # lo que gasta del inventario
    insumo_cantidad = db.Column(db.Float, default=0)
    insumo = db.relationship("Insumo")


class Variante(db.Model):
    """Tamaños o versiones de un producto. extra = lo que se suma al precio base."""
    __tablename__ = "variantes"
    id = db.Column(db.Integer, primary_key=True)
    producto_id = db.Column(db.Integer, db.ForeignKey("productos.id"), nullable=False)
    nombre = db.Column(db.String(40), nullable=False)
    extra = db.Column(db.Integer, default=0)
    factor = db.Column(db.Float, default=1, server_default="1")  # multiplica la receta: Grande = 1.5
    orden = db.Column(db.Integer, default=0)


class Producto(db.Model):
    __tablename__ = "productos"
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), nullable=False)
    precio = db.Column(db.Integer, nullable=False)  # pesos, IVA incluido
    emoji = db.Column(db.String(10), default="☕")
    codigo = db.Column(db.String(40))
    activo = db.Column(db.Boolean, default=True)
    categoria_id = db.Column(db.Integer, db.ForeignKey("categorias.id"))
    categoria = db.relationship("Categoria")
    variantes = db.relationship("Variante", order_by="Variante.orden", cascade="all, delete-orphan")
    receta = db.relationship("RecetaItem", cascade="all, delete-orphan")
    imagen_v = db.Column(db.Integer)  # versión de la foto; vacío = sin foto
    imagen_obj = db.relationship("ProductoImagen", uselist=False, cascade="all, delete-orphan")
    # Stock propio del producto (unidades). Solo cuenta si controla_stock está activo; es aparte del stock de insumos.
    controla_stock = db.Column(db.Boolean, default=False, server_default=db.false(), nullable=False)
    stock = db.Column(db.Integer, default=0, server_default="0", nullable=False)
    stock_minimo = db.Column(db.Integer, default=0, server_default="0", nullable=False)

    @property
    def stock_bajo(self):
        return bool(self.controla_stock) and self.stock <= self.stock_minimo

    @property
    def costo(self):
        return round(sum(r.cantidad * (r.insumo.costo_unitario or 0) for r in self.receta))

    def adicionales_permitidos(self):
        return [a for a in self.categoria.adicionales if a.activo]

    def to_dict(self):
        return {"id": self.id, "nombre": self.nombre, "precio": self.precio,
                "emoji": self.emoji, "codigo": self.codigo or "", "categoria": self.categoria.slug,
                "imagen": url_for("producto_imagen", pid=self.id, v=self.imagen_v) if self.imagen_v else None,
                "stock": self.stock if self.controla_stock else None,  # None = no se controla
                "stock_minimo": self.stock_minimo if self.controla_stock else None,
                "variantes": [{"id": v.id, "nombre": v.nombre, "extra": v.extra} for v in self.variantes],
                "adicionales": [a.id for a in self.adicionales_permitidos()]}


class ProductoImagen(db.Model):
    """Foto del producto, guardada aparte para no cargarla al listar productos."""
    __tablename__ = "producto_imagenes"
    producto_id = db.Column(db.Integer, db.ForeignKey("productos.id"), primary_key=True)
    datos = db.Column(db.LargeBinary, nullable=False)


class Insumo(db.Model):
    """Ingredientes y materiales: café en grano, leche, vasos..."""
    __tablename__ = "insumos"
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(80), unique=True, nullable=False)
    unidad = db.Column(db.String(5), default="und")
    stock = db.Column(db.Float, default=0)
    stock_minimo = db.Column(db.Float, default=0)
    costo_unitario = db.Column(db.Float, default=0)  # pesos por unidad (por g, por ml o por und)
    activo = db.Column(db.Boolean, default=True)

    @property
    def bajo(self):
        return self.stock <= self.stock_minimo


class RecetaItem(db.Model):
    """Cuánto de cada insumo gasta UNA unidad de un producto."""
    __tablename__ = "receta_items"
    id = db.Column(db.Integer, primary_key=True)
    producto_id = db.Column(db.Integer, db.ForeignKey("productos.id"), nullable=False)
    insumo_id = db.Column(db.Integer, db.ForeignKey("insumos.id"), nullable=False)
    cantidad = db.Column(db.Float, nullable=False)
    insumo = db.relationship("Insumo")


class MovimientoInventario(db.Model):
    __tablename__ = "movimientos_inventario"
    id = db.Column(db.Integer, primary_key=True)
    insumo_id = db.Column(db.Integer, db.ForeignKey("insumos.id"), nullable=False)
    insumo = db.relationship("Insumo")
    tipo = db.Column(db.String(20))  # Entrada, Merma, Ajuste, Venta, Anulación
    cantidad = db.Column(db.Float)  # positivo suma, negativo resta
    stock_resultante = db.Column(db.Float)
    nota = db.Column(db.String(150))
    venta_id = db.Column(db.Integer, db.ForeignKey("ventas.id"))
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    usuario = db.relationship("Usuario")
    fecha = db.Column(db.DateTime, default=ahora_co)


class MovimientoProducto(db.Model):
    """Historial del stock propio de cada producto (entradas, mermas, ajustes, ventas y anulaciones)."""
    __tablename__ = "movimientos_producto"
    id = db.Column(db.Integer, primary_key=True)
    producto_id = db.Column(db.Integer, db.ForeignKey("productos.id"), nullable=False)
    producto = db.relationship("Producto")
    tipo = db.Column(db.String(20))  # Entrada, Merma, Ajuste, Venta, Anulación
    cantidad = db.Column(db.Integer)  # positivo suma, negativo resta
    stock_resultante = db.Column(db.Integer)
    nota = db.Column(db.String(150))
    venta_id = db.Column(db.Integer, db.ForeignKey("ventas.id"))
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    usuario = db.relationship("Usuario")
    fecha = db.Column(db.DateTime, default=ahora_co)


class CajaSesion(db.Model):
    __tablename__ = "caja_sesiones"
    id = db.Column(db.Integer, primary_key=True)
    abierta_en = db.Column(db.DateTime, default=ahora_co)
    abierta_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    abierta_por = db.relationship("Usuario", foreign_keys=[abierta_por_id])
    fondo_inicial = db.Column(db.Integer, default=0)
    cerrada_en = db.Column(db.DateTime)
    cerrada_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    cerrada_por = db.relationship("Usuario", foreign_keys=[cerrada_por_id])
    total_ventas = db.Column(db.Integer)
    efectivo_esperado = db.Column(db.Integer)
    efectivo_contado = db.Column(db.Integer)
    diferencia = db.Column(db.Integer)
    observaciones = db.Column(db.String(255))
    movimientos = db.relationship("MovimientoCaja", backref="caja", order_by="MovimientoCaja.fecha")

    @property
    def abierta(self):
        return self.cerrada_en is None


class MovimientoCaja(db.Model):
    __tablename__ = "movimientos_caja"
    id = db.Column(db.Integer, primary_key=True)
    caja_id = db.Column(db.Integer, db.ForeignKey("caja_sesiones.id"), nullable=False)
    tipo = db.Column(db.String(20))  # Ingreso, Egreso, Retiro
    monto = db.Column(db.Integer, nullable=False)
    concepto = db.Column(db.String(150))
    fecha = db.Column(db.DateTime, default=ahora_co)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    usuario = db.relationship("Usuario")


class Venta(db.Model):
    __tablename__ = "ventas"
    __table_args__ = (db.Index("ix_ventas_usuario_fecha", "usuario_id", "fecha"),)
    id = db.Column(db.Integer, primary_key=True)
    fecha = db.Column(db.DateTime, default=ahora_co)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    usuario = db.relationship("Usuario", foreign_keys=[usuario_id])
    caja_id = db.Column(db.Integer, db.ForeignKey("caja_sesiones.id"))
    tipo = db.Column(db.String(20))
    metodo_pago = db.Column(db.String(20))
    bruto = db.Column(db.Integer)
    descuento_pct = db.Column(db.Float, default=0)
    total = db.Column(db.Integer)
    base = db.Column(db.Integer)
    iva = db.Column(db.Integer)
    recibido = db.Column(db.Integer)
    cambio = db.Column(db.Integer)
    nota = db.Column(db.String(255))
    referencia = db.Column(db.String(60))  # mesa, nombre del cliente o dirección
    estado = db.Column(db.String(20), default="Pendiente")
    preparando_en = db.Column(db.DateTime)
    listo_en = db.Column(db.DateTime)
    entregado_en = db.Column(db.DateTime)
    cancelado_en = db.Column(db.DateTime)
    cancelado_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    token = db.Column(db.String(40), unique=True, index=True)  # evita registrar dos veces la misma venta (doble clic, reintento)

    def to_pedido(self, con_dinero=True):
        """con_dinero=False es lo que ve la cocina o quien no es dueño de la venta: sin total, método ni vendedor."""
        return {"id": self.id, "hora": self.fecha.strftime("%I:%M %p").lower(), "fecha": self.fecha.isoformat(),
                "listo_en": self.listo_en.isoformat() if self.listo_en else None,
                "referencia": self.referencia or "", "tipo": self.tipo, "estado": self.estado,
                "nota": self.nota or "", "total": self.total if con_dinero else None,
                "metodo": self.metodo_pago if con_dinero else None,
                "cajero": (self.usuario.nombre if self.usuario else "") if con_dinero else "",
                "items": [{"nombre": d.nombre, "cantidad": d.cantidad,
                           "detalle": ", ".join(x for x in [d.variante, d.adicionales and "+ " + d.adicionales.replace(", ", ", + ")] if x)}
                          for d in self.detalles]}
    detalles = db.relationship("VentaDetalle", backref="venta", cascade="all, delete-orphan")
    pagos = db.relationship("PagoVenta", backref="venta", cascade="all, delete-orphan")


class PagoVenta(db.Model):
    """Cada venta tiene uno o varios pagos (varios = pago mixto)."""
    __tablename__ = "pagos_venta"
    id = db.Column(db.Integer, primary_key=True)
    venta_id = db.Column(db.Integer, db.ForeignKey("ventas.id"), nullable=False)
    metodo = db.Column(db.String(20), nullable=False)
    monto = db.Column(db.Integer, nullable=False)


class PedidoSuspendido(db.Model):
    """Orden guardada para cobrar después (ej: una mesa que sigue pidiendo)."""
    __tablename__ = "pedidos_suspendidos"
    id = db.Column(db.Integer, primary_key=True)
    referencia = db.Column(db.String(60))
    fecha = db.Column(db.DateTime, default=ahora_co)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    usuario = db.relationship("Usuario")
    datos = db.Column(db.Text, nullable=False)  # JSON con items, descuento, nota y tipo


class VentaDetalle(db.Model):
    __tablename__ = "venta_detalles"
    id = db.Column(db.Integer, primary_key=True)
    venta_id = db.Column(db.Integer, db.ForeignKey("ventas.id"), nullable=False)
    producto_id = db.Column(db.Integer, db.ForeignKey("productos.id"), nullable=False)
    nombre = db.Column(db.String(100))
    variante = db.Column(db.String(40))
    adicionales = db.Column(db.String(255))  # nombres separados por coma, para cocina y recibo
    cantidad = db.Column(db.Integer)
    precio_unitario = db.Column(db.Integer)  # precio base + variante + adicionales
    subtotal = db.Column(db.Integer)


class Objetivo(db.Model):
    """Meta de ventas por período. usuario_id vacío = meta general: aplica a cada integrante del equipo
    que no tenga una meta propia para ese período. Hay una sola fila por (alcance, período)."""
    __tablename__ = "objetivos"
    id = db.Column(db.Integer, primary_key=True)
    periodo = db.Column(db.String(10), nullable=False)  # dia, semana, quincena, mes
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    usuario = db.relationship("Usuario", foreign_keys=[usuario_id])
    monto = db.Column(db.Integer, nullable=False)
    activo = db.Column(db.Boolean, default=True, nullable=False)
    creado_por_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))
    creado_en = db.Column(db.DateTime, default=ahora_co)
    historial = db.relationship("ObjetivoHistorial", backref="objetivo", cascade="all, delete-orphan",
                                order_by="ObjetivoHistorial.id")

    @property
    def alcance(self):
        return self.usuario.nombre if self.usuario else "Todo el equipo"


class ObjetivoHistorial(db.Model):
    """Cada creación o cambio de una meta. Guarda el estado resultante para saber qué meta regía en cualquier fecha."""
    __tablename__ = "objetivos_historial"
    id = db.Column(db.Integer, primary_key=True)
    objetivo_id = db.Column(db.Integer, db.ForeignKey("objetivos.id"), nullable=False)
    fecha = db.Column(db.DateTime, default=ahora_co, nullable=False)
    usuario_id = db.Column(db.Integer, db.ForeignKey("usuarios.id"))  # quién hizo el cambio
    usuario = db.relationship("Usuario", foreign_keys=[usuario_id])
    accion = db.Column(db.String(20), nullable=False)  # Creado, Modificado, Desactivado, Reactivado
    monto_anterior = db.Column(db.Integer)
    monto_nuevo = db.Column(db.Integer, nullable=False)
    activo_nuevo = db.Column(db.Boolean, default=True, nullable=False)
    nota = db.Column(db.String(150))


# ======================= UTILIDADES =======================
@login_manager.user_loader
def cargar_usuario(uid):
    u = db.session.get(Usuario, int(uid))
    # Un usuario desactivado pierde la sesión en la siguiente petición, no solo al volver a entrar
    return u if u and u.activo else None


def admin_requerido(f):
    @wraps(f)
    def wrapper(*a, **kw):
        if not current_user.is_authenticated or not current_user.es_admin:
            abort(403)
        return f(*a, **kw)
    return wrapper


def caja_actual():
    return CajaSesion.query.filter(CajaSesion.cerrada_en.is_(None)).first()


def monto(valor):
    try:
        n = int(float(str(valor).replace(".", "").replace(",", "") or 0))
    except (ValueError, OverflowError):  # "abc", "nan", "inf"
        return None
    return n if n >= 0 else None


def resumen_caja(caja):
    ventas = Venta.query.filter(Venta.caja_id == caja.id, Venta.estado != "Cancelado").all()
    por_metodo = {m: 0 for m in METODOS_SIMPLES}
    for v in ventas:
        for pg in v.pagos:
            por_metodo[pg.metodo] = por_metodo.get(pg.metodo, 0) + pg.monto
    mov = {t: sum(m.monto for m in caja.movimientos if m.tipo == t) for t in TIPOS_MOV}
    esperado = caja.fondo_inicial + por_metodo["Efectivo"] + mov["Ingreso"] - mov["Egreso"] - mov["Retiro"]
    return {"ventas": len(ventas), "total": sum(v.total for v in ventas),
            "por_metodo": {k: v for k, v in por_metodo.items() if v}, "mov": mov, "esperado": esperado}


@app.template_filter("cop")
def cop(n):
    return "$" + f"{int(n or 0):,}".replace(",", ".")


@app.context_processor
def contexto():
    if not current_user.is_authenticated:
        return {"caja_actual": None, "insumos_bajos": 0}
    bajos = Insumo.query.filter(Insumo.activo.is_(True), Insumo.stock <= Insumo.stock_minimo).count()
    bajos += Producto.query.filter(Producto.activo.is_(True), Producto.controla_stock.is_(True),
                                   Producto.stock <= Producto.stock_minimo).count()
    return {"caja_actual": caja_actual(), "insumos_bajos": bajos}


# ======================= AUTENTICACIÓN =======================
# ======================= APP INSTALABLE (PWA) =======================
@app.get("/manifest.webmanifest")
def manifest():
    """Datos para instalar b´coffe en el celular, la tablet o el computador sin pasar por una tienda de apps."""
    icono = lambda f, tam, uso: {"src": url_for("static", filename="icons/" + f), "sizes": tam, "type": "image/png", "purpose": uso}
    datos = {
        "id": "/", "name": "b´coffe", "short_name": "b´coffe", "lang": "es-CO",
        "description": "Punto de venta para cafetería: ventas, cocina, caja e inventario.",
        "start_url": "/", "scope": "/", "display": "standalone", "orientation": "any",
        "background_color": "#111111", "theme_color": "#111111", "categories": ["business", "productivity"],
        "icons": [icono("icon-192.png", "192x192", "any"), icono("icon-512.png", "512x512", "any"),
                  icono("icon-maskable-512.png", "512x512", "maskable")],
        "shortcuts": [{"name": "Caja", "url": "/caja"}, {"name": "Cocina", "url": "/cocina"},
                      {"name": "Pedidos", "url": "/pedidos"}],
    }
    r = Response(json.dumps(datos, ensure_ascii=False), mimetype="application/manifest+json")
    r.headers["Cache-Control"] = "no-cache"
    return r


@app.get("/sw.js")
def service_worker():
    """Se sirve desde la raíz para que controle toda la app, y sin caché para que las actualizaciones lleguen."""
    ruta = os.path.join(app.static_folder, "sw.js")
    with open(ruta, encoding="utf-8") as f:
        r = Response(f.read(), mimetype="text/javascript")
    r.headers["Cache-Control"] = "no-cache"
    r.headers["Service-Worker-Allowed"] = "/"
    return r


@app.get("/offline")
def sin_conexion():
    return render_template("offline.html")


@app.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("pos"))
    if request.method == "POST":
        u = Usuario.query.filter_by(usuario=request.form.get("usuario", "").strip().lower()).first()
        if u and u.activo and u.check_clave(request.form.get("clave", "")):
            login_user(u)
            return redirect(request.args.get("next") or url_for("pos"))
        flash("Usuario o contraseña incorrectos.", "error")
    return render_template("login.html")


@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("login"))


# ======================= PUNTO DE VENTA =======================
@app.route("/")
@login_required
def pos():
    return render_template("pos.html", activo="pos")


@app.get("/api/catalogo")
@login_required
def catalogo():
    cats = Categoria.query.order_by(Categoria.orden).all()
    prods = Producto.query.filter_by(activo=True).order_by(Producto.id).all()
    siguiente = (db.session.query(db.func.max(Venta.id)).scalar() or 0) + 1
    adicionales = Adicional.query.filter_by(activo=True).all()
    return jsonify(categorias=[{"slug": c.slug, "nombre": c.nombre} for c in cats],
                   productos=[p.to_dict() for p in prods],
                   adicionales=[{"id": a.id, "nombre": a.nombre, "precio": a.precio} for a in adicionales],
                   siguiente_ticket=siguiente, suspendidos=PedidoSuspendido.query.count())


def armar_lineas(items):
    """Valida los items del carrito y calcula cada precio con los datos de la base. Devuelve (detalles, bruto) o un error."""
    detalles, bruto = [], 0
    for it in items:
        prod = db.session.get(Producto, int(it.get("id") or 0))
        cant = int(it.get("cantidad") or 0)
        if not prod or not prod.activo or cant <= 0:
            return None, "Producto inválido en la orden."
        precio, var_nombre = prod.precio, None
        if prod.variantes:
            var = next((v for v in prod.variantes if v.id == it.get("variante")), None)
            if not var:
                return None, f"Elige el tamaño de {prod.nombre}."
            precio += var.extra
            var_nombre = var.nombre
        permitidos = {a.id: a for a in prod.adicionales_permitidos()}
        adds = []
        for aid in it.get("adicionales") or []:
            if aid not in permitidos:
                return None, f"Adicional no válido para {prod.nombre}."
            adds.append(permitidos[aid])
            precio += permitidos[aid].precio
        sub = precio * cant
        bruto += sub
        detalles.append(VentaDetalle(producto_id=prod.id, nombre=prod.nombre, variante=var_nombre,
                                     adicionales=", ".join(a.nombre for a in adds) or None,
                                     cantidad=cant, precio_unitario=precio, subtotal=sub))
    return (detalles, bruto), None


def mover_inventario(insumo, cantidad, tipo, nota="", venta_id=None):
    """Suma (cantidad > 0) o resta (cantidad < 0) stock y deja el registro del movimiento."""
    insumo.stock = round((insumo.stock or 0) + cantidad, 3)
    db.session.add(MovimientoInventario(insumo_id=insumo.id, tipo=tipo, cantidad=round(cantidad, 3),
                                        stock_resultante=insumo.stock, nota=nota[:150], venta_id=venta_id,
                                        usuario_id=current_user.id if current_user.is_authenticated else None))


def stock_insuficiente(items):
    """Productos con stock controlado que no alcanzan para la orden (suma las líneas repetidas de un mismo producto).
    Bloquea la fila en PostgreSQL hasta el commit, para que dos cajeros no vendan la última unidad a la vez."""
    pedido = {}
    for it in items:
        pid = int(it.get("id") or 0)
        pedido[pid] = pedido.get(pid, 0) + int(it.get("cantidad") or 0)
    faltan = []
    for pid, cant in pedido.items():
        prod = db.session.get(Producto, pid, with_for_update=True)
        if prod and prod.controla_stock and prod.stock < cant:
            faltan.append(f"{prod.nombre}: " + ("agotado" if prod.stock <= 0 else f"solo quedan {prod.stock}"))
    return faltan


def mover_stock_producto(prod, cantidad, tipo, nota="", venta_id=None):
    """Suma (cantidad > 0) o resta (cantidad < 0) unidades del stock propio del producto y deja el movimiento."""
    prod.stock = (prod.stock or 0) + int(cantidad)
    db.session.add(MovimientoProducto(producto_id=prod.id, tipo=tipo, cantidad=int(cantidad),
                                      stock_resultante=prod.stock, nota=nota[:150], venta_id=venta_id,
                                      usuario_id=current_user.id if current_user.is_authenticated else None))


def consumo_de_venta(items):
    """Calcula cuánto gasta una orden de cada insumo: receta × tamaño × cantidad + adicionales."""
    gasto = {}
    for it in items:
        prod = db.session.get(Producto, int(it["id"]))
        var = next((v for v in prod.variantes if v.id == it.get("variante")), None)
        factor = var.factor if var and var.factor else 1
        for r in prod.receta:
            gasto[r.insumo] = gasto.get(r.insumo, 0) + r.cantidad * factor * it["cantidad"]
        for aid in it.get("adicionales") or []:
            a = db.session.get(Adicional, aid)
            if a and a.insumo:
                gasto[a.insumo] = gasto.get(a.insumo, 0) + (a.insumo_cantidad or 0) * it["cantidad"]
    return gasto


@app.post("/api/ventas")
@login_required
def crear_venta():
    caja = caja_actual()
    if not caja:
        return jsonify(error="La caja está cerrada. Ábrela para registrar ventas."), 409
    data = request.get_json(silent=True) or {}
    # El vendedor SIEMPRE es quien tiene la sesión abierta: cualquier "usuario" que llegue en el cuerpo se ignora.
    token = str(data.get("token") or "")[:40] or None
    if token:  # reintento o doble clic de una venta que ya se registró: devuelve esa misma venta
        previa = Venta.query.filter_by(token=token).first()
        if previa:
            return respuesta_venta_repetida(previa)
    items = data.get("items") or []
    if not items:
        return jsonify(error="La orden no tiene productos."), 400
    metodo = data.get("metodo_pago")
    if metodo not in METODOS:
        return jsonify(error="Método de pago no válido."), 400
    tipo = data.get("tipo") if data.get("tipo") in TIPOS else "Mesa"
    desc = min(100.0, max(0.0, float(data.get("descuento_pct") or 0)))

    res, err = armar_lineas(items)
    if err:
        return jsonify(error=err), 400
    detalles, bruto = res
    faltan = stock_insuficiente(items)
    if faltan:
        db.session.rollback()  # suelta el bloqueo de las filas
        return jsonify(error="Sin stock suficiente · " + "; ".join(faltan) + "."), 400
    total = round(bruto * (1 - desc / 100))
    base = round(total / (1 + IVA))
    venta = Venta(usuario_id=current_user.id, caja_id=caja.id, tipo=tipo, metodo_pago=metodo, token=token,
                  descuento_pct=desc, nota=(data.get("nota") or "")[:255], detalles=detalles,
                  referencia=(data.get("referencia") or "").strip()[:60] or None,
                  bruto=bruto, total=total, base=base, iva=total - base)

    if metodo == "Pago mixto":
        pagos = []
        for pg in data.get("pagos") or []:
            m, v = pg.get("metodo"), int(pg.get("monto") or 0)
            if m not in METODOS_SIMPLES or v < 0:
                return jsonify(error="Pago mixto con datos inválidos."), 400
            if v:
                pagos.append(PagoVenta(metodo=m, monto=v))
        if len(pagos) < 2:
            return jsonify(error="El pago mixto necesita al menos dos métodos."), 400
        if sum(p.monto for p in pagos) != total:
            return jsonify(error="La suma de los pagos no coincide con el total."), 400
        venta.pagos = pagos
    else:
        venta.pagos = [PagoVenta(metodo=metodo, monto=total)]
        if metodo == "Efectivo":
            recibido = int(data.get("recibido") or total)
            if recibido < total:
                return jsonify(error="El efectivo recibido no cubre el total."), 400
            venta.recibido, venta.cambio = recibido, recibido - total

    antes = progreso_objetivos(current_user.id)  # para saber si ESTA venta hace llegar a alguna meta al 100 %
    if data.get("suspendido_id"):
        sp = db.session.get(PedidoSuspendido, int(data["suspendido_id"]))
        if sp:
            db.session.delete(sp)
    db.session.add(venta)
    try:
        db.session.flush()  # para tener venta.id (y que la base rechace un token repetido)
        # Los insumos de la receta no bloquean la venta: si el stock queda negativo, se ve como alerta en Inventario.
        # El stock propio de un producto sí la bloquea (se verificó arriba).
        for insumo, cant in consumo_de_venta(items).items():
            mover_inventario(insumo, -cant, "Venta", f"Ticket #{venta.id:04d}", venta.id)
        # Igual para el stock propio de los productos que lo controlan (suma las líneas repetidas de un mismo producto)
        vendidas = {}
        for d in venta.detalles:
            vendidas[d.producto_id] = vendidas.get(d.producto_id, 0) + d.cantidad
        for pid, cant in vendidas.items():
            prod = db.session.get(Producto, pid)
            if prod and prod.controla_stock:
                mover_stock_producto(prod, -cant, "Venta", f"Ticket #{venta.id:04d}", venta.id)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        previa = Venta.query.filter_by(token=token).first() if token else None
        if previa:  # dos peticiones iguales llegaron a la vez: ganó la primera
            return respuesta_venta_repetida(previa)
        raise
    logradas = [o for o in progreso_objetivos(current_user.id)
                if o["vendido"] >= o["monto"] and not any(a["objetivo_id"] == o["objetivo_id"] and a["vendido"] >= a["monto"] for a in antes)]
    return jsonify(ok=True, ticket=venta.id, total=total, cambio=venta.cambio or 0, usuario_id=current_user.id,
                   metas_logradas=[{"objetivo_id": o["objetivo_id"], "inicio": o["inicio"], "periodo": o["etiqueta"],
                                    "monto": o["monto"]} for o in logradas]), 201


def respuesta_venta_repetida(venta):
    if venta.usuario_id != current_user.id:  # un token nunca debe servir para ver la venta de otro
        return jsonify(error="Token de venta no válido."), 409
    return jsonify(ok=True, ticket=venta.id, total=venta.total, cambio=venta.cambio or 0, repetida=True, metas_logradas=[]), 200


# ======================= COCINA Y PEDIDOS =======================
def inicio_hoy():
    return ahora_co().replace(hour=0, minute=0, second=0, microsecond=0)


@app.route("/cocina")
@login_required
def cocina():
    return render_template("cocina.html", activo="cocina", min_atraso=MIN_ATRASO)


@app.route("/pedidos")
@login_required
def pedidos():
    return render_template("pedidos.html", activo="pedidos", estados=ESTADOS)


def puede_ver_dinero(venta):
    """Solo el administrador y el vendedor de la venta ven sus montos; los demás (cocina) ven únicamente el pedido."""
    return current_user.es_admin or venta.usuario_id == current_user.id


@app.get("/api/pedidos")
@login_required
def api_pedidos():
    q = Venta.query.filter(Venta.fecha >= inicio_hoy())
    if request.args.get("activos"):  # lo que ve la cocina: todos los pedidos en curso, sin importes ajenos
        q = q.filter(Venta.estado.in_(["Pendiente", "En preparación", "Listo"]))
    else:  # lista de pedidos: un recepcionista solo ve los suyos (el filtro se aplica en la consulta)
        q = ventas_visibles(q)
        if request.args.get("estado") in ESTADOS:
            q = q.filter(Venta.estado == request.args["estado"])
    orden = Venta.fecha.asc() if request.args.get("activos") else Venta.fecha.desc()
    pedidos = [v.to_pedido(puede_ver_dinero(v)) for v in q.order_by(orden).all()]
    texto = (request.args.get("q") or "").strip().lower().lstrip("#")
    if texto:
        pedidos = [p for p in pedidos if texto in str(p["id"]).zfill(4) or texto in p["referencia"].lower()]
    return jsonify(pedidos=pedidos, ahora=ahora_co().isoformat())


@app.post("/api/pedidos/<int:vid>/estado")
@login_required
def cambiar_estado_pedido(vid):
    v = db.get_or_404(Venta, vid)
    nuevo = (request.get_json(silent=True) or {}).get("estado")
    ahora = ahora_co()
    if nuevo == "Cancelado":
        if not current_user.es_admin:
            return jsonify(error="Solo un administrador puede anular pedidos."), 403
        if v.estado == "Cancelado":
            return jsonify(error="El pedido ya está anulado."), 400
        v.cancelado_en, v.cancelado_por_id = ahora, current_user.id
        # Devuelve al inventario lo que se descontó con la venta
        for m in MovimientoInventario.query.filter_by(venta_id=v.id, tipo="Venta").all():
            mover_inventario(m.insumo, -m.cantidad, "Anulación", f"Ticket #{v.id:04d}", v.id)
        for m in MovimientoProducto.query.filter_by(venta_id=v.id, tipo="Venta").all():
            mover_stock_producto(m.producto, -m.cantidad, "Anulación", f"Ticket #{v.id:04d}", v.id)
    elif SIGUIENTE.get(v.estado) != nuevo:
        return jsonify(error=f"El pedido está en «{v.estado}» y no puede pasar a «{nuevo}»."), 409
    campo = {"En preparación": "preparando_en", "Listo": "listo_en", "Entregado": "entregado_en"}.get(nuevo)
    if campo:
        setattr(v, campo, ahora)
    v.estado = nuevo
    db.session.commit()
    return jsonify(ok=True, pedido=v.to_pedido(puede_ver_dinero(v)))


# ======================= PEDIDOS SUSPENDIDOS =======================
@app.get("/api/suspendidos")
@login_required
def listar_suspendidos():
    lista = PedidoSuspendido.query.order_by(PedidoSuspendido.fecha).all()
    return jsonify([{"id": p.id, "referencia": p.referencia, "hora": p.fecha.strftime("%I:%M %p"),
                     "usuario": p.usuario.nombre if p.usuario else "", "datos": json.loads(p.datos)} for p in lista])


@app.post("/api/suspendidos")
@login_required
def suspender():
    data = request.get_json(silent=True) or {}
    datos = data.get("datos") or {}
    if not datos.get("items"):
        return jsonify(error="No hay productos para suspender."), 400
    if armar_lineas(datos["items"])[1]:
        return jsonify(error="La orden tiene productos inválidos."), 400
    ref = (data.get("referencia") or "").strip()[:60] or "Sin nombre"
    sp = PedidoSuspendido(referencia=ref, usuario_id=current_user.id, datos=json.dumps(datos))
    if data.get("id"):  # volver a suspender un pedido ya recuperado reemplaza el anterior
        viejo = db.session.get(PedidoSuspendido, int(data["id"]))
        if viejo:
            db.session.delete(viejo)
    db.session.add(sp)
    db.session.commit()
    return jsonify(ok=True, id=sp.id, total=PedidoSuspendido.query.count()), 201


@app.delete("/api/suspendidos/<int:sid>")
@login_required
def borrar_suspendido(sid):
    sp = db.get_or_404(PedidoSuspendido, sid)
    db.session.delete(sp)
    db.session.commit()
    return jsonify(ok=True, total=PedidoSuspendido.query.count())


@app.get("/api/ventas/hoy")
@login_required
def ventas_hoy():
    hoy = ahora_co().replace(hour=0, minute=0, second=0, microsecond=0)
    vs = ventas_visibles(Venta.query).filter(Venta.fecha >= hoy, Venta.estado != "Cancelado").all()
    return jsonify(cantidad=len(vs), total=sum(v.total for v in vs))


# ======================= DASHBOARD =======================
HORA_ABRE, HORA_CIERRA = 7, 19  # rango mínimo que muestra la gráfica por hora; se amplía si hay ventas fuera de él


def resumen_dia(inicio):
    """Totales de un día (de 00:00 a 23:59). Los pedidos anulados no cuentan como venta."""
    ventas = Venta.query.filter(Venta.fecha >= inicio, Venta.fecha < inicio + timedelta(days=1)).all()
    validas = [v for v in ventas if v.estado != "Cancelado"]
    total = sum(v.total or 0 for v in validas)
    return {"ventas": validas, "total": total, "pedidos": len(validas),
            "ticket": round(total / len(validas)) if validas else 0, "anulados": len(ventas) - len(validas)}


@app.route("/dashboard")
@login_required
@admin_requerido
def dashboard():
    return render_template("dashboard.html", activo="dashboard", hoy=inicio_hoy().date().isoformat())


@app.get("/api/dashboard")
@login_required
@admin_requerido
def api_dashboard():
    try:
        dia = datetime.strptime(request.args.get("fecha", ""), "%Y-%m-%d")
    except ValueError:
        dia = inicio_hoy()
    fin = dia + timedelta(days=1)
    hoy, anterior = resumen_dia(dia), resumen_dia(dia - timedelta(days=1))

    # Ventas por hora (se agrupa en Python para que funcione igual en SQLite y PostgreSQL)
    por_hora = {}
    for v in hoy["ventas"]:
        h = por_hora.setdefault(v.fecha.hour, {"total": 0, "pedidos": 0})
        h["total"] += v.total or 0
        h["pedidos"] += 1
    horas = sorted(por_hora)
    desde, hasta = min([HORA_ABRE] + horas), max([HORA_CIERRA] + horas)
    ventas_por_hora = [{"hora": h, "total": por_hora.get(h, {}).get("total", 0),
                        "pedidos": por_hora.get(h, {}).get("pedidos", 0)} for h in range(desde, hasta + 1)]

    # Productos más vendidos del día, por unidades
    unidades = db.func.sum(VentaDetalle.cantidad)
    filas = (db.session.query(VentaDetalle.producto_id, db.func.max(VentaDetalle.nombre), unidades)
             .join(Venta, Venta.id == VentaDetalle.venta_id)
             .filter(Venta.fecha >= dia, Venta.fecha < fin, Venta.estado != "Cancelado")
             .group_by(VentaDetalle.producto_id)
             .order_by(unidades.desc(), db.func.max(VentaDetalle.nombre)).limit(5).all())

    # Stock bajo: es el estado actual del inventario, no depende del día elegido
    bajos = Insumo.query.filter(Insumo.activo.is_(True), Insumo.stock <= Insumo.stock_minimo).all()
    bajos += Producto.query.filter(Producto.activo.is_(True), Producto.controla_stock.is_(True),
                                   Producto.stock <= Producto.stock_minimo).all()
    bajos.sort(key=lambda i: (i.stock / i.stock_minimo) if i.stock_minimo else i.stock)

    return jsonify(
        fecha=dia.date().isoformat(), es_hoy=dia == inicio_hoy(),
        total=hoy["total"], pedidos=hoy["pedidos"], ticket=hoy["ticket"], anulados=hoy["anulados"],
        anterior={"total": anterior["total"], "pedidos": anterior["pedidos"], "ticket": anterior["ticket"]},
        por_hora=ventas_por_hora,
        mas_vendidos=[{"nombre": n, "unidades": int(u)} for _, n, u in filas],
        stock_bajo={"cantidad": len(bajos),
                    "items": [{"nombre": i.nombre, "stock": round(i.stock, 1), "minimo": i.stock_minimo,
                               "unidad": getattr(i, "unidad", "und")} for i in bajos[:8]]})


# ======================= CAJA =======================
@app.route("/caja")
@login_required
def caja():
    c = caja_actual()
    cierres = CajaSesion.query.filter(CajaSesion.cerrada_en.isnot(None))
    if not current_user.es_admin:  # el historial de cierres es información administrativa: solo ve los que cerró él
        cierres = cierres.filter(CajaSesion.cerrada_por_id == current_user.id)
    historial = cierres.order_by(CajaSesion.cerrada_en.desc()).limit(20).all()
    return render_template("caja.html", activo="caja", caja=c, resumen=resumen_caja(c) if c else None,
                           historial=historial, tipos_mov=TIPOS_MOV)


@app.post("/caja/abrir")
@login_required
def abrir_caja():
    if caja_actual():
        flash("Ya hay una caja abierta.", "error")
        return redirect(url_for("caja"))
    fondo = monto(request.form.get("fondo"))
    if fondo is None:
        flash("Escribe un fondo inicial válido (0 o más).", "error")
        return redirect(url_for("caja"))
    db.session.add(CajaSesion(abierta_por_id=current_user.id, fondo_inicial=fondo))
    db.session.commit()
    flash(f"Caja abierta con un fondo de {cop(fondo)}.", "ok")
    return redirect(url_for("pos"))


@app.post("/caja/movimiento")
@login_required
def movimiento_caja():
    c = caja_actual()
    tipo, valor = request.form.get("tipo"), monto(request.form.get("monto"))
    concepto = request.form.get("concepto", "").strip()
    if not c or tipo not in TIPOS_MOV or not valor or not concepto:
        flash("Completa el tipo, el monto y el concepto del movimiento.", "error")
        return redirect(url_for("caja"))
    if tipo != "Ingreso" and valor > resumen_caja(c)["esperado"]:
        flash("No hay suficiente efectivo en caja para ese movimiento.", "error")
        return redirect(url_for("caja"))
    db.session.add(MovimientoCaja(caja_id=c.id, tipo=tipo, monto=valor, concepto=concepto[:150],
                                  usuario_id=current_user.id))
    db.session.commit()
    flash(f"{tipo} de {cop(valor)} registrado.", "ok")
    return redirect(url_for("caja"))


@app.post("/caja/cerrar")
@login_required
def cerrar_caja():
    c = caja_actual()
    contado = monto(request.form.get("contado"))
    if not c or contado is None:
        flash("Escribe el efectivo contado para cerrar la caja.", "error")
        return redirect(url_for("caja"))
    r = resumen_caja(c)
    c.cerrada_en, c.cerrada_por_id = ahora_co(), current_user.id
    c.total_ventas, c.efectivo_esperado, c.efectivo_contado = r["total"], r["esperado"], contado
    c.diferencia = contado - r["esperado"]
    c.observaciones = request.form.get("observaciones", "").strip()[:255]
    db.session.commit()
    d = c.diferencia
    flash("Caja cerrada sin diferencias." if d == 0 else
          f"Caja cerrada con un {'sobrante' if d > 0 else 'faltante'} de {cop(abs(d))}.", "ok" if d == 0 else "error")
    return redirect(url_for("caja"))


# ======================= PRODUCTOS =======================
def numero(valor, defecto=0.0):
    try:
        return float(str(valor).replace(",", ".")) if str(valor).strip() != "" else defecto
    except ValueError:
        return None


@app.route("/productos")
@login_required
@admin_requerido
def productos():
    cats = Categoria.query.order_by(Categoria.orden).all()
    lista = Producto.query.join(Categoria).order_by(Categoria.orden, Producto.nombre).all()
    return render_template("productos.html", activo="productos", categorias=cats, lista=lista,
                           adicionales=Adicional.query.order_by(Adicional.nombre).all(),
                           insumos=Insumo.query.filter_by(activo=True).order_by(Insumo.nombre).all())


def procesar_imagen(archivo):
    """Reduce la foto a 600 px como máximo y la guarda como JPEG liviano."""
    from PIL import Image, ImageOps
    img = ImageOps.exif_transpose(Image.open(archivo))
    if img.mode in ("RGBA", "LA", "P"):
        img = img.convert("RGBA")
        fondo = Image.new("RGB", img.size, (255, 255, 255))
        fondo.paste(img, mask=img.split()[-1])
        img = fondo
    else:
        img = img.convert("RGB")
    img.thumbnail((600, 600))
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=82, optimize=True)
    return buf.getvalue()


@app.route("/productos/<int:pid>/imagen")
@login_required
def producto_imagen(pid):
    img = db.session.get(ProductoImagen, pid)
    if not img:
        abort(404)
    r = Response(img.datos, mimetype="image/jpeg")
    r.headers["Cache-Control"] = "private, max-age=31536000, immutable"  # la URL cambia con ?v=
    return r


@app.errorhandler(413)
def archivo_muy_grande(_):
    flash("La imagen pesa más de 8 MB. Elige una más liviana.", "error")
    return redirect(request.referrer or url_for("productos"))


@app.route("/productos/nuevo", methods=["GET", "POST"])
@app.route("/productos/<int:pid>", methods=["GET", "POST"])
@login_required
@admin_requerido
def producto_form(pid=None):
    p = db.get_or_404(Producto, pid) if pid else Producto(activo=True)
    cats = Categoria.query.order_by(Categoria.orden).all()
    insumos = Insumo.query.filter_by(activo=True).order_by(Insumo.nombre).all()
    if request.method == "POST":
        f = request.form
        precio, cat = monto(f.get("precio")), db.session.get(Categoria, int(f.get("categoria") or 0))
        if not f.get("nombre", "").strip() or not precio or not cat:
            flash("El producto necesita nombre, categoría y un precio mayor que cero.", "error")
            return render_template("producto_form.html", activo="productos", p=p, categorias=cats, insumos=insumos)
        datos_img, archivo = None, request.files.get("imagen")
        if archivo and archivo.filename:
            try:
                datos_img = procesar_imagen(archivo)
            except Exception:
                flash("No pude leer esa imagen. Usa un archivo JPG, PNG o WEBP.", "error")
                return render_template("producto_form.html", activo="productos", p=p, categorias=cats, insumos=insumos)
        p.nombre, p.precio, p.categoria = f["nombre"].strip()[:100], precio, cat
        p.emoji, p.codigo = (f.get("emoji") or "☕").strip()[:10], f.get("codigo", "").strip()[:40] or None
        p.activo = f.get("activo") == "on"
        minimo = numero(f.get("stock_minimo"))
        nuevo_stock = numero(f.get("stock"))
        if minimo is None or nuevo_stock is None or minimo < 0 or nuevo_stock < 0:
            flash("El stock y el mínimo del producto deben ser números de cero en adelante.", "error")
            return render_template("producto_form.html", activo="productos", p=p, categorias=cats, insumos=insumos)
        if datos_img:
            if p.imagen_obj:
                p.imagen_obj.datos = datos_img
            else:
                p.imagen_obj = ProductoImagen(datos=datos_img)
            p.imagen_v = (p.imagen_v or 0) + 1
        elif f.get("quitar_imagen") == "on":
            p.imagen_obj, p.imagen_v = None, None
        # Variantes: se reemplazan por las del formulario
        p.variantes = []
        for i, (n, e, fa) in enumerate(zip(f.getlist("var_nombre"), f.getlist("var_extra"), f.getlist("var_factor"))):
            if n.strip():
                p.variantes.append(Variante(nombre=n.strip()[:40], extra=monto(e) or 0,
                                            factor=numero(fa, 1) or 1, orden=i))
        p.receta = []
        for iid, c in zip(f.getlist("rec_insumo"), f.getlist("rec_cantidad")):
            cant = numero(c)
            if iid and cant and cant > 0:
                p.receta.append(RecetaItem(insumo_id=int(iid), cantidad=cant))
        controla = f.get("controla_stock") == "on"
        era_nuevo = p.id is None
        p.controla_stock, p.stock_minimo = controla, int(minimo)
        if era_nuevo:
            p.stock = 0
        db.session.add(p)
        db.session.flush()
        if controla:  # el número que escribió es el conteo real: la diferencia queda como movimiento
            conteo = int(nuevo_stock)
            if conteo != (p.stock or 0):
                mover_stock_producto(p, conteo - (p.stock or 0), "Entrada" if era_nuevo else "Ajuste",
                                     "Stock inicial" if era_nuevo else f"Conteo al editar el producto: {conteo}")
        db.session.commit()
        flash(f"Producto {p.nombre} guardado.", "ok")
        return redirect(url_for("productos"))
    return render_template("producto_form.html", activo="productos", p=p, categorias=cats, insumos=insumos)


@app.post("/categorias")
@login_required
@admin_requerido
def crear_categoria():
    nombre = request.form.get("nombre", "").strip()
    slug = "".join(ch for ch in nombre.lower().replace(" ", "-") if ch.isalnum() or ch == "-")[:30]
    if not nombre or not slug or Categoria.query.filter_by(slug=slug).first():
        flash("Escribe un nombre de categoría que no exista.", "error")
    else:
        db.session.add(Categoria(nombre=nombre[:60], slug=slug, orden=Categoria.query.count()))
        db.session.commit()
        flash(f"Categoría {nombre} creada.", "ok")
    return redirect(url_for("productos"))


@app.post("/adicionales")
@login_required
@admin_requerido
def guardar_adicional():
    f = request.form
    a = db.session.get(Adicional, int(f["id"])) if f.get("id") else Adicional()
    precio, cant = monto(f.get("precio")), numero(f.get("insumo_cantidad"))
    if not f.get("nombre", "").strip() or precio is None or cant is None:
        flash("El adicional necesita nombre y precio.", "error")
        return redirect(url_for("productos"))
    a.nombre, a.precio, a.activo = f["nombre"].strip()[:60], precio, True
    a.insumo_id = int(f["insumo"]) if f.get("insumo") else None
    a.insumo_cantidad = cant or 0
    a_cats = [c for c in Categoria.query.all() if str(c.id) in f.getlist("categorias")]
    for c in Categoria.query.all():
        if c in a_cats and a not in c.adicionales:
            c.adicionales.append(a)
        if c not in a_cats and a in c.adicionales:
            c.adicionales.remove(a)
    db.session.add(a)
    db.session.commit()
    flash(f"Adicional {a.nombre} guardado.", "ok")
    return redirect(url_for("productos"))


# ======================= INVENTARIO =======================
@app.route("/inventario")
@login_required
def inventario():
    insumos = Insumo.query.filter_by(activo=True).order_by(Insumo.nombre).all()
    movs = MovimientoInventario.query.order_by(MovimientoInventario.fecha.desc()).limit(60).all()
    prods = Producto.query.filter_by(controla_stock=True).order_by(Producto.nombre).all()
    movs_prod = MovimientoProducto.query.order_by(MovimientoProducto.fecha.desc()).limit(60).all()
    return render_template("inventario.html", activo="inventario", insumos=insumos, movs=movs,
                           prods=prods, movs_prod=movs_prod, bajos_prod=sum(1 for q in prods if q.activo and q.stock_bajo),
                           unidades=UNIDADES, tipos=TIPOS_INV, bajos=sum(1 for i in insumos if i.bajo))


@app.post("/inventario/producto")
@login_required
def movimiento_producto():
    f = request.form
    q = db.session.get(Producto, int(f.get("producto") or 0))
    tipo, cant = f.get("tipo"), numero(f.get("cantidad"))
    if not q or not q.controla_stock or tipo not in TIPOS_INV or cant is None or cant != int(cant) \
            or (tipo != "Ajuste" and cant <= 0) or (tipo == "Ajuste" and cant < 0):
        flash("Revisa el producto, el tipo y la cantidad (en unidades enteras).", "error")
        return redirect(url_for("inventario"))
    cant, nota = int(cant), f.get("nota", "").strip()
    if tipo == "Entrada":
        mover_stock_producto(q, cant, tipo, nota or "Compra")
    elif tipo == "Merma":
        mover_stock_producto(q, -cant, tipo, nota or "Dañado o vencido")
    else:  # Ajuste: la cantidad es el conteo físico real
        mover_stock_producto(q, cant - q.stock, tipo, nota or f"Conteo físico: {cant}")
    db.session.commit()
    flash(f"{tipo} de {q.nombre} registrada. Stock actual: {q.stock} und.", "ok")
    return redirect(url_for("inventario"))


@app.post("/inventario/insumo")
@login_required
@admin_requerido
def guardar_insumo():
    f = request.form
    i = db.session.get(Insumo, int(f["id"])) if f.get("id") else None
    nombre = f.get("nombre", "").strip()[:80]
    minimo, costo = numero(f.get("stock_minimo")), numero(f.get("costo_unitario"))
    if not nombre or f.get("unidad") not in UNIDADES or minimo is None or costo is None or minimo < 0 or costo < 0:
        flash("Revisa el nombre, la unidad, el mínimo y el costo del insumo.", "error")
        return redirect(url_for("inventario"))
    otro = Insumo.query.filter_by(nombre=nombre).first()
    if otro and otro is not i:
        flash("Ya existe un insumo con ese nombre.", "error")
        return redirect(url_for("inventario"))
    if not i:
        i = Insumo(stock=0)
        db.session.add(i)
    i.nombre, i.unidad, i.stock_minimo, i.costo_unitario = nombre, f["unidad"], minimo, costo
    db.session.flush()
    inicial = numero(f.get("stock_inicial"))
    if not f.get("id") and inicial:
        mover_inventario(i, inicial, "Entrada", "Stock inicial")
    db.session.commit()
    flash(f"Insumo {nombre} guardado.", "ok")
    return redirect(url_for("inventario"))


@app.post("/inventario/movimiento")
@login_required
def movimiento_inventario():
    f = request.form
    i = db.session.get(Insumo, int(f.get("insumo") or 0))
    tipo, cant = f.get("tipo"), numero(f.get("cantidad"))
    if not i or tipo not in TIPOS_INV or cant is None or (tipo != "Ajuste" and cant <= 0) or (tipo == "Ajuste" and cant < 0):
        flash("Revisa el insumo, el tipo y la cantidad.", "error")
        return redirect(url_for("inventario"))
    nota = f.get("nota", "").strip()
    if tipo == "Entrada":
        mover_inventario(i, cant, tipo, nota or "Compra")
        costo = numero(f.get("costo_total"))
        if costo:  # actualiza el costo unitario con el de la última compra
            i.costo_unitario = round(costo / cant, 4)
    elif tipo == "Merma":
        mover_inventario(i, -cant, tipo, nota or "Desperdicio")
    else:  # Ajuste: la cantidad es el conteo físico real
        mover_inventario(i, cant - i.stock, tipo, nota or f"Conteo físico: {cant:g} {i.unidad}")
    db.session.commit()
    flash(f"{tipo} de {i.nombre} registrada. Stock actual: {i.stock:g} {i.unidad}.", "ok")
    return redirect(url_for("inventario"))


# ======================= RENDIMIENTO Y OBJETIVOS =======================
# La regla de oro: un recepcionista solo llega a SUS ventas. Por eso no hay ningún parámetro "usuario" en sus rutas
# (/api/mi/...) y, además, cada función que recibe un uid vuelve a comprobarlo (solo_si_es_suyo).
MAX_OBJETIVO = 10_000_000_000


def ventas_visibles(q):
    """Limita una consulta de Venta a lo que el usuario actual puede ver: todo (administrador) o solo lo suyo."""
    return q if current_user.es_admin else q.filter(Venta.usuario_id == current_user.id)


def solo_si_es_suyo(uid):
    if not current_user.es_admin and uid != current_user.id:
        abort(403)


def parse_fecha(txt):
    try:
        return datetime.strptime(txt or "", "%Y-%m-%d")
    except ValueError:
        return None


def ventana(periodo, dia):
    """(inicio, fin) del período que contiene a `dia`; fin es exclusivo. Semana de lunes a domingo,
    quincenas del 1 al 15 y del 16 al fin de mes."""
    d = datetime(dia.year, dia.month, dia.day)
    if periodo == "dia":
        return d, d + timedelta(days=1)
    if periodo == "semana":
        ini = d - timedelta(days=d.weekday())
        return ini, ini + timedelta(days=7)
    mes_siguiente = (d.replace(day=28) + timedelta(days=4)).replace(day=1)
    if periodo == "mes":
        return d.replace(day=1), mes_siguiente
    if periodo == "quincena":
        return (d.replace(day=1), d.replace(day=16)) if d.day <= 15 else (d.replace(day=16), mes_siguiente)
    raise ValueError(periodo)


def info_ventana(ini, fin):
    return {"inicio": ini.date().isoformat(), "fin": (fin - timedelta(days=1)).date().isoformat()}


def totales_por_usuario(ini, fin, usuarios=None):
    """{usuario_id: (cantidad de ventas, total vendido)} sumado en la base con datos reales. Los pedidos anulados no cuentan."""
    q = (db.session.query(Venta.usuario_id, db.func.count(Venta.id), db.func.coalesce(db.func.sum(Venta.total), 0))
         .filter(Venta.fecha >= ini, Venta.fecha < fin, Venta.estado != "Cancelado"))
    if usuarios is not None:
        q = q.filter(Venta.usuario_id.in_(usuarios))
    return {uid: (int(n), int(t)) for uid, n, t in q.group_by(Venta.usuario_id).all()}


def cargar_objetivos():
    objs = Objetivo.query.options(selectinload(Objetivo.historial)).all()
    return {(o.usuario_id, o.periodo): o for o in objs}


def monto_vigente(obj, momento):
    """Monto que tenía la meta en `momento`, según su historial (None si aún no existía o estaba desactivada).
    Así un cambio de meta no reescribe el cumplimiento de períodos pasados."""
    antes = [h for h in obj.historial if h.fecha <= momento]
    if not antes:
        return None
    ultimo = antes[-1]
    return ultimo.monto_nuevo if ultimo.activo_nuevo else None


def objetivo_para(objs, uid, periodo, momento):
    """La meta de un usuario en un período: la suya si tiene una activa; si no, la general del equipo."""
    for clave, origen in (((uid, periodo), "individual"), ((None, periodo), "equipo")):
        o = objs.get(clave)
        monto_o = monto_vigente(o, momento) if o else None
        if monto_o:
            return {"monto": monto_o, "origen": origen, "objetivo_id": o.id}
    return None


def avance(vendido, monto_meta):
    pct = math.floor(vendido / monto_meta * 1000) / 10 if monto_meta else 0  # 1 decimal, sin redondear hacia arriba
    return {"vendido": vendido, "monto": monto_meta, "pendiente": max(0, monto_meta - vendido),
            "pct": pct, "cumplido": vendido >= monto_meta}


def progreso_objetivos(uid, ahora=None, totales=None):
    """Avance de un usuario en cada meta que tiene vigente, para el período actual."""
    ahora = ahora or ahora_co()
    objs, lista = cargar_objetivos(), []
    for periodo, etiqueta in PERIODOS.items():
        meta = objetivo_para(objs, uid, periodo, ahora)
        if not meta:
            continue
        ini, fin = ventana(periodo, ahora)
        n, vendido = (totales or {}).get(periodo) or totales_por_usuario(ini, fin, [uid]).get(uid, (0, 0))
        lista.append({"periodo": periodo, "etiqueta": etiqueta, "origen": meta["origen"], "objetivo_id": meta["objetivo_id"],
                      **info_ventana(ini, fin), **avance(vendido, meta["monto"])})
    return lista


def panel_usuario(uid):
    """Todo lo que muestra el panel de rendimiento de una persona."""
    solo_si_es_suyo(uid)
    u = db.get_or_404(Usuario, uid)
    ahora, periodos = ahora_co(), {}
    for periodo in PERIODOS:
        ini, fin = ventana(periodo, ahora)
        n, t = totales_por_usuario(ini, fin, [uid]).get(uid, (0, 0))
        periodos[periodo] = {"ventas": n, "total": t, "ticket": round(t / n) if n else 0, **info_ventana(ini, fin)}
    return {"usuario": {"id": u.id, "nombre": u.nombre, "rol": u.rol}, "periodos": periodos,
            "objetivos": progreso_objetivos(uid, ahora, {k: (v["ventas"], v["total"]) for k, v in periodos.items()}),
            "actualizado": ahora.isoformat()}


def listar_ventas(uid, desde, hasta, pagina, por_pagina=20):
    """Historial de ventas de una persona, con filtro de fechas y paginado. Las anuladas se listan pero no suman."""
    solo_si_es_suyo(uid)
    q = Venta.query.filter(Venta.usuario_id == uid)
    if desde:
        q = q.filter(Venta.fecha >= desde)
    if hasta:
        q = q.filter(Venta.fecha < hasta + timedelta(days=1))
    validas = q.filter(Venta.estado != "Cancelado")
    n, total = validas.with_entities(db.func.count(Venta.id), db.func.coalesce(db.func.sum(Venta.total), 0)).one()
    cuantas = q.count()
    filas = (q.options(selectinload(Venta.detalles)).order_by(Venta.fecha.desc(), Venta.id.desc())
             .offset((pagina - 1) * por_pagina).limit(por_pagina).all())
    return {"pagina": pagina, "paginas": max(1, math.ceil(cuantas / por_pagina)), "cantidad": int(n), "total": int(total),
            "ticket": round(total / n) if n else 0,
            "ventas": [{"id": v.id, "fecha": v.fecha.isoformat(), "tipo": v.tipo, "metodo": v.metodo_pago, "total": v.total,
                        "estado": v.estado, "referencia": v.referencia or "",
                        "items": ", ".join((f"{d.cantidad} " if d.cantidad > 1 else "") + d.nombre for d in v.detalles)} for v in filas]}


def args_historial():
    try:
        pagina = max(1, int(request.args.get("pagina") or 1))
    except ValueError:
        pagina = 1
    return parse_fecha(request.args.get("desde")), parse_fecha(request.args.get("hasta")), pagina


# ---- Para el recepcionista (sin parámetro de usuario: siempre es quien tiene la sesión) ----
@app.route("/mi-rendimiento")
@login_required
def mi_rendimiento():
    return render_template("rendimiento.html", activo="rendimiento", api_base="/api/mi", titulo="Mi rendimiento",
                           propio=True, nombre=current_user.nombre)


@app.get("/api/mi/rendimiento")
@login_required
def api_mi_rendimiento():
    return jsonify(panel_usuario(current_user.id))


@app.get("/api/mi/ventas")
@login_required
def api_mis_ventas():
    return jsonify(listar_ventas(current_user.id, *args_historial()))


# ---- Para el administrador ----
@app.route("/equipo/<int:uid>")
@login_required
@admin_requerido
def rendimiento_empleado(uid):
    u = db.get_or_404(Usuario, uid)
    return render_template("rendimiento.html", activo="equipo", api_base=f"/api/equipo/{u.id}", titulo=f"Rendimiento de {u.nombre}",
                           propio=False, nombre=u.nombre)


@app.get("/api/equipo/<int:uid>/rendimiento")
@login_required
@admin_requerido
def api_rendimiento_empleado(uid):
    return jsonify(panel_usuario(uid))


@app.get("/api/equipo/<int:uid>/ventas")
@login_required
@admin_requerido
def api_ventas_empleado(uid):
    db.get_or_404(Usuario, uid)
    return jsonify(listar_ventas(uid, *args_historial()))


@app.route("/equipo")
@login_required
@admin_requerido
def equipo():
    con_ventas = db.session.query(Venta.usuario_id).filter(Venta.usuario_id.isnot(None)).distinct()
    empleados = (Usuario.query.filter(db.or_(Usuario.rol == ROL_RECEPCIONISTA, Usuario.id.in_(con_ventas)))
                 .order_by(Usuario.nombre).all())
    return render_template("equipo.html", activo="equipo", hoy=inicio_hoy().date().isoformat(), periodos=PERIODOS,
                           empleados=empleados)


@app.get("/api/equipo")
@login_required
@admin_requerido
def api_equipo():
    periodo, hoy, ahora = request.args.get("periodo", "mes"), inicio_hoy(), ahora_co()
    ref = min(parse_fecha(request.args.get("fecha")) or hoy, hoy)
    if periodo == "rango":
        desde, hasta = parse_fecha(request.args.get("desde")), parse_fecha(request.args.get("hasta"))
        if not desde or not hasta or desde > hasta:
            return jsonify(error="Elige un rango de fechas válido."), 400
        ini, fin, ref = desde, hasta + timedelta(days=1), hasta
    elif periodo in PERIODOS:
        ini, fin = ventana(periodo, ref)
    else:
        return jsonify(error="Período no válido."), 400

    ids = []
    for x in (request.args.get("usuarios") or "").split(","):
        if x.strip().isdigit():
            ids.append(int(x))
    en_periodo = totales_por_usuario(ini, fin)
    dia, semana, mes = (totales_por_usuario(*ventana(p, ref)) for p in ("dia", "semana", "mes"))
    if ids:
        usuarios = Usuario.query.filter(Usuario.id.in_(ids)).all()
    else:  # todos los recepcionistas activos, más cualquiera que haya vendido en el período
        usuarios = Usuario.query.filter(db.or_(db.and_(Usuario.rol == ROL_RECEPCIONISTA, Usuario.activo.is_(True)),
                                               Usuario.id.in_(list(en_periodo)))).all()
    objs, momento = cargar_objetivos(), min(fin - timedelta(seconds=1), ahora)
    filas = []
    for u in usuarios:
        n, t = en_periodo.get(u.id, (0, 0))
        meta = objetivo_para(objs, u.id, periodo, momento) if periodo in PERIODOS else None
        filas.append({"id": u.id, "nombre": u.nombre, "activo": u.activo, "rol": u.rol,
                      "dia": dia.get(u.id, (0, 0))[1], "semana": semana.get(u.id, (0, 0))[1], "mes": mes.get(u.id, (0, 0))[1],
                      "transacciones": n, "total": t, "ticket": round(t / n) if n else 0,
                      "objetivo": {"origen": meta["origen"], **avance(t, meta["monto"])} if meta else None})
    filas.sort(key=lambda f: (-f["total"], f["nombre"].lower()))
    total, trans = sum(f["total"] for f in filas), sum(f["transacciones"] for f in filas)
    return jsonify(periodo=periodo, referencia=ref.date().isoformat(), **info_ventana(ini, fin), empleados=filas,
                   resumen={"total": total, "transacciones": trans, "ticket": round(total / trans) if trans else 0,
                            "lider": filas[0]["nombre"] if filas and filas[0]["total"] > 0 else None})


# ---- Objetivos de ventas (administrador) ----
def registrar_historial(o, accion, anterior=None, nota=""):
    db.session.add(ObjetivoHistorial(objetivo=o, usuario_id=current_user.id, accion=accion, monto_anterior=anterior,
                                     monto_nuevo=o.monto, activo_nuevo=o.activo, nota=(nota or "").strip()[:150] or None,
                                     fecha=ahora_co()))


def meta_valida(valor):
    return valor is not None and 0 < valor <= MAX_OBJETIVO


@app.route("/objetivos")
@login_required
@admin_requerido
def objetivos():
    lista = Objetivo.query.options(selectinload(Objetivo.usuario)).all()
    orden = list(PERIODOS)
    lista.sort(key=lambda o: (o.usuario_id is not None, o.alcance.lower(), orden.index(o.periodo)))
    recepcionistas = Usuario.query.filter_by(rol=ROL_RECEPCIONISTA, activo=True).order_by(Usuario.nombre).all()
    return render_template("objetivos.html", activo="objetivos", lista=lista, periodos=PERIODOS, recepcionistas=recepcionistas)


@app.post("/objetivos")
@login_required
@admin_requerido
def guardar_objetivo():
    f = request.form
    periodo, valor, uid = f.get("periodo"), monto(f.get("monto")), (f.get("usuario") or "").strip()
    destino = db.session.get(Usuario, int(uid)) if uid.isdigit() else None
    if (uid and (not destino or not destino.activo)) or periodo not in PERIODOS or not meta_valida(valor):
        flash("Elige el período, a quién aplica y un monto mayor que cero.", "error")
        return redirect(url_for("objetivos"))
    o = Objetivo.query.filter_by(periodo=periodo, usuario_id=destino.id if destino else None).first()
    if o and o.activo:
        flash(f"Ya existe un objetivo {PERIODOS[periodo].lower()} para {o.alcance}. Edítalo en la lista.", "error")
        return redirect(url_for("objetivos"))
    if o:  # existía pero estaba desactivado: se reactiva con el nuevo monto, conservando su historial
        anterior, o.monto, o.activo = o.monto, valor, True
        registrar_historial(o, "Reactivado", anterior, f.get("nota"))
    else:
        o = Objetivo(periodo=periodo, usuario_id=destino.id if destino else None, monto=valor, activo=True,
                     creado_por_id=current_user.id)
        db.session.add(o)
        registrar_historial(o, "Creado", None, f.get("nota"))
    db.session.commit()
    flash(f"Objetivo {PERIODOS[periodo].lower()} de {cop(valor)} guardado para {destino.nombre if destino else 'todo el equipo'}.", "ok")
    return redirect(url_for("objetivos"))


@app.post("/objetivos/<int:oid>/editar")
@login_required
@admin_requerido
def editar_objetivo(oid):
    o = db.get_or_404(Objetivo, oid)
    valor = monto(request.form.get("monto"))
    if not meta_valida(valor):
        flash("Escribe un monto mayor que cero.", "error")
    elif valor == o.monto:
        flash("El monto es el mismo; no hay cambios.", "error")
    else:
        anterior, o.monto = o.monto, valor
        registrar_historial(o, "Modificado", anterior, request.form.get("nota"))
        db.session.commit()
        flash(f"Objetivo actualizado: de {cop(anterior)} a {cop(valor)}.", "ok")
    return redirect(url_for("objetivos"))


@app.post("/objetivos/<int:oid>/estado")
@login_required
@admin_requerido
def estado_objetivo(oid):
    o = db.get_or_404(Objetivo, oid)
    o.activo = not o.activo
    registrar_historial(o, "Reactivado" if o.activo else "Desactivado", o.monto)
    db.session.commit()
    flash(f"Objetivo {'reactivado' if o.activo else 'desactivado'}.", "ok")
    return redirect(url_for("objetivos"))


@app.get("/api/objetivos/<int:oid>/historial")
@login_required
@admin_requerido
def historial_objetivo(oid):
    o = db.get_or_404(Objetivo, oid)
    return jsonify(alcance=o.alcance, periodo=PERIODOS[o.periodo],
                   historial=[{"fecha": h.fecha.isoformat(), "accion": h.accion, "anterior": h.monto_anterior,
                               "nuevo": h.monto_nuevo, "por": h.usuario.nombre if h.usuario else "", "nota": h.nota or ""}
                              for h in reversed(o.historial)])


@app.get("/api/objetivos/cumplimiento")
@login_required
@admin_requerido
def cumplimiento_objetivos():
    """Cumplimiento en tiempo real de cada recepcionista activo, en el período en curso de cada meta."""
    ahora, objs = ahora_co(), cargar_objetivos()
    usuarios = Usuario.query.filter_by(rol=ROL_RECEPCIONISTA, activo=True).order_by(Usuario.nombre).all()
    totales = {p: totales_por_usuario(*ventana(p, ahora)) for p in PERIODOS}
    filas = []
    for u in usuarios:
        celdas = {}
        for p in PERIODOS:
            meta = objetivo_para(objs, u.id, p, ahora)
            celdas[p] = {"origen": meta["origen"], **avance(totales[p].get(u.id, (0, 0))[1], meta["monto"])} if meta else None
        filas.append({"id": u.id, "nombre": u.nombre, "metas": celdas})
    return jsonify(empleados=filas, actualizado=ahora.isoformat())


@app.errorhandler(403)
def prohibido(e):
    if request.path.startswith("/api/"):
        return jsonify(error="No tienes permiso para ver esto."), 403
    return e


# ======================= USUARIOS =======================
def admins_restantes(excluyendo_id):
    return Usuario.query.filter(Usuario.rol == ROL_ADMIN, Usuario.activo.is_(True), Usuario.id != excluyendo_id).count()


def tiene_actividad(uid):
    """¿Hay registros que apuntan a este usuario (ventas, cajas, movimientos, cambios de metas)? Entonces no se puede borrar."""
    consultas = [Venta.query.filter(db.or_(Venta.usuario_id == uid, Venta.cancelado_por_id == uid)),
                 CajaSesion.query.filter(db.or_(CajaSesion.abierta_por_id == uid, CajaSesion.cerrada_por_id == uid)),
                 MovimientoCaja.query.filter_by(usuario_id=uid), MovimientoInventario.query.filter_by(usuario_id=uid),
                 MovimientoProducto.query.filter_by(usuario_id=uid), PedidoSuspendido.query.filter_by(usuario_id=uid), Objetivo.query.filter_by(creado_por_id=uid),
                 ObjetivoHistorial.query.filter_by(usuario_id=uid)]
    return any(q.first() is not None for q in consultas)


@app.route("/usuarios", methods=["GET", "POST"])
@login_required
@admin_requerido
def usuarios():
    if request.method == "POST":
        nombre = request.form.get("nombre", "").strip()
        usuario = request.form.get("usuario", "").strip().lower()
        clave, rol = request.form.get("clave", ""), request.form.get("rol")
        if not nombre or not usuario or len(clave) < 6 or rol not in ROLES:
            flash("Completa todos los campos. La contraseña debe tener al menos 6 caracteres.", "error")
        elif Usuario.query.filter_by(usuario=usuario).first():
            flash("Ese nombre de usuario ya existe.", "error")
        else:
            u = Usuario(nombre=nombre[:80], usuario=usuario[:40], rol=rol)
            u.set_clave(clave)
            db.session.add(u)
            db.session.commit()
            flash(f"Usuario {nombre} creado.", "ok")
        return redirect(url_for("usuarios"))
    return render_template("usuarios.html", activo="usuarios", lista=Usuario.query.order_by(Usuario.nombre).all(),
                           roles=ROLES, permisos=PERMISOS)


@app.post("/usuarios/<int:uid>/editar")
@login_required
@admin_requerido
def editar_usuario(uid):
    u = db.get_or_404(Usuario, uid)
    nombre, usuario = request.form.get("nombre", "").strip(), request.form.get("usuario", "").strip().lower()
    rol, clave = request.form.get("rol"), request.form.get("clave", "")
    if not nombre or not usuario or rol not in ROLES or (clave and len(clave) < 6):
        flash("Revisa el nombre, el usuario y el rol. La contraseña nueva, si la escribes, debe tener al menos 6 caracteres.", "error")
    elif Usuario.query.filter(Usuario.usuario == usuario, Usuario.id != u.id).first():
        flash("Ese nombre de usuario ya existe.", "error")
    elif u.rol == ROL_ADMIN and rol != ROL_ADMIN and u.activo and admins_restantes(u.id) == 0:
        flash("Debe quedar al menos un administrador activo.", "error")
    else:
        u.nombre, u.usuario, u.rol = nombre[:80], usuario[:40], rol
        if clave:
            u.set_clave(clave)
        db.session.commit()
        flash(f"Datos de {u.nombre} actualizados.", "ok")
    return redirect(url_for("usuarios"))


@app.post("/usuarios/<int:uid>/estado")
@login_required
@admin_requerido
def cambiar_estado(uid):
    u = db.get_or_404(Usuario, uid)
    if u.id == current_user.id:
        flash("No puedes desactivar tu propio usuario.", "error")
    elif u.activo and u.rol == ROL_ADMIN and admins_restantes(u.id) == 0:
        flash("Debe quedar al menos un administrador activo.", "error")
    else:
        u.activo = not u.activo
        db.session.commit()
        flash(f"{u.nombre} {'activado' if u.activo else 'desactivado'}.", "ok")
    return redirect(url_for("usuarios"))


@app.post("/usuarios/<int:uid>/eliminar")
@login_required
@admin_requerido
def eliminar_usuario(uid):
    u = db.get_or_404(Usuario, uid)
    if u.id == current_user.id:
        flash("No puedes eliminar tu propio usuario.", "error")
    elif u.activo and u.rol == ROL_ADMIN and admins_restantes(u.id) == 0:
        flash("Debe quedar al menos un administrador activo.", "error")
    elif tiene_actividad(u.id):
        flash(f"{u.nombre} ya tiene ventas o movimientos registrados, así que no se puede eliminar sin perder el historial. Desactívalo.", "error")
    else:
        nombre = u.nombre
        for o in Objetivo.query.filter_by(usuario_id=u.id).all():  # sus metas propias se van con él
            db.session.delete(o)
        db.session.delete(u)
        db.session.commit()
        flash(f"Usuario {nombre} eliminado.", "ok")
    return redirect(url_for("usuarios"))


# ======================= DATOS INICIALES =======================
SEED_CATS = [("cal", "Café caliente"), ("fri", "Bebidas frías"), ("pan", "Panadería"),
             ("rep", "Repostería"), ("san", "Sándwiches"), ("com", "Combos")]
SEED_PRODS = [("Espresso", 4500, "☕", "cal"), ("Capuchino", 6500, "☕", "cal"), ("Café latte", 6800, "🥛", "cal"),
              ("Americano", 4200, "☕", "cal"), ("Mocaccino", 7200, "🍫", "cal"), ("Tinto", 2500, "☕", "cal"),
              ("Cold brew", 7500, "🧊", "fri"), ("Frappé de café", 8200, "🥤", "fri"), ("Té chai latte", 7000, "🍵", "fri"),
              ("Jugo de naranja", 6000, "🍊", "fri"), ("Limonada de coco", 7800, "🥥", "fri"),
              ("Croissant de mantequilla", 5500, "🥐", "pan"), ("Pandebono", 3500, "🧀", "pan"), ("Almojábana", 3500, "🫓", "pan"),
              ("Muffin de arándanos", 5800, "🧁", "rep"), ("Torta de zanahoria", 6800, "🍰", "rep"),
              ("Brownie con helado", 7500, "🍫", "rep"), ("Sándwich jamón y queso", 11500, "🥪", "san"),
              ("Empanada de carne", 3200, "🥟", "san"), ("Combo desayuno", 14900, "🍳", "com"), ("Combo tarde", 10500, "🎁", "com")]


SEED_ADICIONALES = [("Shot extra de espresso", 2000, ["cal", "fri"]), ("Leche de almendras", 2500, ["cal", "fri"]),
                    ("Leche deslactosada", 1000, ["cal", "fri"]), ("Crema chantillí", 1500, ["cal", "fri", "rep"]),
                    ("Sirope de vainilla", 1500, ["cal", "fri"]), ("Queso extra", 2000, ["san", "pan"]),
                    ("Helado adicional", 3000, ["rep"])]
SEED_VARIANTES = {"cal": [("Pequeño", 0), ("Grande", 1500)], "fri": [("Mediano", 0), ("Grande", 2000)]}


SEED_INSUMOS = [("Café en grano", "g", 5000, 1000, 60), ("Leche entera", "ml", 20000, 4000, 4.5),
                ("Leche de almendras", "ml", 3000, 1000, 14), ("Leche deslactosada", "ml", 5000, 1000, 5.5),
                ("Chocolate en polvo", "g", 1000, 200, 30), ("Crema chantillí", "g", 1000, 200, 25),
                ("Sirope de vainilla", "ml", 750, 150, 40), ("Hielo", "g", 10000, 2000, 1),
                ("Croissant", "und", 20, 5, 2000), ("Pandebono", "und", 30, 10, 1200), ("Almojábana", "und", 30, 10, 1200),
                ("Pan tajado", "und", 40, 10, 300), ("Jamón", "g", 2000, 400, 28), ("Queso", "g", 3000, 500, 25),
                ("Naranja", "und", 40, 12, 500), ("Vaso para llevar", "und", 200, 50, 350)]
SEED_RECETAS = {"Espresso": [("Café en grano", 9)], "Americano": [("Café en grano", 9)], "Tinto": [("Café en grano", 7)],
                "Capuchino": [("Café en grano", 9), ("Leche entera", 150)], "Café latte": [("Café en grano", 9), ("Leche entera", 200)],
                "Mocaccino": [("Café en grano", 9), ("Leche entera", 150), ("Chocolate en polvo", 15)],
                "Cold brew": [("Café en grano", 18), ("Hielo", 150)], "Frappé de café": [("Café en grano", 9), ("Leche entera", 120), ("Hielo", 200)],
                "Croissant de mantequilla": [("Croissant", 1)], "Pandebono": [("Pandebono", 1)], "Almojábana": [("Almojábana", 1)],
                "Sándwich jamón y queso": [("Pan tajado", 2), ("Jamón", 40), ("Queso", 30)], "Jugo de naranja": [("Naranja", 3)]}
SEED_ADICIONAL_INSUMO = {"Shot extra de espresso": ("Café en grano", 9), "Leche de almendras": ("Leche de almendras", 150),
                         "Leche deslactosada": ("Leche deslactosada", 150), "Crema chantillí": ("Crema chantillí", 20),
                         "Sirope de vainilla": ("Sirope de vainilla", 15), "Queso extra": ("Queso", 30)}


def seed_inventario():
    """Insumos y recetas de ejemplo. También corre en bases que ya tenían productos."""
    if Insumo.query.first():
        return
    ins = {}
    for nombre, unidad, stock, minimo, costo in SEED_INSUMOS:
        ins[nombre] = Insumo(nombre=nombre, unidad=unidad, stock=stock, stock_minimo=minimo, costo_unitario=costo)
        db.session.add(ins[nombre])
    for prod, items in SEED_RECETAS.items():
        p = Producto.query.filter_by(nombre=prod).first()
        if p and not p.receta:
            p.receta = [RecetaItem(insumo=ins[n], cantidad=c) for n, c in items]
    for nombre, (insumo, cant) in SEED_ADICIONAL_INSUMO.items():
        a = Adicional.query.filter_by(nombre=nombre).first()
        if a and not a.insumo_id:
            a.insumo, a.insumo_cantidad = ins[insumo], cant
    for v in Variante.query.filter_by(nombre="Grande").all():
        v.factor = 1.5
    db.session.commit()


def seed():
    if not Usuario.query.first():
        for nombre, usuario, clave, rol in [("Administrador", "admin", "admin123", ROL_ADMIN),
                                            ("Carlos M.", "carlos", "cajero123", ROL_RECEPCIONISTA)]:
            u = Usuario(nombre=nombre, usuario=usuario, rol=rol)
            u.set_clave(clave)
            db.session.add(u)
    if not Categoria.query.first():
        cats = {}
        for i, (slug, nombre) in enumerate(SEED_CATS):
            cats[slug] = Categoria(slug=slug, nombre=nombre, orden=i)
            db.session.add(cats[slug])
        for nombre, precio, slugs in SEED_ADICIONALES:
            a = Adicional(nombre=nombre, precio=precio)
            for sl in slugs:
                cats[sl].adicionales.append(a)
        for n, (nombre, precio, emoji, slug) in enumerate(SEED_PRODS, 1):
            p = Producto(nombre=nombre, precio=precio, emoji=emoji, codigo=f"P{n:03d}", categoria=cats[slug])
            if slug in SEED_VARIANTES and nombre != "Jugo de naranja":
                p.variantes = [Variante(nombre=vn, extra=ve, orden=i) for i, (vn, ve) in enumerate(SEED_VARIANTES[slug])]
            db.session.add(p)
    db.session.commit()


# Bebidas embotelladas: se venden por unidad, sin tamaños ni adicionales. Los precios y costos son de ejemplo:
# ajústalos desde Productos e Inventario. (nombre, precio de venta, costo de compra, emoji)
SEED_EMBOTELLADAS = [("Agua 600 ml", 3000, 1500, "💧"), ("Agua con gas 600 ml", 3500, 1800, "🫧"),
                     ("Gatorade", 5500, 3500, "⚡"), ("Speed Max", 4000, 2500, "⚡"),
                     ("Coca-Cola personal", 4500, 2800, "🥤"), ("Gaseosa Postobón", 4000, 2400, "🥤"),
                     ("Jugo Hit", 4000, 2300, "🧃"), ("Té Hatsu", 4500, 2800, "🍵")]


def seed_embotelladas():
    """Agrega la categoría de bebidas embotelladas con un insumo por cada una (1 und por venta).
    Solo actúa si la categoría no existe, así que no vuelve a tocar nada después y sirve también en bases ya en uso."""
    slug = "bebidas-embotelladas"
    if Categoria.query.filter_by(slug=slug).first():
        return
    cat = Categoria(slug=slug, nombre="Bebidas embotelladas", orden=Categoria.query.count())
    db.session.add(cat)
    n = Producto.query.filter(Producto.codigo.like("B%")).count()
    for nombre, precio, costo, emoji in SEED_EMBOTELLADAS:
        ins = Insumo.query.filter_by(nombre=nombre).first() or Insumo(
            nombre=nombre, unidad="und", stock=0, stock_minimo=6, costo_unitario=costo)
        n += 1
        db.session.add(Producto(nombre=nombre, precio=precio, emoji=emoji, codigo=f"B{n:03d}", categoria=cat,
                                receta=[RecetaItem(insumo=ins, cantidad=1)]))
    db.session.commit()


def preparar_base():
    """Aplica las migraciones pendientes al arrancar. Si la base ya tenía tablas creadas
    con la versión anterior (sin migraciones), la marca como versión inicial primero."""
    tablas = inspect(db.engine).get_table_names()
    if "usuarios" in tablas and "alembic_version" not in tablas:
        stamp(revision="0001_inicial")
    migrar()
    seed()
    seed_inventario()
    seed_embotelladas()


with app.app_context():
    preparar_base()

if __name__ == "__main__":
    app.run(debug=True)
