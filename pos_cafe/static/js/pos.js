// ===== Estado =====
const METODOS = ["Efectivo", "Tarjeta", "Nequi", "Daviplata", "Transferencia", "Pago mixto"];
const SIMPLES = METODOS.filter(m => m != "Pago mixto");
let productos = [], categorias = [], adicionales = {}, combos = [];
let cat = "all", cart = [], disc = 0, note = "", ticket = 1, descMax = 100, method = "Efectivo", tipo = "Mesa";
let suspendidoId = null, referencia = ""; // si la orden actual vino de un pedido suspendido

const $ = id => document.getElementById(id);
const f = n => "$" + Math.round(n).toLocaleString("es-CO");
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const prod = id => productos.find(p => p.id == id);
const combo = id => combos.find(c => c.id == id);

// ===== Líneas del carrito: producto + variante + adicionales =====
function precioLinea(l) {
  if (l.combo) return combo(l.combo).precio;
  const p = prod(l.id), v = p.variantes.find(x => x.id == l.variante);
  return p.precio + (v ? v.extra : 0) + l.adicionales.reduce((t, a) => t + adicionales[a].precio, 0);
}
function detalleLinea(l) {
  if (l.combo) return combo(l.combo).detalle;
  const v = prod(l.id).variantes.find(x => x.id == l.variante);
  return [v && v.nombre, ...l.adicionales.map(a => "+ " + adicionales[a].nombre)].filter(Boolean).join(", ");
}
// Cuántas unidades se pueden vender de un producto: el menor entre su stock propio (si lo controla) y lo que alcanza
// con los insumos de su receta. null = sin límite conocido. El servidor lo vuelve a verificar al cobrar.
const porOpcion = p => p.stock != null && p.variantes.length > 0; // cada sabor o tamaño lleva su propio stock
function cupo(p, variante) {
  let stock = p.stock;
  if (porOpcion(p)) {
    const v = p.variantes.find(x => x.id == variante);
    stock = v ? v.stock : p.variantes.reduce((t, x) => t + Math.max(0, x.stock), 0);
  }
  const l = [stock, p.disponible].filter(x => x != null);
  return l.length ? Math.min(...l) : null;
}
function sinCupo(id, extra = 1, variante = null) {
  const p = prod(id), c = p && cupo(p, variante);
  if (c == null) return false;
  const v = porOpcion(p) && p.variantes.find(x => x.id == variante);
  const pedido = cart.filter(l => l.id == id && (!v || l.variante == v.id)).reduce((t, l) => t + l.cantidad, 0);
  if (pedido + extra <= c) return false;
  const nombre = p.nombre + (v ? " " + v.nombre : "");
  toast(c <= 0 ? nombre + " está agotado" : "De " + nombre + " solo alcanza para " + c);
  return true;
}
async function refrescarStock() {
  try { const d = await api("/api/catalogo"); productos = d.productos; combos = d.combos || []; grid(); } catch (e) { /* se actualizará en la próxima carga */ }
}
function sinCupoCombo(id, extra = 1) {
  const c = combo(id), q = c && c.cupo;
  if (q == null) return false;
  const pedido = cart.filter(l => l.combo == id).reduce((t, l) => t + l.cantidad, 0);
  if (pedido + extra <= q) return false;
  toast(q <= 0 ? c.nombre + " está agotado" : "De " + c.nombre + " solo alcanza para " + q);
  return true;
}
function agregarCombo(id) {
  if (sinCupoCombo(id)) return;
  const igual = cart.find(l => l.combo == id);
  if (igual) igual.cantidad++; else cart.push({ combo: id, adicionales: [], cantidad: 1 });
  render();
}
function agregar(id, variante = null, adds = [], cantidad = 1) {
  if (sinCupo(id, cantidad, variante)) return;
  adds = [...adds].sort((a, b) => a - b);
  const igual = cart.find(l => l.id == id && l.variante == variante && l.adicionales.join() == adds.join());
  if (igual) igual.cantidad += cantidad;
  else cart.push({ id, variante, adicionales: adds, cantidad });
  render();
}

// ===== Carga =====
async function api(url, opts = {}) {
  const r = await fetch(url, { headers: { "Content-Type": "application/json" }, ...opts });
  if (r.status == 401 || r.redirected) { location.href = "/login"; throw new Error("sesión"); }
  const d = await r.json();
  if (r.status == 409) { toast(d.error); setTimeout(() => location.reload(), 1500); throw new Error(d.error); }
  if (!r.ok) throw new Error(d.error || "Error del servidor");
  return d;
}
async function cargar() {
  try {
    const d = await api("/api/catalogo");
    productos = d.productos; combos = d.combos || []; categorias = d.categorias; ticket = d.siguiente_ticket; descMax = d.descuento_max;
    d.adicionales.forEach(a => adicionales[a.id] = a);
    $("ns").textContent = d.suspendidos;
    tabs(); grid(); render();
  } catch (e) {
    if (e.message != "sesión") $("grid").innerHTML = '<p class="empty">No se pudo cargar el catálogo. Revisa que el servidor esté encendido.</p>';
  }
}

// ===== Render =====
function tabs() {
  const all = [{ slug: "all", nombre: "Todos" }, ...categorias, ...(combos.length ? [{ slug: "combos", nombre: "Combos" }] : [])];
  $("tabs").innerHTML = all.map(c => `<button class="${c.slug == cat ? "on" : ""}" data-k="${c.slug}">${esc(c.nombre)}</button>`).join("");
}
function etiquetaStock(p) {
  const c = cupo(p);
  if (c == null) return "";
  if (c <= 0) return '<span class="stk agotado">Agotado</span>';
  const bajo = porOpcion(p) ? p.variantes.some(v => v.stock <= v.stock_minimo) : p.stock != null ? p.stock <= p.stock_minimo : c <= 5;
  return bajo ? `<span class="stk bajo">${porOpcion(p) ? "Pocos" : "Quedan " + c}</span>` : "";
}
function grid() {
  const s = $("q").value.toLowerCase();
  const lc = combos.filter(c => (cat == "all" || cat == "combos") && c.nombre.toLowerCase().includes(s));
  const lista = productos.filter(p => cat != "combos" && (cat == "all" || p.categoria == cat) &&
    (p.nombre.toLowerCase().includes(s) || p.codigo.toLowerCase().includes(s)));
  $("grid").innerHTML = lc.map(c => `
    <button class="p${c.cupo != null && c.cupo <= 0 ? " agot" : ""}" data-c="${c.id}" aria-label="Agregar combo ${esc(c.nombre)}">
      <div class="img">${c.emoji}</div><div class="n">${esc(c.nombre)}</div>
      <div class="pr">${f(c.precio)}</div><span class="plus">+</span>${c.cupo != null && c.cupo <= 0 ? '<span class="stk agotado">Agotado</span>' : ""}
    </button>`).join("") + lista.map(p => `
    <button class="p${cupo(p) != null && cupo(p) <= 0 ? " agot" : ""}" data-i="${p.id}" aria-label="Agregar ${esc(p.nombre)}">
      <div class="img">${p.imagen ? `<img src="${p.imagen}" alt="" loading="lazy">` : p.emoji}</div><div class="n">${esc(p.nombre)}</div>
      <div class="pr">${p.variantes.some(v => v.extra) ? "desde " : ""}${f(p.precio)}</div><span class="plus">+</span>${etiquetaStock(p)}
    </button>`).join("") || '<p class="empty">Ningún producto coincide con la búsqueda.</p>';
}

const bruto = () => cart.reduce((t, l) => t + precioLinea(l) * l.cantidad, 0);
const total = () => Math.round(bruto() * (1 - disc / 100));

function render() {
  $("items").innerHTML = cart.length ? cart.map((l, i) => {
    const p = l.combo ? combo(l.combo) : prod(l.id), det = detalleLinea(l);
    return `<div class="it"><div class="nm">${esc(p.nombre)}${det ? `<small class="ex">${esc(det)}</small>` : ""}<small>${f(precioLinea(l))} c/u</small></div>
      <div class="q"><button data-d="${i}" aria-label="Quitar uno">−</button><b>${l.cantidad}</b>
      <button data-a="${i}" aria-label="Agregar uno">+</button></div><b>${f(precioLinea(l) * l.cantidad)}</b></div>`;
  }).join("") + (note ? `<p class="row" style="padding:10px 0">📝 ${esc(note)}</p>` : "")
    : '<p class="empty">Toca un producto para empezar la orden.</p>';

  const t = total(), base = Math.round(t / 1.19);
  $("sub").textContent = f(base);
  $("iva").textContent = f(t - base);
  $("drow").hidden = !disc;
  $("dsc").textContent = `−${disc}% (${f(bruto() - t)})`;
  $("tot").textContent = f(t);
  $("pt").textContent = "Pagar " + f(t);
  $("bp").disabled = !cart.length;
  $("tk").textContent = "Ticket #" + String(ticket).padStart(4, "0");
  [...$("types").children].forEach(b => b.classList.toggle("on", b.textContent == tipo));
}

function toast(t) {
  const e = $("toast"); e.textContent = t; e.style.display = "block";
  clearTimeout(e._t); e._t = setTimeout(() => e.style.display = "none", 2800);
}
function modal(h) { $("mb").innerHTML = h; $("m").classList.add("open"); }
function cerrar() { $("m").classList.remove("open"); }
function limpiar() { cart = []; disc = 0; note = ""; tipo = "Mesa"; suspendidoId = null; referencia = ""; render(); }

// ===== Elegir tamaño y adicionales =====
function opciones(p) {
  const primera = p.variantes.find(v => !porOpcion(p) || v.stock > 0) || p.variantes[0];
  const nota = v => porOpcion(p) ? (v.stock > 0 ? "Quedan " + v.stock : "Agotado") + (v.extra ? " · + " + f(v.extra) : "")
    : v.extra ? "+ " + f(v.extra) : "Incluido";
  let variante = primera ? primera.id : null, adds = new Set(), cantidad = 1;
  modal(`<h3>${p.imagen ? `<img class="mimg" src="${p.imagen}" alt="">` : p.emoji + " "}${esc(p.nombre)}</h3>
    ${p.variantes.length ? `<h4>${esc(p.opcion)}</h4><div class="chips" id="cv">${p.variantes.map(v =>
      `<button data-v="${v.id}"${porOpcion(p) && v.stock <= 0 ? " disabled" : ""}>${esc(v.nombre)}<small>${nota(v)}</small></button>`).join("")}</div>` : ""}
    ${p.adicionales.length ? `<h4>Adicionales</h4><div class="chips" id="ca">${p.adicionales.map(a =>
      `<button data-a="${a}">${esc(adicionales[a].nombre)}<small>+ ${f(adicionales[a].precio)}</small></button>`).join("")}</div>` : ""}
    <div class="qbox"><button id="qm" aria-label="Menos">−</button><b id="qv">1</b><button id="qp" aria-label="Más">+</button></div>
    <div class="fl"><button class="no" id="x">Cancelar</button><button class="ok" id="y">Agregar</button></div>`);
  const pintar = () => {
    document.querySelectorAll("#cv button").forEach(b => b.classList.toggle("on", b.dataset.v == variante));
    document.querySelectorAll("#ca button").forEach(b => b.classList.toggle("on", adds.has(+b.dataset.a)));
    $("qv").textContent = cantidad;
    $("y").textContent = "Agregar " + f(precioLinea({ id: p.id, variante, adicionales: [...adds] }) * cantidad);
  };
  if ($("cv")) $("cv").onclick = e => { const b = e.target.closest("button"); if (b) { variante = +b.dataset.v; pintar(); } };
  if ($("ca")) $("ca").onclick = e => { const b = e.target.closest("button"); if (b) { const a = +b.dataset.a; adds.has(a) ? adds.delete(a) : adds.add(a); pintar(); } };
  $("qm").onclick = () => { cantidad = Math.max(1, cantidad - 1); pintar(); };
  $("qp").onclick = () => { cantidad++; pintar(); };
  $("x").onclick = cerrar;
  $("y").onclick = () => { agregar(p.id, variante, [...adds], cantidad); cerrar(); };
  pintar();
}

// ===== Eventos =====
$("tabs").onclick = e => { const k = e.target.dataset.k; if (k) { cat = k; tabs(); grid(); } };
$("q").oninput = grid;
$("grid").onclick = e => {
  const b = e.target.closest(".p"); if (!b) return;
  if (b.dataset.c) return agregarCombo(+b.dataset.c);
  const p = prod(b.dataset.i);
  if (sinCupo(p.id)) return;
  p.variantes.length || p.adicionales.length ? opciones(p) : agregar(p.id);
};
$("items").onclick = e => {
  const a = e.target.dataset.a, d = e.target.dataset.d;
  if (a && !(cart[a].combo ? sinCupoCombo(cart[a].combo) : sinCupo(cart[a].id, 1, cart[a].variante))) cart[a].cantidad++;
  if (d && --cart[d].cantidad <= 0) cart.splice(d, 1);
  render();
};
$("types").onclick = e => { if (e.target.tagName == "BUTTON") { tipo = e.target.textContent; render(); } };
$("m").onclick = e => { if (e.target.id == "m") cerrar(); };

$("bc").onclick = () => {
  if (!cart.length) return;
  modal(`<h3>¿Cancelar la orden?</h3><p>Se quitarán todos los productos del ticket.${suspendidoId ? " El pedido suspendido seguirá guardado." : ""}</p>
    <div class="fl"><button class="no" id="x">Volver</button><button class="ok" style="background:var(--red)" id="y">Cancelar orden</button></div>`);
  $("x").onclick = cerrar;
  $("y").onclick = () => { limpiar(); cerrar(); toast("Orden cancelada"); };
};

$("bd").onclick = () => {
  modal(`<h3>Descuento y nota</h3><p>El descuento se aplica al total de la orden.${descMax < 100 ? ` Máximo ${descMax} %.` : ""}</p>
    <input id="di" type="number" min="0" max="${descMax}" placeholder="Descuento %" value="${disc || ""}">
    <input id="ni" placeholder="Nota: sin azúcar, para la mesa 4…" value="${esc(note)}">
    <div class="fl"><button class="no" id="x">Cerrar</button><button class="ok" id="y">Aplicar</button></div>`);
  $("x").onclick = cerrar;
  $("y").onclick = () => { const pedido = Math.max(0, +$("di").value || 0); disc = Math.min(descMax, pedido); if (pedido > descMax) toast("El descuento máximo es " + descMax + " %"); note = $("ni").value.trim(); cerrar(); render(); };
};

$("bs").onclick = () => {
  const t = total(); if (!t) return;
  modal(`<h3>Dividir cuenta</h3><p>Total ${f(t)}</p><input id="pp" type="number" min="2" value="2">
    <p id="rs" style="font-weight:800;color:var(--ink)">${f(t / 2)} por persona</p>
    <p>Para cobrarle a cada uno con un método distinto, usa Pago mixto.</p>
    <div class="fl"><button class="ok" id="y">Listo</button></div>`);
  $("pp").oninput = () => $("rs").textContent = f(t / Math.max(1, +$("pp").value || 1)) + " por persona";
  $("y").onclick = cerrar;
};

// ===== Pedidos suspendidos =====
$("bsu").onclick = () => {
  if (!cart.length) return toast("Agrega productos antes de suspender la orden.");
  modal(`<h3>Suspender orden</h3><p>Queda guardada para cobrarla después.</p>
    <input id="ref" placeholder="Referencia: Mesa 4, Laura, domicilio calle 72…" maxlength="60" value="${esc(referencia)}">
    <div class="fl"><button class="no" id="x">Volver</button><button class="ok" id="y">Suspender</button></div>`);
  $("ref").focus();
  $("x").onclick = cerrar;
  $("y").onclick = async () => {
    try {
      const d = await api("/api/suspendidos", { method: "POST", body: JSON.stringify({
        id: suspendidoId, referencia: $("ref").value,
        datos: { items: cart, descuento_pct: disc, nota: note, tipo } }) });
      $("ns").textContent = d.total; cerrar(); limpiar(); toast("Orden suspendida");
    } catch (e) { if (e.message != "sesión") toast(e.message); }
  };
};

$("br").onclick = async () => {
  let lista;
  try { lista = await api("/api/suspendidos"); } catch (e) { return; }
  $("ns").textContent = lista.length;
  const totalDe = d => Math.round(d.items.reduce((t, l) => (l.combo ? combo(l.combo) : prod(l.id)) ? t + precioLinea(l) * l.cantidad : t, 0) * (1 - (d.descuento_pct || 0) / 100));
  modal(`<h3>Pedidos suspendidos</h3>
    ${lista.length ? lista.map(s => `<div class="sp-it"><div><b>${esc(s.referencia)}</b>
      <small>${s.hora} · ${esc(s.usuario)} · ${s.datos.items.reduce((t, l) => t + l.cantidad, 0)} productos · ${f(totalDe(s.datos))}</small></div>
      <div class="bt"><button class="mini" data-del="${s.id}">Eliminar</button><button class="mini ok" data-rec="${s.id}">Recuperar</button></div></div>`).join("")
    : '<p>No hay pedidos suspendidos.</p>'}
    <div class="fl"><button class="no" id="x">Cerrar</button></div>`);
  $("x").onclick = cerrar;
  $("mb").onclick = async e => {
    const rec = e.target.dataset.rec, del = e.target.dataset.del;
    if (rec) {
      if (cart.length) return toast("Cobra o suspende la orden actual antes de recuperar otra.");
      const s = lista.find(x => x.id == rec), d = s.datos;
      cart = d.items.filter(l => l.combo ? combo(l.combo) : prod(l.id)); disc = Math.min(descMax, d.descuento_pct || 0); note = d.nota || ""; tipo = d.tipo || "Mesa";
      suspendidoId = s.id; referencia = s.referencia == "Sin nombre" ? "" : s.referencia; cerrar(); render(); toast("Pedido de " + s.referencia + " recuperado");
    }
    if (del) {
      try { const d = await api("/api/suspendidos/" + del, { method: "DELETE" });
        $("ns").textContent = d.total; e.target.closest(".sp-it").remove(); toast("Pedido eliminado");
        if (del == suspendidoId) suspendidoId = null;
      } catch (err) {}
    }
  };
};

// ===== Cobro =====
$("bp").onclick = () => {
  const t = total();
  modal(`<h3>Cobrar ${f(t)}</h3><p>Elige el método de pago.</p>
    <input id="rf" placeholder="Referencia: mesa, nombre o dirección (opcional)" maxlength="60" value="${esc(referencia)}">
    <div class="methods" id="ms">${METODOS.map(x => `<button class="${x == method ? "on" : ""}">${x}</button>`).join("")}</div>
    <div id="cash"><input id="rc" type="number" placeholder="Efectivo recibido"><p id="cb">Cambio: $0</p></div>
    <div id="mixto">${SIMPLES.map(m => `<div class="mix"><span>${m}</span><input type="number" min="0" step="100" data-m="${m}" placeholder="$0"></div>`).join("")}
      <p class="estado" id="me"></p></div>
    <div class="fl"><button class="no" id="x">Volver</button><button class="ok" id="cf">Confirmar pago</button></div>`);
  const asignado = () => [...document.querySelectorAll("#mixto input")].reduce((s, i) => s + (+i.value || 0), 0);
  const usados = () => [...document.querySelectorAll("#mixto input")].filter(i => +i.value > 0).length;
  const actualizar = () => {
    $("cash").hidden = method != "Efectivo";
    $("mixto").hidden = method != "Pago mixto";
    if (method == "Pago mixto") {
      const a = asignado(), falta = t - a;
      $("me").className = "estado " + (falta == 0 && usados() >= 2 ? "ok" : "mal");
      $("me").textContent = falta > 0 ? "Faltan " + f(falta) : falta < 0 ? "Sobran " + f(-falta) :
        usados() < 2 ? "Usa al menos dos métodos" : "Cuadra con el total";
      $("cf").disabled = falta != 0 || usados() < 2;
    } else $("cf").disabled = false;
  };
  $("x").onclick = cerrar;
  $("ms").onclick = e => {
    if (e.target.tagName != "BUTTON") return;
    method = e.target.textContent;
    [...$("ms").children].forEach(b => b.classList.toggle("on", b == e.target));
    actualizar();
  };
  $("mixto").oninput = actualizar;
  $("rc").oninput = () => { const r = +$("rc").value || 0; $("cb").textContent = r < t ? "Faltan " + f(t - r) : "Cambio: " + f(r - t); };
  $("cf").onclick = () => cobrar([...document.querySelectorAll("#mixto input")]
    .filter(i => +i.value > 0).map(i => ({ metodo: i.dataset.m, monto: +i.value })));
  actualizar();
};

// Cada intento de cobro lleva un token. Si la petición se repite igual (doble clic, reintento por mala señal),
// el servidor reconoce el token y devuelve la misma venta en lugar de registrar otra.
let intento = { firma: "", token: "" };
function tokenDeVenta(firma) {
  if (intento.firma != firma) {
    const azar = (crypto.randomUUID ? crypto.randomUUID() : Date.now().toString(36) + Math.random().toString(36).slice(2)).replace(/-/g, "");
    intento = { firma, token: azar.slice(0, 32) };
  }
  return intento.token;
}

function felicitar(metas, uid) {
  // Se marca como ya felicitado para que el panel "Mi rendimiento" no repita el mismo aviso
  try { metas.forEach(m => localStorage.setItem(`felicitado:${uid}:${m.objetivo_id}:${m.inicio}`, "1")); } catch {}
  const texto = metas.map(m => `tu objetivo ${m.periodo.toLowerCase()} de ${f(m.monto)}`).join(" y ");
  modal(`<h3>🎉 ¡Felicitaciones!</h3><p>Alcanzaste ${esc(texto)}. ¡Excelente trabajo!</p>
    <div class="fl"><button class="ok" id="x">Seguir vendiendo</button></div>`);
  $("x").onclick = cerrar;
}

async function cobrar(pagos) {
  $("cf").disabled = true;
  try {
    const cuerpo = {
      items: cart, metodo_pago: method, tipo, referencia: $("rf").value, descuento_pct: disc, nota: note,
      recibido: method == "Efectivo" ? (+$("rc").value || null) : null,
      pagos: method == "Pago mixto" ? pagos : [], suspendido_id: suspendidoId };
    cuerpo.token = tokenDeVenta(JSON.stringify(cuerpo));
    const d = await api("/api/ventas", { method: "POST", body: JSON.stringify(cuerpo) });
    intento = { firma: "", token: "" };
    cerrar();
    if (suspendidoId) $("ns").textContent = Math.max(0, +$("ns").textContent - 1);
    toast(`Pago registrado · ${method} · Ticket #${String(d.ticket).padStart(4, "0")}` + (d.cambio ? ` · Cambio ${f(d.cambio)}` : ""));
    ticket = d.ticket + 1;
    limpiar();
    refrescarStock();
    if (d.metas_logradas && d.metas_logradas.length) setTimeout(() => felicitar(d.metas_logradas, d.usuario_id), 600);
  } catch (e) {
    if (e.message != "sesión") toast(e.message == "Failed to fetch" ? "Sin conexión con el servidor. El pago no se registró." : e.message);
    if (e.message.startsWith("Sin stock") || e.message.startsWith("Sin inventario")) { cerrar(); refrescarStock(); }  // la orden se queda armada para que el cajero la ajuste
    if ($("cf")) $("cf").disabled = false;
  }
}

cargar();
