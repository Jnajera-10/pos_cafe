// Lista de pedidos del día con filtros y búsqueda
const $ = id => document.getElementById(id);
const f = n => "$" + Math.round(n).toLocaleString("es-CO");
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const ADMIN = document.body.dataset.admin == "1";
const CHIP = { "Pendiente": "e-pend", "En preparación": "e-prep", "Listo": "e-listo", "Entregado": "e-entr", "Cancelado": "e-canc" };
let estado = "", pedidos = [], tBusqueda;

function toast(t) { const e = $("toast"); e.textContent = t; e.style.display = "block"; clearTimeout(e._t); e._t = setTimeout(() => e.style.display = "none", 2500); }
function modal(h) { $("mb").innerHTML = h; $("m").classList.add("open"); }
function cerrar() { $("m").classList.remove("open"); }
const tk = id => "#" + String(id).padStart(4, "0");

async function cargar() {
  const r = await fetch(`/api/pedidos?estado=${encodeURIComponent(estado)}&q=${encodeURIComponent($("bq").value)}`);
  if (r.redirected || r.status == 401) return location.href = "/login";
  pedidos = (await r.json()).pedidos;
  $("filas").innerHTML = pedidos.map(p => `<tr class="fila" data-id="${p.id}">
    <td><b>${tk(p.id)}</b></td><td>${p.hora}</td><td>${esc(p.referencia) || '<span class="mut">—</span>'}</td><td>${esc(p.tipo)}</td>
    <td class="mut">${esc(p.items.map(i => (i.cantidad > 1 ? i.cantidad + " " : "") + i.nombre).join(", "))}</td>
    <td class="r"><b>${f(p.total)}</b></td><td><span class="estado-chip ${CHIP[p.estado]}">${p.estado}</span></td>
    <td class="r"><button class="mini" data-ver="${p.id}">Ver</button></td></tr>`).join("")
    || '<tr><td colspan="8" class="mut">No hay pedidos con estos filtros.</td></tr>';
}

function detalle(p) {
  modal(`<h3>Pedido ${tk(p.id)}</h3>
    <p>${p.hora} · ${esc(p.tipo)}${p.referencia ? " · " + esc(p.referencia) : ""} · ${esc(p.metodo)} · Cajero: ${esc(p.cajero)}</p>
    <div class="kits">${p.items.map(i => `<div><b>${i.cantidad}× ${esc(i.nombre)}</b>${i.detalle ? `<small>${esc(i.detalle)}</small>` : ""}</div>`).join("")}</div>
    ${p.nota ? `<div class="knota">Nota: ${esc(p.nota)}</div>` : ""}
    <p class="row big"><span>Total</span><span>${f(p.total)}</span></p>
    <p>Estado: <span class="estado-chip ${CHIP[p.estado]}">${p.estado}</span></p>
    <div class="fl"><button class="no" id="x">Cerrar</button>
    ${ADMIN && p.estado != "Cancelado" ? `<button class="ok" style="background:var(--red)" id="an">Anular pedido</button>` : ""}</div>`);
  $("x").onclick = cerrar;
  if ($("an")) $("an").onclick = () => {
    modal(`<h3>¿Anular el pedido ${tk(p.id)}?</h3><p>Se descuenta de las ventas y del cuadre de caja. Si ya se cobró, devuelve el dinero al cliente.</p>
      <div class="fl"><button class="no" id="x">Volver</button><button class="ok" style="background:var(--red)" id="y">Anular</button></div>`);
    $("x").onclick = cerrar;
    $("y").onclick = async () => {
      const r = await fetch(`/api/pedidos/${p.id}/estado`, { method: "POST",
        headers: { "Content-Type": "application/json" }, body: JSON.stringify({ estado: "Cancelado" }) });
      const d = await r.json();
      cerrar(); toast(r.ok ? "Pedido " + tk(p.id) + " anulado" : d.error); cargar();
    };
  };
}

$("filtros").onclick = e => {
  const b = e.target.closest("button"); if (!b) return;
  estado = b.dataset.e;
  [...$("filtros").children].forEach(x => x.classList.toggle("on", x == b));
  cargar();
};
$("bq").oninput = () => { clearTimeout(tBusqueda); tBusqueda = setTimeout(cargar, 250); };
$("filas").onclick = e => { const fila = e.target.closest(".fila"); if (fila) detalle(pedidos.find(p => p.id == fila.dataset.id)); };
$("m").onclick = e => { if (e.target.id == "m") cerrar(); };

cargar();
setInterval(() => { if (!$("m").classList.contains("open")) cargar(); }, 10000);
