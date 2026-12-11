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
| carlos | cajero123 | Recepcionista |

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
- **Usuarios** (`/usuarios`, solo administrador): crear, editar (nombre, usuario, rol, contraseña), activar/desactivar y eliminar empleados. Quien ya tiene ventas o movimientos no se puede eliminar (se desactiva para conservar el historial) y siempre debe quedar un administrador activo.
- **Objetivos de ventas** (`/objetivos`, solo administrador): metas por día, semana, quincena o mes, para un recepcionista o para todo el equipo (una meta propia reemplaza a la general). Cada cambio queda en un historial y se ve el cumplimiento en tiempo real.
- **Equipo** (`/equipo`, solo administrador): tabla comparativa de recepcionistas (ventas del día, semana y mes, objetivo, % de cumplimiento, transacciones, ticket promedio), gráficos y filtros por período, fechas y empleados. Cada empleado tiene su propio detalle e historial de ventas.
- **Mi rendimiento** (`/mi-rendimiento`, recepcionistas): ventas de hoy, semana y mes, número de ventas, ticket promedio, objetivo, barra de progreso (naranja y negro), lo que falta para la meta y su historial. Al llegar al 100 % se muestra una felicitación.

## Roles y seguridad
- **Administrador**: acceso completo. **Recepcionista**: vende y solo ve sus propias ventas, estadísticas, historial y objetivos.
- La restricción está en el servidor: las rutas del recepcionista (`/api/mi/...`) no reciben ningún usuario, siempre usan el de la sesión, y las consultas de pedidos, ventas y cierres de caja se filtran por usuario. Las rutas de administración responden 403.
- Cada venta queda asociada al usuario con sesión; el vendedor nunca se toma de lo que envíe el navegador.
- Cada cobro lleva un token único: si la petición se repite (doble clic, mala señal) el servidor devuelve la misma venta en vez de registrar otra.
- Un usuario desactivado pierde su sesión en la siguiente petición.
- Reglas de las metas: la semana va de lunes a domingo; las quincenas son del 1 al 15 y del 16 al fin de mes; los pedidos anulados no cuentan; el objetivo general aplica a cada recepcionista por separado.

## Pruebas
```bash
python -m unittest discover -s tests -v
```
Usan una base SQLite temporal; no tocan la real.

## Despliegue
Start command: `gunicorn app:app`

## Base de datos y migraciones
La aplicación aplica sola las migraciones pendientes al arrancar (carpeta `migrations/`).
Cuando cambies un modelo en `app.py`, genera la migración y súbela con el código:
```bash
flask --app app db migrate -m "descripción del cambio"
```
Revisa el archivo nuevo en `migrations/versions/` antes de hacer commit.
