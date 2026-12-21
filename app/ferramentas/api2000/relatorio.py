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
