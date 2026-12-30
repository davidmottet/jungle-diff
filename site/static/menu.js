"use strict";

// Le menu en haut à droite s'ouvre sans JavaScript (c'est un <details>). Ici : le refermer comme on s'y attend.
(() => {
  const menu = document.getElementById("user-menu");
  if (!menu) return;
  const close = () => { menu.open = false; };
  document.addEventListener("click", e => { if (!menu.contains(e.target)) close(); });
  document.addEventListener("keydown", e => {
    if (e.key !== "Escape" || !menu.open) return;
    const inside = menu.contains(document.activeElement);
    close();
    if (inside) menu.querySelector("summary").focus();
  });
  menu.addEventListener("focusout", e => { if (e.relatedTarget && !menu.contains(e.relatedTarget)) close(); });
  menu.querySelectorAll("a").forEach(a => a.addEventListener("click", close));
})();
