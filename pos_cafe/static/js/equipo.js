// Dashboard del administrador: comparativo de empleados con filtros por período, fechas y empleados
const $ = id => document.getElementById(id);
const f = n => "$" + Math.round(n).toLocaleString("es-CO");
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const pct = n => String(n).replace(".", ",") + "%";
const dia = iso => new Date(iso + "T12:00:00");
const corta = iso => dia(iso).toLocaleDateString("es-CO", { day: "numeric", month: "short", year: "numeric" });
const NOMBRES = { dia: "Día", semana: "Semana", quincena: "Quincena", mes: "Mes", rango: "Rango" };

function seleccionados() { return [...document.querySelectorAll("#emps input:checked")].map(i => i.value); }

function parametros() {
  const per = $("f-per").value, q = new URLSearchParams({ periodo: per });
  if (per == "rango") { q.set("desde", $("f-desde").value); q.set("hasta", $("f-hasta").value); }
  else q.set("fecha", $("f-ref").value);
  const ids = seleccionados();
  if (ids.length) q.set("usuarios", ids.join(","));
  return q;
}

function graficoVentas(emps) {
  const max = Math.max(...emps.map(e => e.total), 0);
  $("g-ventas").innerHTML = emps.map((e, i) => `<div class="barra-fila ${i == 0 && e.total > 0 ? "lider" : ""}">
    <span class="nm" title="${esc(e.nombre)}">${i == 0 && e.total > 0 ? "🏆 " : ""}${esc(e.nombre)}</span>
    <div class="pista" role="img" aria-label="${esc(e.nombre)}: ${f(e.total)}"><i style="width:${max ? e.total / max * 100 : 0}%"></i></div>
    <span class="vl">${f(e.total)}</span></div>`).join("") || '<div class="empty">Sin empleados para mostrar.</div>';
}

function graficoCumplimiento(emps) {
  const con = emps.filter(e => e.objetivo);
  const escala = Math.max(100, ...con.map(e => e.objetivo.pct));
  $("g-cumpl").innerHTML = con.map(e => `<div class="barra-fila ${e.objetivo.cumplido ? "lider" : ""}">
    <span class="nm" title="${esc(e.nombre)}">${esc(e.nombre)}</span>
    <div class="pista" role="img" aria-label="${esc(e.nombre)}: ${pct(e.objetivo.pct)}"><i style="width:${e.objetivo.pct / escala * 100}%"></i>
      <span class="marca" style="left:${100 / escala * 100}%"></span></div>
    <span class="vl">${pct(e.objetivo.pct)}</span></div>`).join("")
    || '<div class="empty">Nadie tiene objetivo para este período.</div>';
}

function pintar(d) {
  const emps = d.empleados, rango = d.inicio == d.fin ? corta(d.inicio) : corta(d.inicio) + " – " + corta(d.fin);
  $("sub").textContent = `${NOMBRES[d.periodo]} · ${rango}`;
  $("k-total").textContent = f(d.resumen.total);
  $("k-trans").textContent = d.resumen.transacciones;
  $("k-ticket").textContent = f(d.resumen.ticket);
  $("k-lider").textContent = d.resumen.lider || "—";
  graficoVentas(emps); graficoCumplimiento(emps);
  $("filas").innerHTML = emps.map((e, i) => {
    const o = e.objetivo;
    return `<tr><td class="mut">${i + 1}</td>
      <td class="nombre"><a href="/equipo/${e.id}">${esc(e.nombre)}</a>${e.activo ? "" : ' <span class="etiqueta gris">inactivo</span>'}</td>
      <td class="r">${f(e.dia)}</td><td class="r">${f(e.semana)}</td><td class="r">${f(e.mes)}</td>
      <td class="r">${o ? f(o.monto) + (o.origen == "equipo" ? ' <span class="etiqueta gris">general</span>' : "") : '<span class="mut">—</span>'}</td>
      <td>${o ? `<div class="celda-meta"><small><b class="${o.cumplido ? "meta-ok" : ""}">${pct(o.pct)}</b> · falta ${f(o.pendiente)}</small>
        <div class="meta-bar mini-b"><i style="width:${Math.min(100, o.pct)}%"></i></div></div>` : '<span class="mut">Sin objetivo</span>'}</td>
      <td class="r">${e.transacciones}</td><td class="r">${f(e.ticket)}</td></tr>`;
  }).join("") || '<tr><td colspan="9" class="mut">No hay empleados para estos filtros.</td></tr>';
  $("nota-tabla").textContent = `Ventas del día, semana y mes se miden hasta el ${corta(d.referencia)}. Objetivo, cumplimiento, transacciones y ticket corresponden al período elegido.`
    + (d.periodo == "rango" ? " En un rango de fechas no se compara contra objetivos." : "");
}

let pendiente = 0;
async function cargar() {
  const q = parametros(), mio = ++pendiente;
  const r = await fetch("/api/equipo?" + q);
  if (mio != pendiente) return;  // llegó una consulta más nueva
  if (r.redirected || r.status == 401) return location.href = "/login";
  if (!r.ok) { $("sub").textContent = (await r.json().catch(() => ({}))).error || "No se pudo cargar."; return; }
  pintar(await r.json());
}

function ajustarFiltros() {
  const rango = $("f-per").value == "rango";
  $("g-ref").hidden = rango; $("g-desde").hidden = $("g-hasta").hidden = !rango;
}
$("f-per").onchange = () => { ajustarFiltros(); if ($("f-per").value != "rango" || ($("f-desde").value && $("f-hasta").value)) cargar(); };
for (const id of ["f-ref", "f-desde", "f-hasta"]) $(id).onchange = cargar;
$("f-hoy").onclick = () => { $("f-ref").value = $("f-ref").max; $("f-hasta").value = $("f-hasta").max; cargar(); };
$("emps").onchange = () => { const n = seleccionados().length; $("n-sel").textContent = n ? `(${n} seleccionado${n > 1 ? "s" : ""})` : "(todos)"; cargar(); };

ajustarFiltros(); cargar();
setInterval(cargar, 30000);
