// ===== Estado =====
const METODOS = ["Efectivo", "Tarjeta", "Nequi", "Daviplata", "Transferencia", "Pago mixto"];
let productos = [], categorias = [];
let cat = "all", cart = {}, disc = 0, note = "", ticket = 1, method = "Efectivo", tipo = "Mesa";

const $ = id => document.getElementById(id);
const f = n => "$" + Math.round(n).toLocaleString("es-CO");
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const prod = id => productos.find(p => p.id == id);

// ===== Carga del catálogo desde Flask =====
async function cargar() {
  try {
    const r = await fetch("/api/catalogo");
    const d = await r.json();
    productos = d.productos; categorias = d.categorias; ticket = d.siguiente_ticket;
    tabs(); grid(); render();
  } catch {
    $("grid").innerHTML = '<p class="empty">No se pudo cargar el catálogo. Revisa que el servidor esté encendido.</p>';
  }
}

// ===== Render =====
function tabs() {
  const all = [{ slug: "all", nombre: "Todos" }, ...categorias];
  $("tabs").innerHTML = all.map(c => `<button class="${c.slug == cat ? "on" : ""}" data-k="${c.slug}">${esc(c.nombre)}</button>`).join("");
}

function grid() {
  const s = $("q").value.toLowerCase();
  const lista = productos.filter(p => (cat == "all" || p.categoria == cat) &&
    (p.nombre.toLowerCase().includes(s) || p.codigo.toLowerCase().includes(s)));
  $("grid").innerHTML = lista.map(p => `
    <button class="p" data-i="${p.id}" aria-label="Agregar ${esc(p.nombre)}">
      <div class="img">${p.emoji}</div><div class="n">${esc(p.nombre)}</div>
      <div class="pr">${f(p.precio)}</div><span class="plus">+</span>
    </button>`).join("") || '<p class="empty">Ningún producto coincide con la búsqueda.</p>';
}

const bruto = () => Object.keys(cart).reduce((t, id) => t + prod(id).precio * cart[id], 0);
const total = () => Math.round(bruto() * (1 - disc / 100));

function render() {
  const ids = Object.keys(cart);
  $("items").innerHTML = ids.length ? ids.map(id => {
    const p = prod(id);
    return `<div class="it"><div class="nm">${esc(p.nombre)}<small>${f(p.precio)} c/u</small></div>
      <div class="q"><button data-d="${id}" aria-label="Quitar uno">−</button><b>${cart[id]}</b>
      <button data-a="${id}" aria-label="Agregar uno">+</button></div><b>${f(p.precio * cart[id])}</b></div>`;
  }).join("") + (note ? `<p class="row" style="padding:10px 0">📝 ${esc(note)}</p>` : "")
    : '<p class="empty">Toca un producto para empezar la orden.</p>';

  const t = total(), base = Math.round(t / 1.19);
  $("sub").textContent = f(base);
  $("iva").textContent = f(t - base);
  $("drow").hidden = !disc;
  $("dsc").textContent = `−${disc}% (${f(bruto() - t)})`;
  $("tot").textContent = f(t);
  $("pt").textContent = "Pagar " + f(t);
  $("bp").disabled = !ids.length;
  $("tk").textContent = "Ticket #" + String(ticket).padStart(4, "0");
}

function toast(t) {
  const e = $("toast"); e.textContent = t; e.style.display = "block";
  clearTimeout(e._t); e._t = setTimeout(() => e.style.display = "none", 2500);
}
function modal(h) { $("mb").innerHTML = h; $("m").classList.add("open"); }
function cerrar() { $("m").classList.remove("open"); }
function limpiar() { cart = {}; disc = 0; note = ""; render(); }

// ===== Eventos =====
$("tabs").onclick = e => { const k = e.target.dataset.k; if (k) { cat = k; tabs(); grid(); } };
$("q").oninput = grid;
$("grid").onclick = e => { const b = e.target.closest(".p"); if (b) { cart[b.dataset.i] = (cart[b.dataset.i] || 0) + 1; render(); } };
$("items").onclick = e => {
  const a = e.target.dataset.a, d = e.target.dataset.d;
  if (a) cart[a]++;
  if (d && --cart[d] <= 0) delete cart[d];
  render();
};
$("types").onclick = e => {
  if (e.target.tagName != "BUTTON") return;
  tipo = e.target.textContent;
  [...$("types").children].forEach(b => b.classList.toggle("on", b == e.target));
};
$("m").onclick = e => { if (e.target.id == "m") cerrar(); };

$("bc").onclick = () => {
  if (!Object.keys(cart).length) return;
  modal(`<h3>¿Cancelar la orden?</h3><p>Se quitarán todos los productos del ticket.</p>
    <div class="fl"><button class="no" id="x">Volver</button><button class="ok" style="background:var(--red)" id="y">Cancelar orden</button></div>`);
  $("x").onclick = cerrar;
  $("y").onclick = () => { limpiar(); cerrar(); toast("Orden cancelada"); };
};

$("bd").onclick = () => {
  modal(`<h3>Descuento y nota</h3><p>El descuento se aplica al total de la orden.</p>
    <input id="di" type="number" min="0" max="100" placeholder="Descuento %" value="${disc || ""}">
    <input id="ni" placeholder="Nota: sin azúcar, leche deslactosada…" value="${esc(note)}">
    <div class="fl"><button class="no" id="x">Cerrar</button><button class="ok" id="y">Aplicar</button></div>`);
  $("x").onclick = cerrar;
  $("y").onclick = () => { disc = Math.min(100, Math.max(0, +$("di").value || 0)); note = $("ni").value.trim(); cerrar(); render(); };
};

$("bs").onclick = () => {
  const t = total(); if (!t) return;
  modal(`<h3>Dividir cuenta</h3><p>Total ${f(t)}</p><input id="pp" type="number" min="2" value="2">
    <p id="rs" style="font-weight:800;color:var(--ink)">${f(t / 2)} por persona</p>
    <div class="fl"><button class="ok" id="y">Listo</button></div>`);
  $("pp").oninput = () => $("rs").textContent = f(t / Math.max(1, +$("pp").value || 1)) + " por persona";
  $("y").onclick = cerrar;
};

$("bp").onclick = () => {
  const t = total();
  modal(`<h3>Cobrar ${f(t)}</h3><p>Elige el método de pago.</p>
    <div class="methods" id="ms">${METODOS.map(x => `<button class="${x == method ? "on" : ""}">${x}</button>`).join("")}</div>
    <div id="cash"><input id="rc" type="number" placeholder="Efectivo recibido"><p id="cb">Cambio: $0</p></div>
    <div class="fl"><button class="no" id="x">Volver</button><button class="ok" id="cf">Confirmar pago</button></div>`);
  $("cash").hidden = method != "Efectivo";
  $("x").onclick = cerrar;
  $("ms").onclick = e => {
    if (e.target.tagName != "BUTTON") return;
    method = e.target.textContent;
    [...$("ms").children].forEach(b => b.classList.toggle("on", b == e.target));
    $("cash").hidden = method != "Efectivo";
  };
  $("rc").oninput = () => { const r = +$("rc").value || 0; $("cb").textContent = r < t ? "Faltan " + f(t - r) : "Cambio: " + f(r - t); };
  $("cf").onclick = cobrar;
};

async function cobrar() {
  const recibido = method == "Efectivo" ? (+$("rc").value || total()) : null;
  $("cf").disabled = true;
  try {
    const r = await fetch("/api/ventas", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        items: Object.keys(cart).map(id => ({ id: +id, cantidad: cart[id] })),
        metodo_pago: method, tipo, descuento_pct: disc, nota: note, recibido,
        empleado: document.body.dataset.empleado
      })
    });
    const d = await r.json();
    if (!r.ok) { toast(d.error || "No se pudo registrar el pago"); $("cf").disabled = false; return; }
    cerrar();
    toast(`Pago registrado · ${method} · Ticket #${String(d.ticket).padStart(4, "0")}` + (d.cambio ? ` · Cambio ${f(d.cambio)}` : ""));
    ticket = d.ticket + 1;
    limpiar();
  } catch {
    toast("Sin conexión con el servidor. El pago no se registró.");
    $("cf").disabled = false;
  }
}

setInterval(() => $("clock").textContent = new Date().toLocaleString("es-CO",
  { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }), 1000);
cargar();
