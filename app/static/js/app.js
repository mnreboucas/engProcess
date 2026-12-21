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

  /** Formata com ~6 algarismos significativos (resultados de conversão). */
  function formatarAuto(valor) {
    if (valor === null || valor === undefined || Number.isNaN(valor)) return "—";
    const abs = Math.abs(valor);
    if (abs !== 0 && (abs >= 1e9 || abs < 1e-4)) {
      return Number(valor).toExponential(5).replace(".", ",");
    }
    const casas = abs === 0 ? 0 : Math.max(0, Math.min(8, 5 - Math.floor(Math.log10(abs))));
    return Number(valor).toLocaleString("pt-BR", { maximumFractionDigits: casas });
  }

  const NIVEL_ALERTA = { erro: "danger", danger: "danger", warning: "warning", info: "info" };
  const ICONE_ALERTA = { danger: "x-octagon", warning: "exclamation-triangle", info: "info-circle" };

  function elemento(tag, classe, texto) {
    const el = document.createElement(tag);
    if (classe) el.className = classe;
    if (texto !== undefined && texto !== null) el.textContent = texto;
    return el;
  }

  /**
   * Calculadora com recálculo ao vivo (Seção 9).
   *
   * <form data-calculadora data-url-calcular="..." [data-url-salvar="..."]>
   *   campos com `name`; numéricos com data-tipo="numero" (aceitam "1.234,56");
   *   <div data-erro-para="campo"> recebe a mensagem de validação do campo;
   *   [data-resultado="chave" data-casas="2|auto"], [data-passos], [data-alertas];
   *   botão [data-salvar] grava as entradas na revisão.
   */
  function iniciarCalculadora(form) {
    const urlCalcular = form.dataset.urlCalcular;
    const urlSalvar = form.dataset.urlSalvar;
    const raiz = form.closest("[data-calculadora-raiz]") || document;

    /** Grava `valor` em `alvo` no caminho "a.b.0.c" (segmentos numéricos viram listas). */
    function atribuir(alvo, caminho, valor) {
      const partes = caminho.split(".");
      let atual = alvo;
      partes.forEach((parte, i) => {
        const chave = /^\d+$/.test(parte) ? Number(parte) : parte;
        if (i === partes.length - 1) { atual[chave] = valor; return; }
        if (atual[chave] === undefined) atual[chave] = /^\d+$/.test(partes[i + 1]) ? [] : {};
        atual = atual[chave];
      });
    }

    /** Remove buracos das listas (linhas removidas antes de reindexar). */
    function compactar(valor) {
      if (Array.isArray(valor)) return valor.filter((v) => v !== undefined).map(compactar);
      if (valor && typeof valor === "object") {
        Object.keys(valor).forEach((k) => { valor[k] = compactar(valor[k]); });
      }
      return valor;
    }

    /**
     * Lê os campos com `name`. Nomes com "." montam objetos aninhados
     * ("entradas.H", "dispositivos.0.tag"). Numérico vazio e select vazio viram null.
     */
    function coletar() {
      const dados = {};
      form.querySelectorAll("[name]").forEach((campo) => {
        if (campo.name === "csrf_token" || campo.closest("template")) return;
        let valor;
        if (campo.type === "checkbox") valor = campo.checked;
        else if (campo.dataset.tipo === "numero") {
          if (campo.value.trim() === "") valor = null;
          else {
            const numero = interpretarNumero(campo.value);
            valor = Number.isNaN(numero) ? campo.value : numero;
          }
        } else if (campo.tagName === "SELECT" && campo.value === "") valor = null;
        else valor = campo.value;
        atribuir(dados, campo.name, valor);
      });
      return compactar(dados);
    }

    function limparErros() {
      form.querySelectorAll(".is-invalid").forEach((el) => {
        el.classList.remove("is-invalid");
        el.removeAttribute("aria-invalid");
      });
      form.querySelectorAll("[data-erro-para]").forEach((el) => { el.textContent = ""; });
    }

    function marcarErros(detalhes) {
      const soltos = [];
      (detalhes || []).forEach(({ campo, mensagem }) => {
        const entrada = form.querySelector(`[name="${CSS.escape(campo)}"]`);
        const alvo = form.querySelector(`[data-erro-para="${CSS.escape(campo)}"]`);
        if (entrada) {
          entrada.classList.add("is-invalid");
          entrada.setAttribute("aria-invalid", "true");
        }
        if (alvo) alvo.textContent = mensagem;
        else soltos.push(mensagem);
      });
      toast(soltos.length ? soltos.join(" ") : "Verifique os campos destacados.", "warning");
      form.dispatchEvent(new CustomEvent("invalido", { detail: detalhes, bubbles: true }));
    }

    function renderizar(dados) {
      const resultados = dados.resultados || {};
      raiz.querySelectorAll("[data-resultado]").forEach((el) => {
        const valor = resultados[el.dataset.resultado];
        const casas = el.dataset.casas || "2";
        if (typeof valor === "number") {
          el.textContent = casas === "auto" ? formatarAuto(valor) : formatarNumero(valor, Number(casas));
        } else {
          el.textContent = valor === undefined || valor === null ? "—" : String(valor);
        }
      });

      const alertas = raiz.querySelector("[data-alertas]");
      if (alertas) {
        alertas.replaceChildren();
        (dados.alertas || []).forEach((a) => {
          const nivel = NIVEL_ALERTA[a.nivel] || "info";
          const div = elemento("div", `alert alert-${nivel} d-flex gap-2 mb-2`);
          div.setAttribute("role", nivel === "danger" ? "alert" : "status");
          const icone = elemento("i", `bi bi-${ICONE_ALERTA[nivel]}`);
          icone.setAttribute("aria-hidden", "true");
          const texto = elemento("div", null, a.mensagem);
          if (a.referencia) texto.append(elemento("div", "small text-body-secondary", a.referencia));
          div.append(icone, texto);
          alertas.append(div);
        });
      }

      const passos = raiz.querySelector("[data-passos]");
      if (passos) {
        passos.replaceChildren();
        let grupoAtual = null;
        (dados.passos || []).forEach((p, i) => {
          if (p.grupo && p.grupo !== grupoAtual) {
            grupoAtual = p.grupo;
            const cabecalho = elemento("li", "list-group-item list-group-item-secondary small fw-semibold text-uppercase", p.grupo);
            cabecalho.setAttribute("role", "presentation");
            passos.append(cabecalho);
          }
          const item = elemento("li", "list-group-item");
          item.append(elemento("div", "fw-semibold", `${i + 1}. ${p.titulo}`));
          if (p.equacao) item.append(elemento("div", "font-monospace small", p.equacao));
          if (p.substituicao) item.append(elemento("div", "font-monospace small text-body-secondary", p.substituicao));
          const resultado = typeof p.resultado === "number" ? formatarAuto(p.resultado) : (p.resultado ?? "");
          const linha = elemento("div", "campo-resultado d-inline-block px-2 rounded mt-1", `= ${resultado} ${p.unidade || ""}`.trim());
          item.append(linha);
          if (p.referencia) item.append(elemento("div", "small text-body-secondary mt-1", p.referencia));
          passos.append(item);
        });
      }

      // Ferramentas fazem renderizações próprias ouvindo este evento.
      form.dispatchEvent(new CustomEvent("calculado", { detail: dados, bubbles: true }));
    }

    let ultimaRequisicao = 0;
    async function recalcular() {
      const numero = ++ultimaRequisicao;
      try {
        const { status, dados } = await postJSON(urlCalcular, coletar());
        if (numero !== ultimaRequisicao) return; // resposta antiga: ignora
        limparErros();
        if (status === 200) renderizar(dados);
        else if (status === 400 && dados && dados.erro === "validacao") marcarErros(dados.detalhes);
        else if (status === 401) toast("Sua sessão expirou. Entre novamente.", "danger");
        else toast("Não foi possível calcular agora.", "danger");
      } catch (_) {
        toast("Falha de rede: mantido o último resultado.", "danger");
      }
    }

    async function salvar(botao) {
      botao.disabled = true;
      try {
        const { status, dados } = await postJSON(urlSalvar, coletar());
        limparErros();
        if (status === 200) {
          renderizar(dados);
          toast("Entradas salvas.", "success");
        } else if (status === 400 && dados && dados.erro === "validacao") {
          marcarErros(dados.detalhes);
        } else {
          toast((dados && dados.mensagem) || "Não foi possível salvar.", "danger");
        }
      } catch (_) {
        toast("Falha de rede: as entradas não foram salvas.", "danger");
      } finally {
        botao.disabled = false;
      }
    }

    const agendar = debounce(recalcular, 400);
    if (!form.dataset.somenteLeitura) {
      form.addEventListener("input", agendar);
      form.addEventListener("change", agendar);
    }
    form.addEventListener("submit", (evento) => evento.preventDefault());
    const botaoSalvar = raiz.querySelector("[data-salvar]");
    if (botaoSalvar && urlSalvar) botaoSalvar.addEventListener("click", () => salvar(botaoSalvar));
    recalcular();
    return { recalcular, coletar };
  }

  /** Formulários com data-confirmar="mensagem" pedem confirmação antes de enviar. */
  function iniciarConfirmacoes(raiz = document) {
    raiz.querySelectorAll("form[data-confirmar]").forEach((form) => {
      form.addEventListener("submit", (evento) => {
        if (!window.confirm(form.dataset.confirmar)) evento.preventDefault();
      });
    });
  }

  document.addEventListener("DOMContentLoaded", () => {
    iniciarTooltips();
    iniciarConfirmacoes();
    document.querySelectorAll("form[data-calculadora]").forEach((form) => {
      form.calculadora = iniciarCalculadora(form);
    });
  });

  return {
    csrfToken, formatarNumero, formatarAuto, interpretarNumero, toast, postJSON, debounce,
    iniciarTooltips, iniciarCalculadora,
  };
})();
