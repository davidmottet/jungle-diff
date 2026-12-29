"use strict";

// Petits gestes des pages du site ; sans JavaScript, tout y fonctionne quand même.
for (const btn of document.querySelectorAll("[data-copy]")) {
  const input = document.getElementById(btn.dataset.copy);
  input.addEventListener("focus", () => input.select());
  btn.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(input.value);
      btn.textContent = "Copié";
      setTimeout(() => { btn.textContent = "Copier"; }, 2000);
    } catch (e) { input.focus(); }                    // le texte est sélectionné : il reste à le copier au clavier
  });
}
// Après la connexion, on revient au débrief demandé : l'adresse garde ce qui suit le « # ».
for (const form of document.querySelectorAll("form[data-keep-hash]")) {
  form.addEventListener("submit", () => { form.action = form.getAttribute("action") + location.hash; });
}
