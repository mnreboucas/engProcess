/* Utilitários de front-end da plataforma (JavaScript puro, sem frameworks). */
"use strict";

const EP = (() => {
  /** Token CSRF da página, enviado no header X-CSRFToken das chamadas fetch. */
  function csrfToken() {
    const meta = document.querySelector('meta[name="csrf-token"]');
    return meta ? meta.content : "";
  }

  /** Formata número em pt-BR (milhar "." e decimal ","). */
  function formatarNumero(valor, casas = 2) {
    if (valor === null || valor === undefined || Number.isNaN(valor)) return "—";
    return Number(valor).toLocaleString("pt-BR", {
      minimumFractionDigits: casas,
      maximumFractionDigits: casas,
    });
  }

  /** Interpreta texto pt-BR ("1.234,56") como número; devolve NaN se inválido. */
  function interpretarNumero(texto) {
    if (typeof texto === "number") return texto;
    const valor = String(texto).trim().replace(/\s/g, "");
    if (/^[+-]?(\d{1,3}(\.\d{3})+|\d+)(,\d+)?$/.test(valor)) {
      return Number(valor.replace(/\./g, "").replace(",", "."));
    }
    if (/^[+-]?\d+\.\d+$/.test(valor)) return Number(valor);
    return NaN;
  }

  /** Exibe um toast Bootstrap. nivel: success | danger | warning | info. */
  function toast(mensagem, nivel = "info") {
    const area = document.getElementById("toasts");
    if (!area || !window.bootstrap) return;
    const el = document.createElement("div");
    el.className = `toast align-items-center text-bg-${nivel} border-0`;
    el.setAttribute("role", nivel === "danger" ? "alert" : "status");
    const linha = document.createElement("div");
    linha.className = "d-flex";
    const corpo = document.createElement("div");
    corpo.className = "toast-body";
    corpo.textContent = mensagem;
    const fechar = document.createElement("button");
    fechar.type = "button";
    fechar.className = "btn-close btn-close-white me-2 m-auto";
    fechar.setAttribute("data-bs-dismiss", "toast");
    fechar.setAttribute("aria-label", "Fechar");
    linha.append(corpo, fechar);
    el.append(linha);
    area.append(el);
    el.addEventListener("hidden.bs.toast", () => el.remove());
    new bootstrap.Toast(el).show();
  }

  /** POST JSON com CSRF. Resolve com {status, dados}; rejeita só em falha de rede. */
  async function postJSON(url, corpo) {
    const resposta = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Accept: "application/json",
        "X-CSRFToken": csrfToken(),
      },
      credentials: "same-origin",
      body: JSON.stringify(corpo),
    });
    let dados = null;
    try { dados = await resposta.json(); } catch (_) { dados = null; }
    return { status: resposta.status, dados };
  }

  /** Atrasa a execução de fn até `ms` sem novas chamadas (recálculo ao vivo: 400 ms). */
  function debounce(fn, ms = 400) {
    let timer;
    return (...args) => {
      clearTimeout(timer);
      timer = setTimeout(() => fn(...args), ms);
    };
  }

  /** Ativa tooltips Bootstrap declarados com data-bs-toggle="tooltip". */
  function iniciarTooltips(raiz = document) {
    if (!window.bootstrap) return;
    raiz.querySelectorAll('[data-bs-toggle="tooltip"]').forEach((el) => {
      bootstrap.Tooltip.getOrCreateInstance(el);
    });
  }

  document.addEventListener("DOMContentLoaded", () => iniciarTooltips());

  return { csrfToken, formatarNumero, interpretarNumero, toast, postJSON, debounce, iniciarTooltips };
})();
