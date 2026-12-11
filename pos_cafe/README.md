# Café Central POS (Flask)

## Instalación
```bash
python -m venv venv
venv\Scripts\activate        # Windows  (Linux/Mac: source venv/bin/activate)
pip install -r requirements.txt
python app.py
```
Abre http://127.0.0.1:5000

## Usuarios de prueba (cámbialos)
| Usuario | Contraseña | Rol |
|---|---|---|
| admin | admin123 | Administrador |
| carlos | cajero123 | Cajero |

## Variables de entorno
- `DATABASE_URL`: conexión a PostgreSQL (sin ella usa SQLite)
- `SECRET_KEY`: clave larga y aleatoria para las sesiones (obligatoria en producción)

## Módulos
- **Punto de venta** (`/`): catálogo, tamaños, adicionales, descuentos, pedidos suspendidos y cobro (incluye pago mixto). Solo vende con la caja abierta.
- **Caja** (`/caja`): apertura con fondo, ingresos, egresos, retiros, cierre con arqueo e historial.
- **Pedidos** (`/pedidos`) y **Cocina** (`/cocina`): estados de preparación y anulaciones.
- **Dashboard** (`/dashboard`, solo administrador): ventas del día, pedidos, ticket promedio (con comparación contra el día anterior), ventas por hora, productos más vendidos e insumos con stock bajo. Se actualiza solo cada 30 s y permite elegir otro día. Los pedidos anulados no cuentan.
- **Productos** (`/productos`, solo administrador): precios, tamaños, recetas, categorías y adicionales.
- **Inventario** (`/inventario`): insumos, entradas, mermas, ajustes y descuento automático por receta en cada venta.
- **Usuarios** (`/usuarios`, solo administrador): crear, activar y desactivar empleados.

## Despliegue
Start command: `gunicorn app:app`

## Base de datos y migraciones
La aplicación aplica sola las migraciones pendientes al arrancar (carpeta `migrations/`).
Cuando cambies un modelo en `app.py`, genera la migración y súbela con el código:
```bash
flask --app app db migrate -m "descripción del cambio"
```
Revisa el archivo nuevo en `migrations/versions/` antes de hacer commit.
