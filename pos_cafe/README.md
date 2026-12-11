# Café Central POS (Flask)

## Instalación
```bash
python -m venv venv
venv\Scripts\activate        # Windows  (Linux/Mac: source venv/bin/activate)
pip install -r requirements.txt
```

## Base de datos
Por defecto usa SQLite (`pos_cafe.db`) para probar rápido.
Para PostgreSQL:
```bash
createdb pos_cafe
set DATABASE_URL=postgresql://usuario:clave@localhost:5432/pos_cafe   # Linux/Mac: export
```
Las tablas y los productos de ejemplo se crean solos al arrancar.

## Ejecutar
```bash
python app.py
```
Abre http://127.0.0.1:5000

## Estructura
- `app.py` – modelos (Categoria, Producto, Venta, VentaDetalle) y API
- `templates/pos.html` – pantalla del punto de venta
- `static/css/pos.css` – estilos (modo claro/oscuro)
- `static/js/pos.js` – lógica del carrito y cobro

## API
- `GET  /api/catalogo` – categorías, productos y siguiente ticket
- `POST /api/ventas` – registra una venta (el servidor recalcula precios, descuento e IVA)
- `GET  /api/ventas/hoy` – cantidad y total vendido hoy
