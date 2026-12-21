"""Contexto extra da memória de cálculo em PDF (Seção 14.10)."""

from app.core.units import formatar_entrada
from app.ferramentas.api2000 import tabelas as t
from app.ferramentas.api2000.schema import CAMPOS, PADROES
from app.ferramentas.api2000.views import entradas_completas

TITULO_PDF = (
    "Memória de Cálculo – Dimensionamento e Avaliação de Dispositivos de Alívio de Pressão e Vácuo"
)

VAZIO = {
    "TVP": "não informada (→ volátil)",
    "FP": "não informado (→ < 37,8 °C)",
    "Pproj": "não informada (→ peso do teto)",
    "Tbolha": "não informado (→ 15,6 °C)",
}

# (chave em resultados, rótulo, unidade, casas)
CALCULADOS = (
    ("Hm", "Altura molhada Hm", "m", 3),
    ("ATWS", "Área molhada ATWS", "m²", 2),
    ("Vtk", "Volume do tanque Vtk", "m³", 2),
    ("Y", "Fator Y (Tabela 1)", "–", 2),
    ("C", "Fator C (Tabela 2)", "–", 1),
    ("T_bolha_K", "Temperatura de bolha T", "K", 2),
    ("P_teto_kpa", "Pressão do peso do teto", "kPa", 4),
    ("P_lim_mbar", "Limite de pressão P_lim", "mbar", 2),
    ("V_lim_mbar", "Limite de vácuo V_lim", "mbar", 2),
)


def _valor(campo, valor) -> str:
    if valor is None:
        return VAZIO.get(campo.id, "não informado")
    if campo.tipo == "sn":
        return "Sim" if valor == "S" else "Não"
    if campo.tipo == "select_f":
        rotulo, fator = t.TABELA_9.get(valor, (valor, None))
        return f"{rotulo} (F = {formatar_entrada(fator)})" if fator is not None else str(valor)
    return formatar_entrada(valor)


def linhas_entrada(gravadas: dict) -> list[dict]:
    """Campo, valor, unidade e origem ("informado" ou "padrão", com "a confirmar")."""
    brutas = (gravadas or {}).get("entradas") or {}
    completas = entradas_completas(gravadas)["entradas"]
    linhas = []
    for campo in CAMPOS:
        valor = completas.get(campo.id)
        padrao = campo.id not in brutas or brutas.get(campo.id) == PADROES[campo.id]
        linhas.append(
            {
                "grupo": campo.grupo,
                "rotulo": campo.rotulo,
                "valor": _valor(campo, valor),
                # Excel: número fica número; textos (S/N, F, vazio) como na tabela do PDF.
                "valor_planilha": (
                    valor if campo.tipo == "numero" and valor is not None else _valor(campo, valor)
                ),
                "unidade": "" if campo.unidade in ("–", "S/N") else campo.unidade,
                "origem": "padrão" if padrao else "informado",
                "a_confirmar": padrao and campo.a_confirmar,
            }
        )
    return linhas


def contexto_pdf(contexto: dict) -> dict:
    completas = entradas_completas(contexto["entradas"])
    resultados = contexto["resultados"] or {}
    calculados = [
        {"rotulo": r, "valor": resultados.get(k), "unidade": u, "casas": c}
        for k, r, u, c in CALCULADOS
        if resultados.get(k) is not None
    ]
    grupos: list[dict] = []
    for indice, passo in enumerate(contexto["passos"], start=1):
        nome = passo.get("grupo") or "Cálculo"
        if not grupos or grupos[-1]["nome"] != nome:
            grupos.append({"nome": nome, "passos": []})
        grupos[-1]["passos"].append({**passo, "indice": indice})
    textos = dict(t.CHECKLIST)
    cenarios = [
        {"item": i["item"], "descricao": textos.get(i["item"], ""), "observacao": i["observacao"]}
        for i in completas["checklist"]
        if i.get("resposta") == "S"
    ]
    return {
        "t": t,
        "e": completas,
        "linhas_entrada": linhas_entrada(contexto["entradas"]),
        "calculados": calculados,
        "grupos_passos": grupos,
        "cenarios": cenarios,
        "rotulos_tipo": t.TIPOS_DISPOSITIVO,
        "rotulos_base": {k: v[0] for k, v in t.BASES_CURVA.items()},
    }


# (chave em resultados, grandeza, unidade, referência) — aba Resultados do Excel.
RESULTADOS_PLANILHA = (
    ("Hm", "Altura molhada", "m", "Tabela 5, nota a"),
    ("ATWS", "Área molhada ATWS", "m²", "Tabela 5, nota a"),
    ("Vtk", "Volume do tanque", "m³", "§3.3.2.3.1"),
    ("Y", "Fator Y", "–", "Tabela 1"),
    ("C", "Fator C", "–", "Tabela 2"),
    ("VOT", "Expiração térmica VOT", "Nm³/h", "Eq. 7"),
    ("VIT", "Inspiração térmica VIT", "Nm³/h", "Eq. 9"),
    ("Vop", "Expiração por enchimento", "Nm³/h", "Eq. 1 / Eq. 3"),
    ("Vip", "Inspiração por esvaziamento", "Nm³/h", "Eq. 5"),
    ("insp_geral", "Inspiração – método geral", "Nm³/h", "§3.3.2"),
    ("exp_geral", "Expiração – método geral", "Nm³/h", "§3.3.2"),
    ("insp_anexo_a", "Inspiração – Anexo A", "Nm³/h", "Anexo A, Tabela A.3"),
    ("exp_anexo_a", "Expiração – Anexo A", "Nm³/h", "Anexo A, Tabela A.3"),
    ("insp_projeto", "Inspiração de projeto", "Nm³/h", "máx(geral; Anexo A)"),
    ("exp_projeto", "Expiração de projeto", "Nm³/h", "máx(geral; Anexo A)"),
    ("Q", "Calor absorvido no fogo Q", "W", "Tabela 3"),
    ("F", "Fator ambiental F", "–", "Tabela 9"),
    ("T_bolha_K", "Temperatura de bolha", "K", "Eq. 14"),
    ("q_fogo", "Vazão de emergência (projeto)", "Nm³/h", "Eq. 14"),
    ("q_tabela7", "Vazão de emergência – verificação", "Nm³/h", "Tabela 7 / Eq. 16"),
    ("P_teto_kpa", "Pressão do peso do teto", "kPa", "§3.6.2.5"),
    ("P_lim_mbar", "Limite de pressão", "mbar", "Pproj ou peso do teto"),
    ("V_lim_mbar", "Limite de vácuo", "mbar", "Vproj"),
    ("cap_p_normal", "Capacidade de pressão normal instalada", "Nm³/h", "§14.7.2"),
    ("cap_v", "Capacidade de vácuo instalada", "Nm³/h", "§14.7.2"),
    ("cap_p_fogo", "Capacidade de pressão total (fogo)", "Nm³/h", "§3.3.3.3.5"),
    ("conclusao", "Conclusão", "", ""),
)

COLUNAS_DISPOSITIVOS = (
    "Tag",
    "Tipo",
    "Fabricante / modelo",
    "DN (pol)",
    "Set pressão (mbar)",
    "Pressão de alívio (mbar)",
    "Capacidade de pressão (curva)",
    "Set vácuo (mbar)",
    "Vácuo de alívio (mbar)",
    "Capacidade de vácuo (curva)",
    "Base da curva",
    "Corta-chamas",
    "Cap. pressão (Nm³/h)",
    "Cap. vácuo (Nm³/h)",
    "Estimativa Eq. 25 (Nm³/h)",
    "Status",
)


def planilha(contexto: dict) -> dict:
    """Linhas do Excel (Seção 16.2) para a API 2000."""
    completas = entradas_completas(contexto["entradas"])
    resultados = contexto["resultados"] or {}
    ident = completas["identificacao"]
    entradas = [
        (f"Identificação – {rotulo}", ident.get(chave) or None, "", "informado")
        for chave, rotulo in (
            ("estacao", "Estação"),
            ("tag", "Tag do tanque"),
            ("descricao", "Descrição"),
            ("responsavel", "Responsável"),
            ("data", "Data"),
            ("observacoes", "Observações"),
        )
    ]
    for linha in linhas_entrada(contexto["entradas"]):
        origem = linha["origem"] + (" (a confirmar)" if linha["a_confirmar"] else "")
        entradas.append(
            (
                f"{linha['grupo']} – {linha['rotulo']}",
                linha["valor_planilha"],
                linha["unidade"],
                origem,
            )
        )
    textos = dict(t.CHECKLIST)
    for item in completas["checklist"]:
        resposta = {"S": "Sim", "N": "Não"}.get(item.get("resposta"), "não avaliado")
        rotulo = f"Cenário §{item['item']} – {textos.get(item['item'], '')}"
        observacao = f" ({item['observacao']})" if item.get("observacao") else ""
        entradas.append((rotulo, resposta + observacao, "", "informado"))
    entradas.append(("Premissas", completas["premissas"], "", "informado"))

    linhas_resultado = [
        (grandeza, resultados.get(chave), unidade, referencia)
        for chave, grandeza, unidade, referencia in RESULTADOS_PLANILHA
        if chave in resultados
    ]

    calculados = resultados.get("dispositivos") or []
    linhas_disp = []
    for i, d in enumerate(completas["dispositivos"]):
        c = calculados[i] if i < len(calculados) else {}
        linhas_disp.append(
            (
                d["tag"],
                t.TIPOS_DISPOSITIVO.get(d["tipo"], d["tipo"]),
                d["fabricante"] or None,
                d["dn"],
                d["set_pressao"],
                d["p_alivio"],
                d["cap_pressao"],
                d["set_vacuo"],
                d["v_alivio"],
                d["cap_vacuo"],
                t.BASES_CURVA[d["base_curva"]][0],
                "Sim" if d["corta_chamas"] == "S" else "Não",
                c.get("cap_pressao_nm3h"),
                c.get("cap_vacuo_nm3h"),
                c.get("q_est"),
                c.get("status"),
            )
        )
    return {
        "entradas": entradas,
        "resultados": linhas_resultado,
        "dispositivos": {"colunas": COLUNAS_DISPOSITIVOS, "linhas": linhas_disp},
    }
