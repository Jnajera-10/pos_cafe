// Dashboard: ventas del día, ticket promedio, más vendidos, stock bajo y ventas por hora
const $ = id => document.getElementById(id);
const f = n => "$" + Math.round(n).toLocaleString("es-CO");
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const hora = h => (h % 12 || 12) + (h < 12 ? " am" : " pm");
const num = n => Number(n).toLocaleString("es-CO", { maximumFractionDigits: 1 });

// Compara contra el día anterior: ▲ sube, ▼ baja
function delta(el, actual, antes, etiqueta, fmt) {
  if (!antes) { el.textContent = actual ? "Sin ventas " + etiqueta : ""; el.className = "kd"; return; }
  const p = Math.round((actual - antes) / antes * 100);
  el.className = "kd " + (p > 0 ? "pos" : p < 0 ? "neg" : "");
  el.textContent = (p > 0 ? "▲ " : p < 0 ? "▼ " : "= ") + Math.abs(p) + "% vs " + etiqueta + " (" + fmt(antes) + ")";
}

function pintar(d) {
  const ref = d.es_hoy ? "ayer" : "el día anterior";
  const fecha = new Date(d.fecha + "T12:00:00").toLocaleDateString("es-CO", { weekday: "long", day: "numeric", month: "long" });
  $("sub").textContent = fecha.charAt(0).toUpperCase() + fecha.slice(1) +
    (d.anulados ? ` · ${d.anulados} pedido${d.anulados > 1 ? "s" : ""} anulado${d.anulados > 1 ? "s" : ""} (no cuenta${d.anulados > 1 ? "n" : ""})` : "");

  $("k-total").textContent = f(d.total);
  $("k-pedidos").textContent = d.pedidos;
  $("k-ticket").textContent = f(d.ticket);
  delta($("d-total"), d.total, d.anterior.total, ref, f);
  delta($("d-pedidos"), d.pedidos, d.anterior.pedidos, ref, String);
  delta($("d-ticket"), d.ticket, d.anterior.ticket, ref, f);

  // Ventas por hora
  const max = Math.max(...d.por_hora.map(h => h.total), 0);
  const pico = max ? d.por_hora.find(h => h.total == max) : null;
  $("pico").textContent = pico ? `Hora pico: ${hora(pico.hora)} · ${f(pico.total)}` : "";
  $("horas").innerHTML = d.por_hora.map(h => {
    const alto = max ? Math.max(h.total / max * 100, h.total ? 3 : 0) : 0;
    const clase = h.total ? (pico && h.hora == pico.hora ? "pico" : "") : "vacia";
    return `<div class="hcol" title="${hora(h.hora)}: ${f(h.total)} en ${h.pedidos} pedido${h.pedidos == 1 ? "" : "s"}">
      <span class="hval">${h.total ? f(h.total / 1000).replace("$", "") + "k" : ""}</span>
      <div class="hbar"><i class="${clase}" style="height:${alto}%"></i></div><span class="hl">${hora(h.hora)}</span></div>`;
  }).join("");
  $("horas").setAttribute("aria-label", pico ? `Ventas por hora, la hora pico es ${hora(pico.hora)}` : "Ventas por hora, sin ventas");

  // Más vendidos
  const tope = d.mas_vendidos.length ? d.mas_vendidos[0].unidades : 0;
  $("top").innerHTML = d.mas_vendidos.map((p, i) => `<div class="top-it">
      <div class="top-l"><span><b>${i + 1}.</b> ${esc(p.nombre)}</span><b>${p.unidades} und</b></div>
      <div class="top-b"><i style="width:${p.unidades / tope * 100}%"></i></div></div>`).join("")
    || '<div class="empty">Aún no hay ventas en este día.</div>';

  // Stock bajo
  const sb = d.stock_bajo;
  $("bajo-chip").innerHTML = sb.cantidad ? `<span class="estado-chip e-canc">${sb.cantidad} con stock bajo</span>`
    : '<span class="estado-chip e-listo">Todo en orden</span>';
  $("bajos").innerHTML = sb.items.length ? `<table>${sb.items.map(i => `<tr>
      <td><b>${esc(i.nombre)}</b></td>
      <td class="r ${i.stock < 0 ? "neg" : ""}">${num(i.stock)} ${esc(i.unidad)}</td>
      <td class="r mut">mín. ${num(i.minimo)}</td></tr>`).join("")}</table>`
      + (sb.cantidad > sb.items.length ? `<p class="mut mt">y ${sb.cantidad - sb.items.length} más en Inventario</p>` : "")
    : '<div class="empty">Todos los insumos tienen stock suficiente.</div>';
}

async function cargar() {
  const r = await fetch("/api/dashboard?fecha=" + encodeURIComponent($("fecha").value));
  if (r.redirected || r.status == 401) return location.href = "/login";
  if (!r.ok) { $("sub").textContent = "No se pudo cargar el dashboard."; return; }
  pintar(await r.json());
}

$("fecha").onchange = () => { if ($("fecha").value) cargar(); };
$("hoy").onclick = () => { $("fecha").value = $("fecha").max; cargar(); };

cargar();
// Se actualiza solo mientras se mira el día de hoy
setInterval(() => { if ($("fecha").value == $("fecha").max) cargar(); }, 30000);
