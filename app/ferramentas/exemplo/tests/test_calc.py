"""Casos de referência do conversor (tolerância relativa de 1e-9)."""

import pytest
from pydantic import ValidationError

from app.ferramentas.exemplo.calc import calcular
from app.ferramentas.exemplo.schema import Entradas


def converter(grandeza, valor, de, para):
    return calcular(Entradas(grandeza=grandeza, valor=valor, de=de, para=para))


@pytest.mark.parametrize(
    ("grandeza", "valor", "de", "para", "esperado"),
    [
        ("pressao", 1, "bar", "kPa", 100.0),
        ("pressao", 1, "atm", "psi", 14.6959487755),
        ("pressao", 1, "kgf/cm²", "bar", 0.980665),
        ("pressao", 100, "mmH₂O", "Pa", 980.665),
        # mmHg convencional = 133,322387415 Pa ≠ torr (101325/760 Pa): diferença de 1,4e-7.
        ("pressao", 760, "mmHg", "atm", 1.00000014247),
        ("pressao", 2.5, "MPa", "bar", 25.0),
        ("vazao", 1, "L/s", "m³/h", 3.6),
        ("vazao", 24, "m³/d", "m³/h", 1.0),
        ("vazao", 1000, "bbl/d", "m³/d", 158.987294928),
        ("vazao", 100, "gpm", "m³/h", 22.712470704),
        ("temperatura", 0, "°C", "K", 273.15),
        ("temperatura", 100, "°C", "°F", 212.0),
        ("temperatura", -40, "°F", "°C", -40.0),
        ("temperatura", 15.6, "°C", "°C", 15.6),
    ],
)
def test_conversoes(grandeza, valor, de, para, esperado):
    resultado = converter(grandeza, valor, de, para)
    assert resultado["resultados"]["valor_convertido"] == pytest.approx(esperado, rel=1e-9)
    assert resultado["alertas"] == []
    assert resultado["passos"], "a memória de cálculo deve ter ao menos um passo"
    for passo in resultado["passos"]:
        assert set(passo) == {
            "titulo",
            "equacao",
            "substituicao",
            "resultado",
            "unidade",
            "referencia",
        }


def test_abaixo_do_zero_absoluto_vira_alerta_de_erro():
    resultado = converter("temperatura", -300, "°C", "K")
    assert resultado["resultados"]["valor_convertido"] is None
    assert resultado["alertas"][0]["nivel"] == "erro"


def test_pressao_negativa_gera_aviso():
    resultado = converter("pressao", -0.5, "bar", "kPa")
    assert resultado["resultados"]["valor_convertido"] == pytest.approx(-50)
    assert resultado["alertas"][0]["nivel"] == "warning"


def test_unidade_de_outra_grandeza_e_invalida():
    with pytest.raises(ValidationError, match="não pertence"):
        Entradas(grandeza="pressao", valor=1, de="°C", para="bar")


def test_campo_extra_e_invalido():
    with pytest.raises(ValidationError):
        Entradas.model_validate({"grandeza": "pressao", "valor": 1, "x": 2})


def test_calcular_nunca_lanca(monkeypatch):
    from app.ferramentas.exemplo import calc

    def explode(_):
        raise ZeroDivisionError("divisão por zero")

    monkeypatch.setattr(calc, "_converter_linear", explode)
    resultado = calc.calcular(Entradas())
    assert resultado["alertas"][0]["nivel"] == "erro"


def test_calculo_e_deterministico():
    entradas = Entradas(grandeza="vazao", valor=12.3, de="m³/h", para="bbl/d")
    assert calcular(entradas) == calcular(entradas)


def test_substituicao_em_formato_brasileiro():
    passo = converter("pressao", 2.5, "bar", "psi")["passos"][0]
    assert passo["substituicao"].startswith("x = 2,5 × 100000 / 6894,76")
