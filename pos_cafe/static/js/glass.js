// Liquid glass: reflejo que sigue al dedo/mouse y estado de scroll de los paneles.
// Solo cambia clases y variables CSS (--mx, --my, --sh); no toca la lógica del POS.
(() => {
  // ---- Reflejo bajo el dedo o el mouse ------------------------------------------------
  const SEL = "header, nav a, .menu-head, .aside-head, .aside-foot, .box, .card, .p, .acts button, .tabs button, .btn";
  let encendido = null, cuadro = 0, ult = null;

  const luz = e => {
    const el = e.target.closest && e.target.closest(SEL);
    if (el !== encendido) {
      if (encendido) encendido.classList.remove("lit");
      encendido = el;
      if (el) el.classList.add("lit");
    }
    if (!el) return;
    ult = { el, x: e.clientX, y: e.clientY };
    if (!cuadro) cuadro = requestAnimationFrame(() => {
      cuadro = 0;
      const r = ult.el.getBoundingClientRect();
      ult.el.style.setProperty("--mx", (ult.x - r.left) + "px");
      ult.el.style.setProperty("--my", (ult.y - r.top) + "px");
    });
  };
  const apagar = () => { if (encendido) { encendido.classList.remove("lit"); encendido = null; } };

  addEventListener("pointermove", luz, { passive: true });
  addEventListener("pointerdown", luz, { passive: true });
  addEventListener("pointerup", e => { if (e.pointerType !== "mouse") apagar(); }, { passive: true });
  addEventListener("pointercancel", apagar, { passive: true });   // el navegador toma el gesto para hacer scroll
  document.documentElement.addEventListener("pointerleave", apagar);

  // ---- Estado de scroll de los paneles ------------------------------------------------
  // sc-top  = ya se desplazó (las barras de cristal se hacen más densas)
  // sc-more = aún hay contenido por debajo (el panel de totales se densifica)
  // scrolling + --sh = mientras se mueve, un brillo recorre las barras según el scroll
  const PANELES = ".menu, aside, .sinpad, .page, .klist";
  const estado = el => {
    el.classList.toggle("sc-top", el.scrollTop > 4);
    el.classList.toggle("sc-more", el.scrollTop + el.clientHeight < el.scrollHeight - 4);
  };
  const temporizadores = new WeakMap();
  const rapido = new WeakSet();

  document.addEventListener("scroll", e => {
    const el = e.target;
    if (!(el instanceof HTMLElement) || !el.matches(PANELES) || rapido.has(el)) return;
    rapido.add(el);
    requestAnimationFrame(() => {
      rapido.delete(el);
      estado(el);
      el.style.setProperty("--sh", ((el.scrollTop * 0.35) % 150 - 25) + "%");
      el.classList.add("scrolling");
      clearTimeout(temporizadores.get(el));
      temporizadores.set(el, setTimeout(() => el.classList.remove("scrolling"), 260));
    });
  }, { capture: true, passive: true });

  // Estado inicial y cuando cambia el contenido (productos que cargan, ítems de la orden)
  const todos = () => document.querySelectorAll(PANELES).forEach(estado);
  const ro = "ResizeObserver" in window ? new ResizeObserver(todos) : null;
  const mo = new MutationObserver(() => requestAnimationFrame(todos));
  addEventListener("DOMContentLoaded", () => {
    todos();
    document.querySelectorAll(PANELES).forEach(p => ro && ro.observe(p));
    ["grid", "items"].forEach(id => { const n = document.getElementById(id); if (n) mo.observe(n, { childList: true, subtree: true }); });
  });
  addEventListener("load", todos);
  addEventListener("resize", todos);
})();
