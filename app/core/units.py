"""Formatação e interpretação pt-BR de números e datas (Seção 12).

Conversões de unidade específicas de cada ferramenta entram aqui conforme forem necessárias.
"""

import math
import re
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

FUSO_PADRAO = "America/Sao_Paulo"

_NUMERO_BR = re.compile(r"^[+-]?(\d{1,3}(\.\d{3})+|\d+)(,\d+)?$")


def interpretar_numero(texto: str | float | int) -> float:
    """Converte texto pt-BR em float. Aceita `1.234,56`, `1234,56`, `1234.56` e `-12`.

    Levanta `ValueError` se o texto não for um número válido.
    """
    if isinstance(texto, int | float):
        return float(texto)
    valor = texto.strip().replace(" ", "")
    if not valor:
        raise ValueError("número vazio")
    if _NUMERO_BR.match(valor):
        return float(valor.replace(".", "").replace(",", "."))
    # Ponto como separador decimal (ex.: valor colado de outra fonte), sem vírgula.
    if re.fullmatch(r"[+-]?\d+\.\d+", valor):
        return float(valor)
    raise ValueError(f"número inválido: {texto!r}")


def formatar_numero(valor: float | int | None, casas: int = 2) -> str:
    """Formata com milhar `.` e decimal `,` (ex.: 1234.5 → `1.234,50`). `None` → `—`."""
    if valor is None or (isinstance(valor, float) and math.isnan(valor)):
        return "—"
    texto = f"{valor:,.{casas}f}"
    texto = texto.replace(",", "\0").replace(".", ",").replace("\0", ".")
    if texto.startswith("-") and float(texto[1:].replace(".", "").replace(",", ".")) == 0:
        texto = texto[1:]  # evita "-0,00"
    return texto


def _para_local(momento: datetime, fuso: str) -> datetime:
    if momento.tzinfo is None:  # SQLite devolve datas sem fuso; no banco estão sempre em UTC
        momento = momento.replace(tzinfo=UTC)
    return momento.astimezone(ZoneInfo(fuso))


def formatar_data(momento: datetime | None, fuso: str = FUSO_PADRAO) -> str:
    """`dd/mm/aaaa` no fuso local."""
    if momento is None:
        return "—"
    return _para_local(momento, fuso).strftime("%d/%m/%Y")


def formatar_data_hora(momento: datetime | None, fuso: str = FUSO_PADRAO) -> str:
    """`dd/mm/aaaa hh:mm` no fuso local."""
    if momento is None:
        return "—"
    return _para_local(momento, fuso).strftime("%d/%m/%Y %H:%M")


def formatar_entrada(valor: float | int | None) -> str:
    """Valor para preencher um campo de entrada: sem milhar e sem perder precisão (`1,5`)."""
    if valor is None:
        return ""
    if isinstance(valor, int):
        return str(valor)
    if isinstance(valor, float) and valor.is_integer() and abs(valor) < 1e15:
        return str(int(valor))
    texto = repr(float(valor))
    if "e" in texto or "E" in texto:
        texto = f"{valor:.12f}".rstrip("0").rstrip(".")
    return texto.replace(".", ",")


def formatar_g(valor: float, algarismos: int = 6) -> str:
    """Formato compacto pt-BR para substituições numéricas (`6894,76`, `1,5e-07`)."""
    return f"{valor:.{algarismos}g}".replace(".", ",")


def formatar_auto(valor: float | int | None, algarismos: int = 6) -> str:
    """Até ~6 algarismos significativos com milhar pt-BR (`17.904,9`, `0,00123`, `1,5e-07`)."""
    if valor is None or (isinstance(valor, float) and math.isnan(valor)):
        return "—"
    absoluto = abs(valor)
    if absoluto != 0 and (absoluto >= 1e9 or absoluto < 1e-4):
        return f"{valor:.{algarismos - 1}e}".replace(".", ",")
    casas = (
        0 if absoluto == 0 else max(0, min(8, algarismos - 1 - math.floor(math.log10(absoluto))))
    )
    texto = formatar_numero(valor, casas)
    if "," in texto:
        texto = texto.rstrip("0").rstrip(",")
    return texto
