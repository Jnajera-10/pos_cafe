import os
from datetime import datetime
from flask import Flask, render_template, jsonify, request
from flask_sqlalchemy import SQLAlchemy

app = Flask(__name__)
# PostgreSQL: export DATABASE_URL=postgresql://usuario:clave@localhost:5432/pos_cafe
app.config["SQLALCHEMY_DATABASE_URI"] = os.getenv("DATABASE_URL", "sqlite:///pos_cafe.db")
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)

IVA = 0.19
METODOS = ["Efectivo", "Tarjeta", "Nequi", "Daviplata", "Transferencia", "Pago mixto"]
TIPOS = ["Mesa", "Para llevar", "Domicilio"]


class Categoria(db.Model):
    __tablename__ = "categorias"
    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(30), unique=True, nullable=False)
    nombre = db.Column(db.String(60), nullable=False)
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

    def to_dict(self):
        return {"id": self.id, "nombre": self.nombre, "precio": self.precio,
                "emoji": self.emoji, "codigo": self.codigo or "", "categoria": self.categoria.slug}


class Venta(db.Model):
    __tablename__ = "ventas"
    id = db.Column(db.Integer, primary_key=True)
    fecha = db.Column(db.DateTime, default=datetime.now)
    empleado = db.Column(db.String(60))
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
    estado = db.Column(db.String(20), default="Pendiente")  # para el módulo de cocina
    detalles = db.relationship("VentaDetalle", backref="venta", cascade="all, delete-orphan")


class VentaDetalle(db.Model):
    __tablename__ = "venta_detalles"
    id = db.Column(db.Integer, primary_key=True)
    venta_id = db.Column(db.Integer, db.ForeignKey("ventas.id"), nullable=False)
    producto_id = db.Column(db.Integer, db.ForeignKey("productos.id"), nullable=False)
    nombre = db.Column(db.String(100))
    cantidad = db.Column(db.Integer)
    precio_unitario = db.Column(db.Integer)
    subtotal = db.Column(db.Integer)


@app.route("/")
def pos():
    return render_template("pos.html", empleado="Carlos M.", terminal="Terminal 01")


@app.get("/api/catalogo")
def catalogo():
    cats = Categoria.query.order_by(Categoria.orden).all()
    prods = Producto.query.filter_by(activo=True).order_by(Producto.id).all()
    siguiente = (db.session.query(db.func.max(Venta.id)).scalar() or 0) + 1
    return jsonify(categorias=[{"slug": c.slug, "nombre": c.nombre} for c in cats],
                   productos=[p.to_dict() for p in prods], siguiente_ticket=siguiente)


@app.post("/api/ventas")
def crear_venta():
    data = request.get_json(silent=True) or {}
    items = data.get("items") or []
    if not items:
        return jsonify(error="La orden no tiene productos."), 400
    metodo = data.get("metodo_pago")
    if metodo not in METODOS:
        return jsonify(error="Método de pago no válido."), 400
    tipo = data.get("tipo") if data.get("tipo") in TIPOS else "Mesa"
    desc = min(100.0, max(0.0, float(data.get("descuento_pct") or 0)))

    # Los precios se toman de la base de datos, nunca del navegador
    venta = Venta(empleado=data.get("empleado", ""), tipo=tipo, metodo_pago=metodo,
                  descuento_pct=desc, nota=(data.get("nota") or "")[:255])
    bruto = 0
    for it in items:
        prod = db.session.get(Producto, int(it.get("id", 0)))
        cant = int(it.get("cantidad", 0))
        if not prod or not prod.activo or cant <= 0:
            return jsonify(error="Producto inválido en la orden."), 400
        sub = prod.precio * cant
        bruto += sub
        venta.detalles.append(VentaDetalle(producto_id=prod.id, nombre=prod.nombre, cantidad=cant,
                                           precio_unitario=prod.precio, subtotal=sub))
    total = round(bruto * (1 - desc / 100))
    base = round(total / (1 + IVA))
    venta.bruto, venta.total, venta.base, venta.iva = bruto, total, base, total - base

    if metodo == "Efectivo":
        recibido = int(data.get("recibido") or total)
        if recibido < total:
            return jsonify(error="El efectivo recibido no cubre el total."), 400
        venta.recibido, venta.cambio = recibido, recibido - total

    db.session.add(venta)
    db.session.commit()
    return jsonify(ok=True, ticket=venta.id, total=total, cambio=venta.cambio or 0), 201


@app.get("/api/ventas/hoy")
def ventas_hoy():
    hoy = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    vs = Venta.query.filter(Venta.fecha >= hoy).all()
    return jsonify(cantidad=len(vs), total=sum(v.total for v in vs))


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


def seed():
    if Categoria.query.first():
        return
    cats = {}
    for i, (slug, nombre) in enumerate(SEED_CATS):
        cats[slug] = Categoria(slug=slug, nombre=nombre, orden=i)
        db.session.add(cats[slug])
    for n, (nombre, precio, emoji, slug) in enumerate(SEED_PRODS, 1):
        db.session.add(Producto(nombre=nombre, precio=precio, emoji=emoji, codigo=f"P{n:03d}", categoria=cats[slug]))
    db.session.commit()


with app.app_context():
    db.create_all()
    seed()

if __name__ == "__main__":
    app.run(debug=True)
