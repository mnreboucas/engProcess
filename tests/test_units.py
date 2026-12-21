from datetime import UTC, datetime

import pytest

from app.core.units import (
    formatar_data,
    formatar_data_hora,
    formatar_numero,
    interpretar_numero,
)


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("1.234,56", 1234.56),
        ("1234,56", 1234.56),
        ("1234.56", 1234.56),
        ("-12", -12.0),
        (" 1.000.000 ", 1_000_000.0),
        ("0,5", 0.5),
        (3, 3.0),
        (2.5, 2.5),
    ],
)
def test_interpretar_numero(texto, esperado):
    assert interpretar_numero(texto) == pytest.approx(esperado)


@pytest.mark.parametrize("texto", ["", "abc", "1,2,3", "1.23.4", "12,"])
def test_interpretar_numero_invalido(texto):
    with pytest.raises(ValueError):
        interpretar_numero(texto)


@pytest.mark.parametrize(
    ("valor", "casas", "esperado"),
    [
        (1234.5, 2, "1.234,50"),
        (1234567.891, 1, "1.234.567,9"),
        (12.0, 0, "12"),
        (-0.001, 2, "0,00"),
        (-1500, 0, "-1.500"),
        (None, 2, "—"),
        (float("nan"), 2, "—"),
    ],
)
def test_formatar_numero(valor, casas, esperado):
    assert formatar_numero(valor, casas) == esperado


def test_formatar_datas_em_fuso_local():
    momento = datetime(2026, 1, 2, 2, 30, tzinfo=UTC)  # 01/01 23:30 em São Paulo (UTC−3)
    assert formatar_data(momento) == "01/01/2026"
    assert formatar_data_hora(momento) == "01/01/2026 23:30"


def test_datas_sem_fuso_sao_tratadas_como_utc():
    assert formatar_data_hora(datetime(2026, 6, 15, 12, 0)) == "15/06/2026 09:00"


def test_datas_nulas():
    assert formatar_data(None) == "—"
    assert formatar_data_hora(None) == "—"


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        (None, ""),
        (1.0, "1"),
        (1.5, "1,5"),
        (101325.0, "101325"),
        (-0.25, "-0,25"),
        (1e-7, "0,0000001"),
        (3, "3"),
    ],
)
def test_formatar_entrada(valor, esperado):
    from app.core.units import formatar_entrada

    assert formatar_entrada(valor) == esperado


def test_formatar_g():
    from app.core.units import formatar_g

    assert formatar_g(6894.757293168) == "6894,76"
    assert formatar_g(2.5) == "2,5"
    assert formatar_g(1.5e-7) == "1,5e-07"


@pytest.mark.parametrize(
    ("valor", "esperado"),
    [
        (17904.889, "17.904,9"),
        (100.0, "100"),
        (12.10630875, "12,1063"),
        (0.00123456, "0,00123456"),
        (0, "0"),
        (1.5e-7, "1,50000e-07"),
        (None, "—"),
        (-2.5, "-2,5"),
    ],
)
def test_formatar_auto(valor, esperado):
    from app.core.units import formatar_auto

    assert formatar_auto(valor) == esperado
