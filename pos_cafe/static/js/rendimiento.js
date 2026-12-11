// Panel de rendimiento de una persona: ventas por período, metas con barra de progreso e historial
const $ = id => document.getElementById(id);
const f = n => "$" + Math.round(n).toLocaleString("es-CO");
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const pct = n => String(n).replace(".", ",") + "%";
const RAIZ = $("rend"), API = RAIZ.dataset.api, PROPIO = RAIZ.dataset.propio == "1";
const CHIP = { "Pendiente": "e-pend", "En preparación": "e-prep", "Listo": "e-listo", "Entregado": "e-entr", "Cancelado": "e-canc" };
const dia = iso => new Date(iso + "T12:00:00");
const corta = iso => dia(iso).toLocaleDateString("es-CO", { day: "numeric", month: "short" });
const rango = (a, b) => a == b ? corta(a) : corta(a) + " – " + corta(b);
const tk = id => "#" + String(id).padStart(4, "0");
let pagina = 1, paginas = 1, uid = null;

function ventas(n) { return n + (n == 1 ? " venta" : " ventas"); }
function modal(h) { $("mb").innerHTML = h; $("m").classList.add("open"); }
function cerrar() { $("m").classList.remove("open"); }

function tarjetaMeta(o) {
  const ok = o.cumplido;
  return `<div class="card meta">
    <div class="meta-top"><h2>Objetivo ${esc(o.etiqueta.toLowerCase())}</h2>
      <span><span class="etiqueta ${o.origen == "equipo" ? "gris" : ""}">${o.origen == "equipo" ? "General del equipo" : "Individual"}</span>
      <span class="mut"> ${esc(rango(o.inicio, o.fin))}</span></span></div>
    <div class="meta-bar" role="progressbar" aria-valuemin="0" aria-valuemax="100" aria-valuenow="${Math.min(100, o.pct)}"
      aria-label="Avance del objetivo ${esc(o.etiqueta.toLowerCase())}"><i style="width:${Math.min(100, o.pct)}%"></i><b>${pct(o.pct)}</b></div>
    <div class="meta-datos">
      <div><span>Objetivo</span><b>${f(o.monto)}</b></div>
      <div><span>Llevas vendido</span><b>${f(o.vendido)}</b></div>
      <div><span>${ok ? "Superado por" : "Te falta"}</span><b class="${ok ? "meta-ok" : ""}">${f(ok ? o.vendido - o.monto : o.pendiente)}</b></div>
      <div><span>Cumplimiento</span><b class="${ok ? "meta-ok" : ""}">${pct(o.pct)}</b></div>
    </div>
    ${ok ? `<p class="meta-ok mt">🏆 ¡Objetivo cumplido!</p>` : ""}
  </div>`;
}

// Felicitación: una sola vez por objetivo y período, y solo a quien lo logró (no al administrador que mira su panel)
function felicitar(metas) {
  const nuevas = metas.filter(o => {
    const k = `felicitado:${uid}:${o.objetivo_id}:${o.inicio}`;
    try { if (localStorage.getItem(k)) return false; localStorage.setItem(k, "1"); } catch {}
    return true;
  });
  if (!nuevas.length) return;
  modal(`<div class="emoji">🎉</div><h3>¡Felicitaciones!</h3>
    <p>Alcanzaste ${esc(nuevas.map(o => `tu objetivo ${o.etiqueta.toLowerCase()} de ${f(o.monto)}`).join(" y "))}. ¡Excelente trabajo!</p>
    <div class="fl"><button class="ok" id="x">Seguir adelante</button></div>`);
  $("x").onclick = cerrar;
}

async function cargarPanel() {
  const r = await fetch(API + "/rendimiento");
  if (r.redirected || r.status == 401) return location.href = "/login";
  if (!r.ok) { $("sub").textContent = "No se pudo cargar el rendimiento."; return; }
  const d = await r.json();
  uid = d.usuario.id;
  $("sub").textContent = `${d.usuario.nombre} · actualizado ${new Date(d.actualizado).toLocaleTimeString("es-CO", { hour: "2-digit", minute: "2-digit" })}`;
  for (const p of ["dia", "semana", "mes"]) {
    const x = d.periodos[p];
    $("k-" + p).textContent = f(x.total);
    $("s-" + p).textContent = x.ventas ? `${ventas(x.ventas)} · ticket promedio ${f(x.ticket)}` : "Sin ventas";
  }
  $("metas").innerHTML = d.objetivos.length ? `<div class="grafs">${d.objetivos.map(tarjetaMeta).join("")}</div>`
    : `<div class="card"><h2>Objetivo de ventas</h2><p class="mut">${PROPIO ? "Aún no tienes un objetivo asignado. Tu administrador puede asignártelo." : "Este empleado no tiene objetivos asignados."}</p></div>`;
  if (PROPIO) felicitar(d.objetivos.filter(o => o.cumplido));
}

async function cargarVentas() {
  const q = new URLSearchParams({ pagina });
  if ($("desde").value) q.set("desde", $("desde").value);
  if ($("hasta").value) q.set("hasta", $("hasta").value);
  const r = await fetch(API + "/ventas?" + q);
  if (r.redirected || r.status == 401) return location.href = "/login";
  if (!r.ok) { $("ventas").innerHTML = '<tr><td colspan="7" class="neg">No se pudo cargar el historial.</td></tr>'; return; }
  const d = await r.json();
  paginas = d.paginas;
  $("hist-res").textContent = d.cantidad ? `${ventas(d.cantidad)} · ${f(d.total)} · ticket promedio ${f(d.ticket)} (sin contar anuladas)` : "";
  $("ventas").innerHTML = d.ventas.map(v => `<tr ${v.estado == "Cancelado" ? 'class="mut"' : ""}>
    <td><b>${tk(v.id)}</b></td>
    <td>${new Date(v.fecha).toLocaleString("es-CO", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" })}</td>
    <td>${esc(v.tipo || "")}${v.referencia ? " · " + esc(v.referencia) : ""}</td><td>${esc(v.metodo || "")}</td>
    <td class="mut">${esc(v.items)}</td>
    <td class="r"><b>${f(v.total || 0)}</b></td>
    <td><span class="estado-chip ${CHIP[v.estado] || ""}">${esc(v.estado || "")}</span></td></tr>`).join("")
    || '<tr><td colspan="7" class="mut">No hay ventas en este rango.</td></tr>';
  $("pag").textContent = `Página ${d.pagina} de ${paginas}`;
  $("ant").disabled = pagina <= 1; $("sig").disabled = pagina >= paginas;
}

$("ant").onclick = () => { if (pagina > 1) { pagina--; cargarVentas(); } };
$("sig").onclick = () => { if (pagina < paginas) { pagina++; cargarVentas(); } };
$("desde").onchange = $("hasta").onchange = () => { pagina = 1; cargarVentas(); };
$("limpiar").onclick = () => { $("desde").value = $("hasta").value = ""; pagina = 1; cargarVentas(); };
$("m").onclick = e => { if (e.target.id == "m") cerrar(); };

cargarPanel(); cargarVentas();
// El panel se actualiza solo; el historial no cambia de página mientras lo lees
setInterval(() => { if (!$("m").classList.contains("open")) cargarPanel(); }, 30000);
