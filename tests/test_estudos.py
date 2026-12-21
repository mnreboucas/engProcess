"""Telas de estudos e fluxo completo via HTTP (critérios de aceite da Fase 2)."""

import re

import pytest
from sqlalchemy import select

from app.core.models import Estudo, Revisao
from app.extensions import db


def criar_estudo_http(client, equipamento, titulo="Conversão de teste"):
    resposta = client.post(
        "/estudos/novo",
        data={"ferramenta": "exemplo", "equipamento": equipamento.id, "titulo": titulo},
    )
    assert resposta.status_code == 302, resposta.get_data(as_text=True)
    return db.session.scalar(select(Estudo).where(Estudo.titulo == titulo))


@pytest.fixture
def estudo(como, equipe, equipamento):
    como("eng")
    return criar_estudo_http(como("eng"), equipamento)


def html(resposta):
    return resposta.get_data(as_text=True)


def test_fluxo_completo_via_http(como, equipe, estudo):
    revisao = estudo.revisao_atual
    rev_id = revisao.id

    cliente = como("eng")
    pagina = html(cliente.get(f"/estudos/{estudo.id}"))
    assert "Enviar para verificação" in pagina and "Rascunho" in pagina
    r = cliente.post(f"/revisoes/{rev_id}/enviar", data={"descricao_revisao": "Emissão inicial"})
    assert r.status_code == 302

    cliente = como("ver")
    pagina = html(cliente.get(f"/estudos/{estudo.id}"))
    assert "Verificar" in pagina and "Devolver" in pagina
    cliente.post(f"/revisoes/{rev_id}/verificar")

    cliente = como("apr")
    assert "Aprovar e emitir" in html(cliente.get(f"/estudos/{estudo.id}"))
    cliente.post(f"/revisoes/{rev_id}/emitir")

    revisao = db.session.get(Revisao, rev_id)
    assert revisao.status == "emitido"
    pagina = html(cliente.get(f"/estudos/{estudo.id}"))
    assert "Emitido" in pagina
    assert revisao.hash_entradas[:12] in pagina
    assert "Aprovado e emitido" in pagina  # histórico


def test_devolucao_com_comentario_via_http(como, equipe, estudo):
    rev_id = estudo.revisao_atual.id
    como("eng").post(f"/revisoes/{rev_id}/enviar", data={})
    cliente = como("ver")

    sem_comentario = cliente.post(f"/revisoes/{rev_id}/devolver", data={"comentario": " "})
    assert sem_comentario.status_code == 302
    assert db.session.get(Revisao, rev_id).status == "em_verificacao"

    cliente.post(f"/revisoes/{rev_id}/devolver", data={"comentario": "Revisar a unidade."})
    revisao = db.session.get(Revisao, rev_id)
    assert revisao.status == "devolvido"
    assert revisao.comentario_verificacao == "Revisar a unidade."

    pagina = html(como("eng").get(f"/estudos/{estudo.id}"))
    assert "Devolvido para correção" in pagina
    assert "Revisar a unidade." in pagina
    assert "Enviar para verificação" in pagina


def test_revisao_emitida_nao_pode_ser_editada_via_http(como, equipe, estudo):
    rev_id = estudo.revisao_atual.id
    como("eng").post(f"/revisoes/{rev_id}/enviar", data={})
    como("ver").post(f"/revisoes/{rev_id}/verificar")
    como("apr").post(f"/revisoes/{rev_id}/emitir")

    cliente = como("eng")
    resposta = cliente.post(
        f"/revisoes/{rev_id}/entradas",
        json={"grandeza": "pressao", "valor": 5, "de": "bar", "para": "kPa"},
    )
    assert resposta.status_code == 409
    assert resposta.get_json()["erro"] == "conflito"
    assert db.session.get(Revisao, rev_id).entradas["valor"] == 1.0

    for acao in ("enviar", "excluir", "recalcular"):
        cliente.post(f"/revisoes/{rev_id}/{acao}", data={})
    assert db.session.get(Revisao, rev_id).status == "emitido"

    tela = html(cliente.get(f"/ferramentas/exemplo/revisao/{rev_id}"))
    assert "congelados" in tela
    assert "Salvar entradas" not in tela
    assert "<fieldset disabled" in tela


def test_nova_revisao_via_http(como, equipe, estudo):
    rev_id = estudo.revisao_atual.id
    como("eng").post(f"/revisoes/{rev_id}/enviar", data={})
    como("ver").post(f"/revisoes/{rev_id}/verificar")
    como("apr").post(f"/revisoes/{rev_id}/emitir")

    cliente = como("eng")
    assert "Nova revisão" in html(cliente.get(f"/estudos/{estudo.id}"))
    resposta = cliente.post(f"/estudos/{estudo.id}/nova-revisao")
    assert resposta.status_code == 302
    assert "/ferramentas/exemplo/revisao/" in resposta.headers["Location"]
    db.session.expire_all()
    assert [r.status for r in db.session.get(Estudo, estudo.id).revisoes] == [
        "emitido",
        "rascunho",
    ]
    # A Rev 0 continua acessível e congelada.
    pagina = html(cliente.get(f"/estudos/{estudo.id}?rev=0"))
    assert "Rev 0" in pagina and "Emitido" in pagina


@pytest.mark.parametrize(
    ("quem", "acao"),
    [("eng", "verificar"), ("apr", "verificar"), ("ver", "emitir"), ("leitor", "verificar")],
)
def test_acoes_sem_perfil_sao_recusadas(como, equipe, estudo, quem, acao):
    rev_id = estudo.revisao_atual.id
    como("eng").post(f"/revisoes/{rev_id}/enviar", data={})
    cliente = como(quem)
    resposta = cliente.post(f"/revisoes/{rev_id}/{acao}", follow_redirects=True)
    assert "não permite" in html(resposta) or "Não é possível" in html(resposta)
    assert db.session.get(Revisao, rev_id).status == "em_verificacao"


def test_leitor_so_ve_emitidos(como, equipe, equipamento, estudo):
    cliente = como("leitor")
    assert estudo.numero not in html(cliente.get("/estudos"))
    assert cliente.get(f"/estudos/{estudo.id}").status_code == 404
    rev_id = estudo.revisao_atual.id
    assert cliente.get(f"/ferramentas/exemplo/revisao/{rev_id}").status_code == 404

    como("eng").post(f"/revisoes/{rev_id}/enviar", data={})
    como("ver").post(f"/revisoes/{rev_id}/verificar")
    como("apr").post(f"/revisoes/{rev_id}/emitir")
    # Nova revisão em rascunho: o leitor continua vendo só a Rev 0 emitida.
    como("eng").post(f"/estudos/{estudo.id}/nova-revisao")

    cliente = como("leitor")
    assert estudo.numero in html(cliente.get("/estudos"))
    pagina = html(cliente.get(f"/estudos/{estudo.id}"))
    assert "Emitido" in pagina and "Rascunho" not in pagina
    assert "Histórico" not in pagina
    assert cliente.get(f"/ferramentas/exemplo/revisao/{rev_id}").status_code == 200


def test_novo_estudo_exige_engenheiro(como, equipe, equipamento):
    assert como("ver").get("/estudos/novo").status_code == 403
    assert como("leitor").post("/estudos/novo", data={}).status_code == 403


def test_novo_estudo_sem_equipamentos(como, equipe):
    assert "Nenhum equipamento cadastrado" in html(como("eng").get("/estudos/novo"))


def test_excluir_rascunho_via_http(como, equipe, estudo):
    cliente = como("eng")
    resposta = cliente.post(f"/revisoes/{estudo.revisao_atual.id}/excluir")
    assert resposta.headers["Location"].endswith("/estudos")
    assert db.session.scalar(select(Estudo)) is None


def test_lista_filtros_e_busca(como, equipe, equipamento):
    cliente = como("eng")
    a = criar_estudo_http(cliente, equipamento, "Tanque de óleo")
    b = criar_estudo_http(cliente, equipamento, "Tanque de água")
    cliente.post(f"/revisoes/{b.revisao_atual.id}/enviar", data={})

    def numeros(consulta):
        return set(re.findall(r"MC-EXEMPLO-\d{4}-\d{4}", html(cliente.get("/estudos" + consulta))))

    assert numeros("") == {a.numero, b.numero}
    assert numeros("?q=óleo") == {a.numero}
    assert numeros("?q=TQ-001") == {a.numero, b.numero}
    # Número exato vai direto ao estudo; com outros filtros, mostra a lista.
    resposta = cliente.get(f"/estudos?q={b.numero.lower()}")
    assert resposta.status_code == 302 and resposta.headers["Location"].endswith(f"/estudos/{b.id}")
    assert numeros(f"?q={b.numero}&status=em_verificacao") == {b.numero}
    assert numeros("?q=EXEMPLO-2026") == {a.numero, b.numero}
    assert numeros("?q=Jordão") == {a.numero, b.numero}  # nome da estação
    assert numeros("?status=em_verificacao") == {b.numero}
    assert numeros("?status=emitido") == set()
    assert numeros(f"?estacao={equipamento.estacao_id}&ferramenta=exemplo") == {a.numero, b.numero}
    assert numeros(f"?autor={equipe['eng2'].id}") == set()
    assert numeros("?de=2000-01-01&ate=2999-12-31") == {a.numero, b.numero}
    assert numeros("?ate=2000-01-01") == set()
    assert numeros("?de=data-invalida") == {a.numero, b.numero}


def test_paginacao(app, como, equipe, equipamento):
    app.config["ESTUDOS_POR_PAGINA"] = 2
    cliente = como("eng")
    for i in range(5):
        criar_estudo_http(cliente, equipamento, f"Estudo {i}")
    pagina1 = html(cliente.get("/estudos"))
    assert "5 estudo(s)" in pagina1
    assert 'aria-label="Paginação"' in pagina1
    assert len(re.findall(r"<tr>", html(cliente.get("/estudos?page=3")))) == 2  # cabeçalho + 1


def test_painel_quadros(como, equipe, equipamento):
    cliente = como("eng")
    estudo = criar_estudo_http(cliente, equipamento)
    assert estudo.numero in html(cliente.get("/"))  # meus rascunhos
    cliente.post(f"/revisoes/{estudo.revisao_atual.id}/enviar", data={})

    assert estudo.numero in html(como("ver").get("/"))  # aguardando verificação
    assert estudo.numero not in html(como("apr").get("/"))
    como("ver").post(f"/revisoes/{estudo.revisao_atual.id}/verificar")
    assert estudo.numero in html(como("apr").get("/"))  # aguardando aprovação
    como("apr").post(f"/revisoes/{estudo.revisao_atual.id}/emitir")
    assert estudo.numero in html(como("leitor").get("/"))  # últimos emitidos


def test_banner_versao_desatualizada(app, como, equipe, estudo, monkeypatch):
    monkeypatch.setattr(app.extensions["ferramentas"]["exemplo"], "versao_calculo", "2.0.0")
    cliente = como("eng")
    for url in (f"/estudos/{estudo.id}", f"/ferramentas/exemplo/revisao/{estudo.revisao_atual.id}"):
        pagina = html(cliente.get(url))
        assert "criado com a versão 1.0.0 do cálculo; a versão atual é 2.0.0" in pagina
        assert "Recalcular com a versão atual" in pagina
    resposta = cliente.post(
        f"/revisoes/{estudo.revisao_atual.id}/recalcular", data={"voltar": "ferramenta"}
    )
    assert "/ferramentas/exemplo/revisao/" in resposta.headers["Location"]
    assert db.session.get(Revisao, estudo.revisao_atual.id).versao_calculo == "2.0.0"


def test_estudo_de_ferramenta_removida(app, como, equipe, estudo, monkeypatch):
    monkeypatch.setitem(app.extensions, "ferramentas", {})
    pagina = html(como("eng").get(f"/estudos/{estudo.id}"))
    assert "não está instalada" in pagina


def test_tela_da_ferramenta(como, equipe, estudo):
    cliente = como("eng")
    tela = html(cliente.get("/ferramentas/exemplo/"))
    assert "Conversor de unidades" in tela and "data-calculadora" in tela
    tela = html(cliente.get(f"/ferramentas/exemplo/revisao/{estudo.revisao_atual.id}"))
    assert "Salvar entradas" in tela and estudo.numero in tela
    # Outro engenheiro vê, mas não edita.
    tela = html(como("eng2").get(f"/ferramentas/exemplo/revisao/{estudo.revisao_atual.id}"))
    assert "Salvar entradas" not in tela
