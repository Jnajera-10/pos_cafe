"""Aplica los cambios de «Stock del día» y «Guía» al proyecto b´coffe sin pisar tu código.

Uso (desde la carpeta que contiene app.py, la misma donde descomprimiste estos archivos):
    python aplicar_cambios.py

Es seguro repetirlo: lo que ya está aplicado se omite. Antes de tocar app.py guarda app.py.bak.
"""
import os
import shutil
import sys

AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = sys.argv[1] if len(sys.argv) > 1 else AQUI


def ruta(*p):
    return os.path.join(RAIZ, *p)


def leer(p):
    with open(p, encoding="utf-8") as f:
        return f.read()


def escribir(p, s):
    with open(p, "w", encoding="utf-8", newline="") as f:
        f.write(s)


def insertar(archivo, ancla, nuevo, antes=True, ya="", cuenta=1):
    """Inserta `nuevo` junto a `ancla` (que debe aparecer exactamente `cuenta` veces). Omite si `ya` está presente."""
    s = leer(archivo)
    nombre = os.path.relpath(archivo, RAIZ)
    if ya and ya in s:
        print(f"  = {nombre}: ya estaba aplicado")
        return
    if s.count(ancla) != cuenta:
        sys.exit(f"  ✗ {nombre}: no encuentro el punto de inserción ({ancla.strip()[:60]!r}). No se cambió nada más.")
    s = s.replace(ancla, nuevo + ancla if antes else ancla + nuevo, 1)
    escribir(archivo, s)
    print(f"  + {nombre}")


for obligatorio in (ruta("app.py"), ruta("templates", "base.html"), ruta("templates", "inventario.html"), ruta("static", "css", "pos.css")):
    if not os.path.exists(obligatorio):
        sys.exit(f"No encuentro {obligatorio}. Ejecuta el script dentro de la carpeta que tiene app.py.")

print("Aplicando cambios…")
if "def stock_del_dia(" not in leer(ruta("app.py")):  # no pisar la copia buena si se repite el script
    shutil.copy(ruta("app.py"), ruta("app.py.bak"))

# 1) app.py: funciones y rutas /inventario/dia y /guia, justo antes del movimiento de producto
insertar(ruta("app.py"), '@app.post("/inventario/producto")\n', leer(os.path.join(AQUI, "bloque_app_py.py")),
         ya="def stock_del_dia(")

# 2) la guía en PDF dentro de docs/
os.makedirs(ruta("docs"), exist_ok=True)
destino = ruta("docs", "guia_recepcion_bcoffe.pdf")
if os.path.abspath(destino) != os.path.abspath(os.path.join(AQUI, "docs", "guia_recepcion_bcoffe.pdf")):
    shutil.copy(os.path.join(AQUI, "docs", "guia_recepcion_bcoffe.pdf"), destino)
print("  + docs/guia_recepcion_bcoffe.pdf")

# 3) plantilla nueva
destino = ruta("templates", "stock_dia.html")
if os.path.abspath(destino) != os.path.abspath(os.path.join(AQUI, "templates", "stock_dia.html")):
    shutil.copy(os.path.join(AQUI, "templates", "stock_dia.html"), destino)
print("  + templates/stock_dia.html")

# 4) base.html: botón «Guía» arriba, solo para recepcionistas
insertar(ruta("templates", "base.html"), "  {% if caja_actual %}<a href=\"{{ url_for('caja') }}\" class=\"pill\">",
         "  {% if not current_user.es_admin %}<a href=\"{{ url_for('guia') }}\" target=\"_blank\" rel=\"noopener\" class=\"guia\" "
         "title=\"Guía diaria de recepción (PDF)\">📘 Guía</a>{% endif %}\n", ya="url_for('guia')")

# 5) inventario.html: tarjeta que lleva al stock del día
insertar(ruta("templates", "inventario.html"), '<section class="page">\n',
         '  <div class="card ancho2 dash-cab">\n'
         '    <div><h2>Stock del día</h2><p class="mut">Con cuánto empezó el día y con cuánto cerró cada producto e insumo.</p></div>\n'
         '    <a class="btn" href="{{ url_for(\'stock_dia\') }}">Ver stock del día</a>\n  </div>\n\n',
         antes=False, ya="url_for('stock_dia')")

# 6) estilo del botón «Guía»
css = ruta("static", "css", "pos.css")
if ".guia{" in leer(css):
    print("  = static/css/pos.css: ya estaba aplicado")
else:
    escribir(css, leer(css).rstrip("\n") + "\n.guia{background:#ffffff1a;padding:5px 12px;border-radius:99px;font-size:13px;"
             "font-weight:700;white-space:nowrap}.guia:hover{background:#ffffff2e}\n")
    print("  + static/css/pos.css")

print("Listo. Reinicia la app. Si algo sale mal, restaura app.py.bak.")
