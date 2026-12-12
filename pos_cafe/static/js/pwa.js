// Instalación de la app (PWA), aviso de conexión y registro del service worker.
(() => {
  const instalada = () => matchMedia("(display-mode: standalone)").matches || navigator.standalone === true;
  const esIOS = /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
  const botones = () => document.querySelectorAll("[data-instalar]");
  let evento = null;

  if ("serviceWorker" in navigator) {
    addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
  }

  const mostrar = (ver) => botones().forEach(b => b.hidden = !ver || instalada());

  // Chrome, Edge y Android avisan cuando la app se puede instalar
  addEventListener("beforeinstallprompt", e => { e.preventDefault(); evento = e; mostrar(true); });
  addEventListener("appinstalled", () => { evento = null; mostrar(false); });
  // Safari (iPhone/iPad) no avisa: se muestra el botón y las instrucciones a mano
  if (esIOS && !instalada()) addEventListener("DOMContentLoaded", () => mostrar(true));

  function ayudaIOS() {
    if (document.getElementById("ayuda-pwa")) return;
    const d = document.createElement("div");
    d.id = "ayuda-pwa"; d.className = "ayuda-pwa"; d.setAttribute("role", "dialog");
    d.innerHTML = "<b>Instalar b´coffe</b><p>Toca el botón <b>Compartir</b> (el cuadro con la flecha hacia arriba) y luego <b>Agregar a pantalla de inicio</b>.</p><button type=\"button\">Entendido</button>";
    d.querySelector("button").onclick = () => d.remove();
    document.body.append(d);
  }

  addEventListener("click", async e => {
    if (!e.target.closest("[data-instalar]")) return;
    if (evento) {
      evento.prompt();
      await evento.userChoice;
      evento = null; mostrar(false);
    } else if (esIOS) ayudaIOS();
  });

  // Aviso cuando se pierde el internet: ventas, caja y pedidos necesitan conexión
  const aviso = document.createElement("div");
  aviso.className = "sin-red"; aviso.setAttribute("role", "alert"); aviso.hidden = true;
  aviso.textContent = "Sin conexión · no se pueden registrar ventas hasta que vuelva el internet";
  const estado = () => aviso.hidden = navigator.onLine;
  addEventListener("online", estado); addEventListener("offline", estado);
  addEventListener("DOMContentLoaded", () => { document.body.prepend(aviso); estado(); });
})();
