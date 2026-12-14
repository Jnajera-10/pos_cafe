// Objetivos de ventas: cumplimiento en tiempo real, cambio de monto e historial
const $ = id => document.getElementById(id);
const f = n => "$" + Math.round(n).toLocaleString("es-CO");
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const pct = n => String(n).replace(".", ",") + "%";
const ORDEN = ["dia", "semana", "quincena", "mes"];  // mismo orden que las columnas (el JSON no garantiza el de las claves)
function modal(h) { $("mb").innerHTML = h; $("m").classList.add("open"); }
function cerrar() { $("m").classList.remove("open"); }

function celda(m) {
  if (!m) return '<span class="mut">Sin objetivo</span>';
  return `<div class="celda-meta"><small>${f(m.vendido)} de ${f(m.monto)} · <b class="${m.cumplido ? "meta-ok" : ""}">${pct(m.pct)}</b>${m.origen == "equipo" ? " · general" : ""}</small>
    <div class="meta-bar mini-b"><i style="width:${Math.min(100, m.pct)}%"></i></div></div>`;
}

async function cumplimiento() {
  try {
    const r = await fetch("/api/objetivos/cumplimiento");
    if (r.redirected || r.status == 401) return location.href = "/login";
    if (!r.ok) throw 0;
    const d = await r.json();
    $("cumpl").innerHTML = d.empleados.map(e => `<tr><td class="nombre"><a href="/equipo/${e.id}">${esc(e.nombre)}</a></td>
      ${ORDEN.map(p => `<td>${celda(e.metas[p])}</td>`).join("")}</tr>`).join("")
      || '<tr><td colspan="5" class="mut">No hay recepcionistas activos.</td></tr>';
    $("act").textContent = "Actualizado " + new Date(d.actualizado).toLocaleTimeString("es-CO", { hour: "2-digit", minute: "2-digit" });
  } catch { $("cumpl").innerHTML = '<tr><td colspan="5" class="neg">No se pudo cargar el cumplimiento.</td></tr>'; }
}

function cambiarMonto(b) {
  modal(`<h3>Cambiar monto</h3><p>${esc(b.dataset.titulo)}</p>
    <form method="post" action="/objetivos/${+b.dataset.editar}/editar">
      <label for="nm">Nuevo monto (COP)</label><input class="in" id="nm" name="monto" type="text" inputmode="numeric" autocomplete="off" data-cop required>
      <label for="nn">Motivo (opcional)</label><input class="in" id="nn" name="nota" maxlength="150">
      <div class="fl"><button type="button" class="no" id="x">Cancelar</button><button class="ok">Guardar</button></div>
    </form>`);
  $("nm").value = Number(b.dataset.monto).toLocaleString("es-CO"); $("x").onclick = cerrar;
}

async function historial(id) {
  modal('<h3>Historial</h3><p>Cargando…</p>');
  const r = await fetch(`/api/objetivos/${id}/historial`);
  if (!r.ok) { modal('<h3>Historial</h3><p class="neg">No se pudo cargar.</p><div class="fl"><button class="no" id="x">Cerrar</button></div>'); $("x").onclick = cerrar; return; }
  const d = await r.json();
  modal(`<h3>Historial</h3><p>${esc(d.alcance)} · ${esc(d.periodo)}</p>
    ${d.historial.map(h => `<div class="hist-it"><b>${esc(h.accion)}</b> · ${h.anterior != null ? f(h.anterior) + " → " : ""}${f(h.nuevo)}
      <small>${new Date(h.fecha).toLocaleString("es-CO", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" })} · ${esc(h.por)}${h.nota ? " · " + esc(h.nota) : ""}</small></div>`).join("")}
    <div class="fl"><button class="no" id="x">Cerrar</button></div>`);
  $("x").onclick = cerrar;
}

// Campos de monto: solo dígitos, con separador de miles mientras se escribe (230000 -> 230.000)
document.addEventListener("input", e => {
  if (!e.target.matches("[data-cop]")) return;
  const d = e.target.value.replace(/\D/g, "");
  e.target.value = d ? Number(d).toLocaleString("es-CO") : "";
});

document.addEventListener("click", e => {
  const b = e.target.closest("button");
  if (b && b.dataset.editar) cambiarMonto(b);
  else if (b && b.dataset.hist) historial(+b.dataset.hist);
  else if (e.target.id == "m") cerrar();
});

cumplimiento();
setInterval(() => { if (!$("m").classList.contains("open")) cumplimiento(); }, 30000);
