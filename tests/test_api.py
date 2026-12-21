"""Endpoints JSON: envelopes da Seção 11.1."""

import pytest

from app.core.models import Revisao
from app.extensions import db

URL = "/ferramentas/exemplo/calcular"


@pytest.fixture
def logado(como, equipe):
    return como("eng")


def test_calcular_sucesso(logado):
    r = logado.post(URL, json={"grandeza": "pressao", "valor": 2, "de": "bar", "para": "kPa"})
    assert r.status_code == 200
    corpo = r.get_json()
    assert set(corpo) == {"resultados", "passos", "alertas", "verificacoes"}
    assert corpo["resultados"]["valor_convertido"] == pytest.approx(200)


def test_calcular_erro_de_dominio_e_200(logado):
    r = logado.post(URL, json={"grandeza": "temperatura", "valor": -500, "de": "°C", "para": "K"})
    assert r.status_code == 200
    assert r.get_json()["alertas"][0]["nivel"] == "erro"


def test_calcular_validacao_400_em_portugues(logado):
    r = logado.post(URL, json={"grandeza": "pressao", "valor": "abc", "de": "bar", "para": "kPa"})
    assert r.status_code == 400
    assert r.get_json() == {
        "erro": "validacao",
        "detalhes": [{"campo": "valor", "mensagem": "Informe um número válido."}],
    }


def test_calcular_validacao_de_regra_do_schema(logado):
    r = logado.post(URL, json={"grandeza": "pressao", "valor": 1, "de": "K", "para": "kPa"})
    detalhe = r.get_json()["detalhes"][0]
    assert detalhe["campo"] == "__raiz__"
    assert "não pertence" in detalhe["mensagem"]


def test_calcular_corpo_invalido(logado):
    assert logado.post(URL, data="não é json", content_type="application/json").status_code == 400
    assert logado.post(URL, json=[1, 2]).status_code == 400


def test_calcular_ferramenta_inexistente(logado):
    r = logado.post("/ferramentas/nada/calcular", json={})
    assert r.status_code == 404
    assert r.get_json() == {"erro": "nao_encontrado"}


def test_calcular_excecao_vira_500_generico(app, logado, monkeypatch):
    def explode(_):
        raise RuntimeError("detalhe interno")

    monkeypatch.setattr(app.extensions["ferramentas"]["exemplo"], "calcular", explode)
    r = logado.post(URL, json={})
    assert r.status_code == 500
    assert r.get_json() == {"erro": "interno"}


def test_calcular_csrf_por_header():
    """O endpoint JSON aceita o token CSRF no header X-CSRFToken (Seção 5.3)."""
    import re

    from app import create_app
    from app.config import TestConfig
    from app.core.models import Usuario
    from tests.conftest import SENHA

    class ComCsrf(TestConfig):
        WTF_CSRF_ENABLED = True

    app = create_app(ComCsrf)
    with app.app_context():
        db.create_all()
        usuario = Usuario(nome="Eng", email="e@e.com", perfis=["engenheiro"])
        usuario.definir_senha(SENHA)
        db.session.add(usuario)
        db.session.commit()

    # Requisições fora de um app context aberto: cada uma tem o seu `g` (cache do token).
    cliente = app.test_client()
    pagina = cliente.get("/login").get_data(as_text=True)
    token = re.search(r'name="csrf_token" type="hidden" value="([^"]+)"', pagina).group(1)
    cliente.post("/login", data={"email": "e@e.com", "senha": SENHA, "csrf_token": token})
    painel = cliente.get("/").get_data(as_text=True)
    token = re.search(r'name="csrf-token" content="([^"]+)"', painel).group(1)

    sem = cliente.post(URL, json={})
    assert sem.status_code == 400 and sem.get_json() == {"erro": "csrf"}
    com = cliente.post(URL, json={}, headers={"X-CSRFToken": token})
    assert com.status_code == 200, com.get_data(as_text=True)

    with app.app_context():
        db.drop_all()


def test_gravar_entradas(como, equipe, equipamento):
    from app.core import fluxo

    estudo = fluxo.criar_estudo(equipe["eng"], "exemplo", equipamento, "X")
    db.session.commit()
    rev_id = estudo.revisao_atual.id
    url = f"/revisoes/{rev_id}/entradas"
    novas = {"grandeza": "vazao", "valor": 10, "de": "L/s", "para": "m³/h"}

    cliente = como("eng")
    r = cliente.post(url, json=novas)
    assert r.status_code == 200
    assert r.get_json()["resultados"]["valor_convertido"] == pytest.approx(36)
    assert db.session.get(Revisao, rev_id).entradas["grandeza"] == "vazao"

    r = cliente.post(url, json={**novas, "valor": "x"})
    assert r.status_code == 400 and r.get_json()["detalhes"][0]["campo"] == "valor"

    r = como("eng2").post(url, json=novas)
    assert r.status_code == 403 and r.get_json()["erro"] == "sem_permissao"

    assert como("eng").post("/revisoes/999/entradas", json=novas).status_code == 404


def test_detalhes_validacao_traduz_restricoes():
    from pydantic import BaseModel, Field, ValidationError

    from app.core.validacao import detalhes_validacao

    class M(BaseModel):
        a: float = Field(gt=0)
        b: int
        c: str = Field(max_length=2)

    with pytest.raises(ValidationError) as erro:
        M.model_validate({"a": -1, "c": "abc"})
    mensagens = {d["campo"]: d["mensagem"] for d in detalhes_validacao(erro.value)}
    assert mensagens == {
        "a": "Deve ser maior que 0.",
        "b": "Campo obrigatório.",
        "c": "Texto muito longo (máximo de 2 caracteres).",
    }
