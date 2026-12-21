/* Conversor: mostra só as unidades da grandeza escolhida. */
"use strict";
document.addEventListener("DOMContentLoaded", () => {
  const grandeza = document.getElementById("grandeza");
  if (!grandeza) return;
  function filtrar() {
    document.querySelectorAll("select[data-unidades]").forEach((select, indice) => {
      let primeiraValida = null;
      select.querySelectorAll("option").forEach((opcao) => {
        const valida = opcao.dataset.grandeza === grandeza.value;
        opcao.hidden = !valida;
        opcao.disabled = !valida;
        if (valida && primeiraValida === null) primeiraValida = opcao;
      });
      const atual = select.selectedOptions[0];
      if (!atual || atual.disabled) {
        const opcoes = [...select.querySelectorAll("option:not([disabled])")];
        (opcoes[Math.min(indice, opcoes.length - 1)] || primeiraValida).selected = true;
      }
    });
  }
  grandeza.addEventListener("change", filtrar);
});
