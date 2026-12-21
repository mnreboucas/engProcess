"""Registro e descoberta de ferramentas plugáveis (Seção 5).

Cada ferramenta é um pacote em `app/ferramentas/<slug>/` que expõe `FERRAMENTA`.
`descobrir_ferramentas()` importa os pacotes com `pkgutil`, registra o blueprint de cada um
em `/ferramentas/<slug>` e guarda o objeto em `app.extensions["ferramentas"]`.
"""

import importlib
import pkgutil
from collections.abc import Callable
from dataclasses import dataclass
from types import ModuleType

from flask import Blueprint, Flask
from pydantic import BaseModel

from app.logging_config import obter_logger

log = obter_logger("registry")


@dataclass
class Ferramenta:
    slug: str  # "api2000"
    nome: str  # "Válvulas PV – API 2000"
    categoria: str  # "Alívio e segurança", "Bombas", "Tubulação", "Tanques"...
    icone: str  # nome do Bootstrap Icon, ex. "speedometer2"
    descricao: str
    norma: str  # "API Std 2000, 7ª ed. (2014/2020)"
    versao_calculo: str  # incrementar a cada mudança em calc.py
    blueprint: Blueprint
    schema_entradas: type[BaseModel]
    calcular: Callable[[BaseModel], dict]  # função pura: entradas → resultados + alertas
    template_pdf: str  # "api2000/pdf.html"
    # Opcional: recebe o contexto do PDF e devolve variáveis extras para o template_pdf.
    contexto_pdf: Callable[[dict], dict] | None = None
    titulo_pdf: str | None = None  # padrão: "Memória de cálculo – <nome>"
    # Opcional: linhas das abas Entradas, Resultados e Dispositivos do Excel (Seção 16.2).
    # Recebe {entradas, resultados, passos, alertas, verificacoes, revisao} e devolve
    # {"entradas": [(campo, valor, unidade, origem)], "resultados": [(grandeza, valor, unidade,
    # referência)], "dispositivos": {"colunas": [...], "linhas": [[...]]} | None}.
    planilha: Callable[[dict], dict] | None = None


def descobrir_ferramentas(app: Flask, pacote: ModuleType | None = None) -> dict[str, Ferramenta]:
    if pacote is None:
        import app.ferramentas as pacote  # noqa: PLC0415

    ferramentas: dict[str, Ferramenta] = {}
    for info in sorted(pkgutil.iter_modules(pacote.__path__), key=lambda i: i.name):
        if not info.ispkg:
            continue
        modulo = importlib.import_module(f"{pacote.__name__}.{info.name}")
        ferramenta = getattr(modulo, "FERRAMENTA", None)
        if not isinstance(ferramenta, Ferramenta):
            log.warning("pacote sem FERRAMENTA válida ignorado", extra={"pacote": info.name})
            continue
        if ferramenta.slug in ferramentas:
            raise RuntimeError(f"Slug de ferramenta duplicado: {ferramenta.slug!r}")
        app.register_blueprint(ferramenta.blueprint, url_prefix=f"/ferramentas/{ferramenta.slug}")
        ferramentas[ferramenta.slug] = ferramenta
        log.debug("ferramenta registrada", extra={"slug": ferramenta.slug})

    app.extensions["ferramentas"] = ferramentas
    return ferramentas


def ferramentas_por_categoria(app: Flask) -> dict[str, list[Ferramenta]]:
    """Ferramentas agrupadas por categoria, ambas em ordem alfabética (sidebar e painel)."""
    grupos: dict[str, list[Ferramenta]] = {}
    for ferramenta in app.extensions.get("ferramentas", {}).values():
        grupos.setdefault(ferramenta.categoria, []).append(ferramenta)
    return {
        categoria: sorted(itens, key=lambda f: f.nome)
        for categoria, itens in sorted(grupos.items())
    }
