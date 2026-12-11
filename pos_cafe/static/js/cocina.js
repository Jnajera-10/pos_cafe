// Pantalla de cocina: se actualiza sola cada 5 segundos
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const ATRASO = +$("kds").dataset.atraso;
const BOTON = { "Pendiente": ["Empezar", "En preparación", "b-azul"], "En preparación": ["Marcar listo", "Listo", "b-verde"], "Listo": ["Entregar", "Entregado", "b-gris"] };
let desfase = 0; // diferencia entre el reloj del servidor y el del navegador

function toast(t) { const e = $("toast"); e.textContent = t; e.style.display = "block"; clearTimeout(e._t); e._t = setTimeout(() => e.style.display = "none", 2500); }
const minutos = iso => Math.max(0, Math.floor((Date.now() + desfase - new Date(iso)) / 60000));

function tarjeta(p) {
  const [texto, siguiente, clase] = BOTON[p.estado];
  let tiempo, borde = "";
  if (p.estado == "Listo") { tiempo = "Listo hace " + minutos(p.listo_en) + " min"; borde = "k-listo"; }
  else { const m = minutos(p.fecha); tiempo = m + " min"; if (m >= ATRASO) { tiempo += " · Atrasado"; borde = "k-atraso"; } }
  return `<article class="ktk ${borde}">
    <div class="kt1"><b>#${String(p.id).padStart(4, "0")}</b><span class="kt">${tiempo}</span></div>
    <span class="kmeta">${p.hora} · ${esc(p.tipo)}${p.referencia ? " · " + esc(p.referencia) : ""}</span>
    <div class="kits">${p.items.map(i => `<div><b>${i.cantidad}× ${esc(i.nombre)}</b>${i.detalle ? `<small>${esc(i.detalle)}</small>` : ""}</div>`).join("")}</div>
    ${p.nota ? `<div class="knota">Nota: ${esc(p.nota)}</div>` : ""}
    <button class="kbtn ${clase}" data-id="${p.id}" data-e="${siguiente}">${texto}</button>
  </article>`;
}

async function cargar() {
  try {
    const r = await fetch("/api/pedidos?activos=1");
    if (r.redirected || r.status == 401) return location.href = "/login";
    const d = await r.json();
    desfase = new Date(d.ahora) - Date.now();
    for (const e of ["Pendiente", "En preparación", "Listo"]) {
      const lista = d.pedidos.filter(p => p.estado == e);
      $("n-" + e).textContent = lista.length;
      $("c-" + e).innerHTML = lista.map(tarjeta).join("") || '<p class="kvacio">Sin pedidos</p>';
    }
  } catch { toast("Sin conexión con el servidor. Reintentando…"); }
}

$("kds").onclick = async e => {
  const b = e.target.closest(".kbtn"); if (!b) return;
  b.disabled = true;
  const r = await fetch(`/api/pedidos/${b.dataset.id}/estado`, { method: "POST",
    headers: { "Content-Type": "application/json" }, body: JSON.stringify({ estado: b.dataset.e }) });
  const d = await r.json();
  if (!r.ok) toast(d.error);
  cargar();
};

cargar();
setInterval(cargar, 5000);
