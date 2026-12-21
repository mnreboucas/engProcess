import importlib
import sys
import textwrap

import pytest
from flask import Flask

from app.core.registry import descobrir_ferramentas, ferramentas_por_categoria

MODULO_FERRAMENTA = """
from flask import Blueprint
from pydantic import BaseModel
from app.core.registry import Ferramenta

bp = Blueprint("{slug}", __name__)

@bp.get("/")
def index():
    return "{slug}"

class Entradas(BaseModel):
    x: float = 0

FERRAMENTA = Ferramenta(
    slug="{slug}", nome="{nome}", categoria="{categoria}", icone="tools",
    descricao="Teste", norma="N/A", versao_calculo="1.0.0", blueprint=bp,
    schema_entradas=Entradas, calcular=lambda e: {{}}, template_pdf="x.html",
)
"""


@pytest.fixture
def pacote_falso(tmp_path, monkeypatch):
    raiz = tmp_path / "ferramentas_teste"
    raiz.mkdir()
    (raiz / "__init__.py").write_text("")

    def adicionar(nome_pasta, conteudo):
        pasta = raiz / nome_pasta
        pasta.mkdir()
        (pasta / "__init__.py").write_text(textwrap.dedent(conteudo))

    monkeypatch.syspath_prepend(str(tmp_path))
    yield adicionar
    for nome in [m for m in sys.modules if m.startswith("ferramentas_teste")]:
        del sys.modules[nome]


def test_descoberta_registra_blueprints(pacote_falso):
    pacote_falso("bomba", MODULO_FERRAMENTA.format(slug="bomba", nome="Bomba", categoria="Bombas"))
    pacote_falso("pv", MODULO_FERRAMENTA.format(slug="pv", nome="PV", categoria="Alívio"))
    pacote_falso("vazio", "")  # sem FERRAMENTA: ignorado

    app = Flask(__name__)
    ferramentas = descobrir_ferramentas(app, importlib.import_module("ferramentas_teste"))

    assert set(ferramentas) == {"bomba", "pv"}
    assert app.test_client().get("/ferramentas/pv/").get_data(as_text=True) == "pv"
    assert list(ferramentas_por_categoria(app)) == ["Alívio", "Bombas"]


def test_slug_duplicado(pacote_falso):
    pacote_falso("a", MODULO_FERRAMENTA.format(slug="dup", nome="A", categoria="C"))
    pacote_falso("b", MODULO_FERRAMENTA.format(slug="dup", nome="B", categoria="C"))
    with pytest.raises(RuntimeError, match="duplicado"):
        descobrir_ferramentas(Flask(__name__), importlib.import_module("ferramentas_teste"))


def test_ferramentas_descobertas(app):
    assert list(app.extensions["ferramentas"]) == ["api2000", "exemplo"]
    assert list(ferramentas_por_categoria(app)) == ["Alívio e segurança", "Utilitários"]


def test_app_sem_ferramentas():
    import types

    vazio = types.ModuleType("vazio")
    vazio.__path__ = []
    app = Flask(__name__)
    assert descobrir_ferramentas(app, vazio) == {}
    assert ferramentas_por_categoria(app) == {}
