/* API 2000: linhas de dispositivos (adicionar/remover) e renderização da avaliação. */
"use strict";
document.addEventListener("DOMContentLoaded", () => {
  const form = document.querySelector("form[data-calculadora]");
  const lista = document.querySelector("[data-lista-dispositivos]");
  if (!form || !lista) return;
  const modelo = document.querySelector("template[data-modelo-dispositivo]");
  const botaoAdicionar = document.querySelector("[data-adicionar-dispositivo]");
  const semDispositivos = document.querySelector("[data-sem-dispositivos]");
  const maximo = Number(botaoAdicionar.dataset.maximo || 10);
  const fmt = (v, casas = 1) => (typeof v === "number" ? EP.formatarNumero(v, casas) : "—");

  function el(tag, classe, texto) {
    const e = document.createElement(tag);
    if (classe) e.className = classe;
    if (texto !== undefined && texto !== null) e.textContent = texto;
    return e;
  }

  /** Reescreve índices de nomes, ids e referências depois de adicionar/remover. */
  function reindexar() {
    const cartoes = lista.querySelectorAll("[data-dispositivo]");
    cartoes.forEach((cartao, i) => {
      cartao.querySelectorAll("[name]").forEach((c) => {
        c.name = c.name.replace(/^dispositivos\.[^.]+\./, `dispositivos.${i}.`);
      });
      cartao.querySelectorAll("[data-erro-para]").forEach((c) => {
        c.dataset.erroPara = c.dataset.erroPara.replace(/^dispositivos\.[^.]+\./, `dispositivos.${i}.`);
      });
      ["id", "for", "aria-describedby"].forEach((atributo) => {
        cartao.querySelectorAll(`[${atributo}]`).forEach((c) => {
          c.setAttribute(atributo, c.getAttribute(atributo).replace(/disp-[^-\s]+-/g, `disp-${i}-`));
        });
      });
      cartao.querySelector("[data-numero-dispositivo]").textContent = String(i + 1);
    });
    semDispositivos.classList.toggle("d-none", cartoes.length > 0);
    botaoAdicionar.disabled = cartoes.length >= maximo;
  }

  function avisarMudanca() {
    form.dispatchEvent(new Event("change", { bubbles: true }));
  }

  botaoAdicionar.addEventListener("click", () => {
    if (lista.querySelectorAll("[data-dispositivo]").length >= maximo) return;
    const novo = modelo.content.firstElementChild.cloneNode(true);
    lista.append(novo);
    reindexar();
    const tag = novo.querySelector('[name$=".tag"]');
    if (tag) tag.focus();
    avisarMudanca();
  });

  lista.addEventListener("click", (evento) => {
    const botao = evento.target.closest("[data-remover-dispositivo]");
    if (!botao) return;
    const cartao = botao.closest("[data-dispositivo]");
    const tag = cartao.querySelector('[name$=".tag"]').value || "sem tag";
    if (!window.confirm(`Remover o dispositivo ${tag}?`)) return;
    cartao.remove();
    reindexar();
    botaoAdicionar.focus();
    avisarMudanca();
  });

  lista.addEventListener("input", (evento) => {
    if (!evento.target.name || !evento.target.name.endsWith(".tag")) return;
    const cartao = evento.target.closest("[data-dispositivo]");
    cartao.querySelector("[data-tag-dispositivo]").textContent = evento.target.value;
  });

  const ROTULO_NIVEL = { success: "success", danger: "danger", warning: "warning", secondary: "secondary" };

  function badge(texto, nivel) {
    const classe = nivel === "warning" ? "text-bg-warning" : `text-bg-${ROTULO_NIVEL[nivel] || "secondary"}`;
    return el("span", `badge ${classe}`, texto);
  }

  form.addEventListener("calculado", (evento) => {
    const { resultados = {}, verificacoes = [], alertas = [] } = evento.detail || {};
    const linhas = resultados.dispositivos || [];

    // Status e capacidades em cada cartão (mesma ordem das linhas enviadas).
    lista.querySelectorAll("[data-dispositivo]").forEach((cartao, i) => {
      const linha = linhas[i];
      const alvo = cartao.querySelector("[data-status-dispositivo]");
      const novo = badge(linha ? linha.status : "—", linha ? linha.nivel : "secondary");
      alvo.className = novo.className;
      alvo.textContent = novo.textContent;
      cartao.querySelector("[data-cap-convertida]").textContent = linha
        ? `pressão ${fmt(linha.cap_pressao_nm3h)} · vácuo ${fmt(linha.cap_vacuo_nm3h)}`
        : "—";
      cartao.querySelector("[data-estimativa]").textContent =
        linha && typeof linha.q_est === "number" ? `${fmt(linha.q_est, 0)} Nm³/h` : "—";
    });

    // Tabela de verificações.
    const corpo = document.querySelector("[data-verificacoes]");
    corpo.replaceChildren();
    verificacoes.forEach((v) => {
      const tr = el("tr");
      tr.append(el("th", null, v.item), el("td", "small", v.criterio));
      tr.firstChild.setAttribute("scope", "row");
      tr.append(el("td", "text-end", fmt(v.capacidade)), el("td", "text-end", fmt(v.requerido)));
      const celula = el("td", "text-nowrap");
      celula.append(badge(v.status, v.nivel));
      if (typeof v.percentual === "number") celula.append(el("span", "ms-1 small", `${fmt(v.percentual, 0)}%`));
      tr.append(celula);
      corpo.append(tr);
    });

    // Resumo na aba.
    const resumo = document.querySelector("[data-resumo-avaliacao]");
    if (resumo) {
      const status = verificacoes.map((v) => v.status);
      let texto = "ATENDE"; let nivel = "success";
      if (status.includes("NÃO ATENDE") || status.includes("FALTANDO")) { texto = "NÃO ATENDE"; nivel = "danger"; }
      else if (status.includes("PENDENTE")) { texto = "PENDENTE"; nivel = "warning"; }
      if (!status.length) { texto = "—"; nivel = "secondary"; }
      resumo.className = `badge ms-1 text-bg-${nivel}`;
      resumo.textContent = texto;
    }
    const contagem = document.querySelector("[data-contagem-alertas]");
    if (contagem) {
      const relevantes = alertas.filter((a) => a.nivel !== "info").length;
      contagem.textContent = String(relevantes);
      contagem.classList.toggle("d-none", relevantes === 0);
      contagem.setAttribute("aria-label", `${relevantes} alertas`);
    }

    // Tabela de dispositivos da avaliação.
    const tabela = document.querySelector("[data-tabela-dispositivos]");
    tabela.replaceChildren();
    if (!linhas.length) {
      const tr = el("tr");
      const td = el("td", "text-body-secondary", "Nenhum dispositivo cadastrado.");
      td.colSpan = 5;
      tr.append(td);
      tabela.append(tr);
    }
    linhas.forEach((l) => {
      const tr = el("tr");
      tr.append(el("td", null, l.tag), el("td", null, l.tipo_rotulo),
        el("td", "text-end", fmt(l.cap_pressao_nm3h)), el("td", "text-end", fmt(l.cap_vacuo_nm3h)));
      const celula = el("td");
      celula.append(badge(l.status, l.nivel));
      tr.append(celula);
      tabela.append(tr);
    });

    // Recomendações.
    const recomendacoes = document.querySelector("[data-recomendacoes]");
    recomendacoes.replaceChildren();
    if ((resultados.recomendacoes || []).length) {
      recomendacoes.append(el("h3", "h6", "Recomendações"));
      const ul = el("ul");
      resultados.recomendacoes.forEach((r) => ul.append(el("li", null, r)));
      recomendacoes.append(ul);
    }
  });

  /** Marca as abas que têm campos com erro (o campo pode estar numa aba escondida). */
  function marcarAbas() {
    document.querySelectorAll("[data-bs-toggle=tab]").forEach((aba) => {
      const painel = document.querySelector(aba.dataset.bsTarget);
      const comErro = Boolean(painel && painel.querySelector(".is-invalid"));
      aba.classList.toggle("text-danger", comErro);
      let marca = aba.querySelector("[data-marca-erro]");
      if (comErro && !marca) {
        marca = el("i", "bi bi-exclamation-circle-fill ms-1");
        marca.dataset.marcaErro = "";
        marca.setAttribute("role", "img");
        marca.setAttribute("aria-label", "contém erros");
        aba.append(marca);
      } else if (!comErro && marca) marca.remove();
    });
  }
  form.addEventListener("invalido", marcarAbas);
  form.addEventListener("calculado", marcarAbas);

  reindexar();
});
