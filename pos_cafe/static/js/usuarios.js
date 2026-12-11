// Usuarios: ventanas para editar y eliminar (los datos se ponen con .value, nunca como HTML)
const $ = id => document.getElementById(id);
const esc = s => String(s).replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function modal(h) { $("mb").innerHTML = h; $("m").classList.add("open"); }
function cerrar() { $("m").classList.remove("open"); }

function editar(b) {
  modal(`<h3>Editar empleado</h3>
    <form method="post" action="/usuarios/${+b.dataset.editar}/editar">
      <label for="en">Nombre</label><input class="in" id="en" name="nombre" required>
      <label for="eu">Usuario</label><input class="in" id="eu" name="usuario" required autocomplete="off">
      <label for="er">Rol</label><select class="in" id="er" name="rol">${ROLES.map(r => `<option>${esc(r)}</option>`).join("")}</select>
      <label for="ec">Contraseña nueva (déjala vacía para no cambiarla)</label>
      <input class="in" id="ec" name="clave" type="password" minlength="6" autocomplete="new-password">
      <div class="fl"><button type="button" class="no" id="x">Cancelar</button><button class="ok">Guardar</button></div>
    </form>`);
  $("en").value = b.dataset.nombre; $("eu").value = b.dataset.usuario; $("er").value = b.dataset.rol;
  $("x").onclick = cerrar;
}

function eliminar(b) {
  modal(`<h3>¿Eliminar a ${esc(b.dataset.nombre)}?</h3>
    <p>Se borra la cuenta para siempre. Si ya tiene ventas o movimientos registrados no se puede eliminar: en ese caso desactívala para conservar el historial.</p>
    <form method="post" action="/usuarios/${+b.dataset.eliminar}/eliminar">
      <div class="fl"><button type="button" class="no" id="x">Cancelar</button><button class="ok" style="background:var(--red)">Eliminar</button></div>
    </form>`);
  $("x").onclick = cerrar;
}

document.addEventListener("click", e => {
  const b = e.target.closest("button");
  if (b && b.dataset.editar) editar(b);
  else if (b && b.dataset.eliminar) eliminar(b);
  else if (e.target.id == "m") cerrar();
});
