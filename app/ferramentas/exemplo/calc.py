"""Conversor de unidades — funções puras (sem banco, sem request, sem data/hora).

`calcular()` nunca lança exceção (D9): erros de domínio viram alertas de nível `erro`.
Mudou o cálculo? Incremente VERSAO_CALCULO e atualize tests/test_calc.py.
"""

from app.core.units import formatar_g
from app.ferramentas.exemplo.schema import Entradas
from app.ferramentas.exemplo.tabelas import FATORES, KELVIN_0C, ZERO_ABSOLUTO_K

VERSAO_CALCULO = "1.0.0"
REFERENCIA = "NIST SP 811 (2008), Apêndice B"


def _para_kelvin(valor: float, unidade: str) -> float:
    if unidade == "K":
        return valor
    if unidade == "°C":
        return valor + KELVIN_0C
    return (valor - 32.0) * 5.0 / 9.0 + KELVIN_0C  # °F: T(°C) = (T(°F) − 32) × 5/9


def _de_kelvin(valor_k: float, unidade: str) -> float:
    if unidade == "K":
        return valor_k
    if unidade == "°C":
        return valor_k - KELVIN_0C
    return (valor_k - KELVIN_0C) * 9.0 / 5.0 + 32.0


def _converter_temperatura(e: Entradas) -> dict:
    kelvin = _para_kelvin(e.valor, e.de)
    if kelvin < ZERO_ABSOLUTO_K:
        return {
            "resultados": {"valor_convertido": None},
            "passos": [],
            "alertas": [
                {
                    "nivel": "erro",
                    "mensagem": f"{formatar_g(e.valor)} {e.de} está abaixo do zero absoluto.",
                    "referencia": "SI: T ≥ 0 K",
                }
            ],
            "verificacoes": [],
        }
    convertido = _de_kelvin(kelvin, e.para)
    passos = [
        {
            "titulo": f"Conversão de {e.de} para K",
            "equacao": {
                "K": "T = T",
                "°C": "T(K) = T(°C) + 273,15",
                "°F": "T(K) = (T(°F) − 32) × 5/9 + 273,15",
            }[e.de],
            "substituicao": f"T = {formatar_g(e.valor)} {e.de}",
            "resultado": kelvin,
            "unidade": "K",
            "referencia": REFERENCIA,
        },
        {
            "titulo": f"Conversão de K para {e.para}",
            "equacao": {
                "K": "T = T",
                "°C": "T(°C) = T(K) − 273,15",
                "°F": "T(°F) = (T(K) − 273,15) × 9/5 + 32",
            }[e.para],
            "substituicao": f"T = {formatar_g(kelvin)} K",
            "resultado": convertido,
            "unidade": e.para,
            "referencia": REFERENCIA,
        },
    ]
    return {
        "resultados": {"valor_convertido": convertido, "unidade": e.para},
        "passos": passos,
        "alertas": [],
        "verificacoes": [],
    }


def _converter_linear(e: Entradas) -> dict:
    fatores = FATORES[e.grandeza]
    f_de, f_para = fatores[e.de], fatores[e.para]
    convertido = e.valor * f_de / f_para
    referencia_un = "Pa" if e.grandeza == "pressao" else "m³/h"
    alertas = []
    if e.grandeza == "pressao" and e.valor < 0:
        alertas.append(
            {
                "nivel": "warning",
                "mensagem": "Valor negativo: válido apenas para pressão manométrica (vácuo).",
                "referencia": None,
            }
        )
    return {
        "resultados": {"valor_convertido": convertido, "unidade": e.para, "fator": f_de / f_para},
        "passos": [
            {
                "titulo": f"Conversão de {e.de} para {e.para}",
                "equacao": "x_destino = x_origem × f_origem / f_destino",
                "substituicao": (
                    f"x = {formatar_g(e.valor)} × {formatar_g(f_de)} / {formatar_g(f_para)}  "
                    f"(f em {referencia_un} por unidade)"
                ),
                "resultado": convertido,
                "unidade": e.para,
                "referencia": REFERENCIA,
            }
        ],
        "alertas": alertas,
        "verificacoes": [],
    }


def calcular(entradas: Entradas) -> dict:
    try:
        if entradas.grandeza == "temperatura":
            return _converter_temperatura(entradas)
        return _converter_linear(entradas)
    except Exception as erro:  # noqa: BLE001 — D9: nunca propagar exceção
        return {
            "resultados": {},
            "passos": [],
            "alertas": [
                {"nivel": "erro", "mensagem": f"Erro no cálculo: {erro}", "referencia": None}
            ],
            "verificacoes": [],
        }
