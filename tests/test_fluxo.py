"""Regras do fluxo de revisão (Seções 6.2, 6.3, 7 e 7.1) testadas no serviço."""

from datetime import datetime

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.core import fluxo
from app.core.models import Auditoria, Estudo, Revisao, RevisaoImutavel
from app.extensions import db


@pytest.fixture
def estudo(app, equipe, equipamento):
    estudo = fluxo.criar_estudo(equipe["eng"], "exemplo", equipamento, "Conversão de teste")
    db.session.commit()
    return estudo


def acoes(entidade_id=None):
    consulta = select(Auditoria.acao).order_by(Auditoria.id)
    return list(db.session.scalars(consulta))


def levar_ate_emitido(equipe, revisao):
    fluxo.enviar(equipe["eng"], revisao, "Emissão inicial")
    fluxo.verificar(equipe["ver"], revisao)
    fluxo.emitir(equipe["apr"], revisao)
    db.session.commit()


# --------------------------------------------------------------------------- criação e numeração


def test_criar_estudo_numeracao_e_revisao_inicial(estudo):
    ano = datetime.now().year
    assert estudo.numero == f"MC-EXEMPLO-{ano}-0001"
    revisao = estudo.revisao_atual
    assert (revisao.rev, revisao.status) == (0, "rascunho")
    assert revisao.entradas == {"grandeza": "pressao", "valor": 1.0, "de": "bar", "para": "kPa"}
    assert revisao.resultados["resultados"]["valor_convertido"] == pytest.approx(100)
    assert revisao.versao_calculo == "1.0.0"


def test_sequencia_por_ferramenta_e_ano(app, equipe, equipamento, estudo):
    segundo = fluxo.criar_estudo(equipe["eng"], "exemplo", equipamento, "Outro")
    assert segundo.numero.endswith("-0002")
    # Outro ano reinicia a sequência.
    estudo.ano = 2001
    db.session.flush()
    assert fluxo._proximo_sequencial("exemplo", 2001) == 2
    assert fluxo._proximo_sequencial("exemplo", 1999) == 1


def test_formatar_numero_estudo():
    assert fluxo.formatar_numero_estudo("api2000", 2026, 1) == "MC-API2000-2026-0001"


def test_numeracao_tolera_colisao(app, equipe, equipamento, estudo, monkeypatch):
    # Simula outro usuário que pegou o mesmo número entre o SELECT MAX e o INSERT.
    chamadas = iter([1, 2])
    monkeypatch.setattr(fluxo, "_proximo_sequencial", lambda slug, ano: next(chamadas))
    novo = fluxo.criar_estudo(equipe["eng"], "exemplo", equipamento, "Colisão")
    assert novo.numero.endswith("-0002")


def test_so_engenheiro_cria_estudo(equipe, equipamento):
    with pytest.raises(fluxo.SemPermissao):
        fluxo.criar_estudo(equipe["ver"], "exemplo", equipamento, "X")


def test_ferramenta_inexistente(equipe, equipamento):
    with pytest.raises(fluxo.ErroFluxo, match="não está instalada"):
        fluxo.criar_estudo(equipe["eng"], "nao-existe", equipamento, "X")


# --------------------------------------------------------------------------- fluxo completo


def test_fluxo_completo_rascunho_ate_emitido(equipe, estudo):
    revisao = estudo.revisao_atual
    fluxo.enviar(equipe["eng"], revisao, "Emissão inicial")
    assert revisao.status == "em_verificacao" and revisao.enviado_em
    fluxo.verificar(equipe["ver"], revisao)
    assert revisao.status == "verificado"
    assert revisao.verificado_por == equipe["ver"].id and revisao.verificado_em
    fluxo.emitir(equipe["apr"], revisao)
    db.session.commit()

    assert revisao.status == "emitido"
    assert revisao.aprovado_por == equipe["apr"].id and revisao.emitido_em
    assert revisao.descricao_revisao == "Emissão inicial"
    assert revisao.hash_entradas == fluxo.calcular_hash_entradas(revisao.entradas, "1.0.0")
    assert acoes() == ["criar_estudo", "enviar_verificacao", "verificar", "emitir"]


def test_devolucao_com_comentario_e_reenvio(equipe, estudo):
    revisao = estudo.revisao_atual
    fluxo.enviar(equipe["eng"], revisao)
    fluxo.devolver(equipe["ver"], revisao, "  Conferir a unidade de destino.  ")
    db.session.commit()
    assert revisao.status == "devolvido"
    assert revisao.comentario_verificacao == "Conferir a unidade de destino."
    assert revisao.devolvido_em is not None
    devolucao = db.session.scalar(select(Auditoria).where(Auditoria.acao == "devolver"))
    assert devolucao.detalhes["comentario"] == "Conferir a unidade de destino."

    # O autor corrige e reenvia; o comentário é limpo.
    fluxo.salvar_entradas(equipe["eng"], revisao, {**revisao.entradas, "para": "psi"})
    fluxo.enviar(equipe["eng"], revisao)
    assert revisao.status == "em_verificacao"
    assert revisao.comentario_verificacao is None


def test_devolver_exige_comentario(equipe, estudo):
    revisao = estudo.revisao_atual
    fluxo.enviar(equipe["eng"], revisao)
    for vazio in ("", "   ", None):
        with pytest.raises(fluxo.ErroFluxo, match="motivo"):
            fluxo.devolver(equipe["ver"], revisao, vazio)
    assert revisao.status == "em_verificacao"


@pytest.mark.parametrize(
    ("acao", "quem"),
    [
        (fluxo.verificar, "eng"),
        (fluxo.verificar, "apr"),
        (fluxo.emitir, "ver"),
        (fluxo.emitir, "eng"),
    ],
)
def test_perfil_exigido_em_cada_transicao(equipe, estudo, acao, quem):
    revisao = estudo.revisao_atual
    fluxo.enviar(equipe["eng"], revisao)
    if acao is fluxo.emitir:
        fluxo.verificar(equipe["ver"], revisao)
    with pytest.raises(fluxo.SemPermissao):
        acao(equipe[quem], revisao)


def test_so_autor_envia(equipe, estudo):
    with pytest.raises(fluxo.SemPermissao, match="autor"):
        fluxo.enviar(equipe["eng2"], estudo.revisao_atual)


def test_leitor_nao_envia(equipe, estudo):
    with pytest.raises(fluxo.SemPermissao):
        fluxo.enviar(equipe["leitor"], estudo.revisao_atual)


def test_transicoes_fora_de_ordem(equipe, estudo):
    revisao = estudo.revisao_atual
    with pytest.raises(fluxo.ErroFluxo, match="rascunho"):
        fluxo.verificar(equipe["ver"], revisao)
    with pytest.raises(fluxo.ErroFluxo):
        fluxo.emitir(equipe["apr"], revisao)
    with pytest.raises(fluxo.ErroFluxo):
        fluxo.devolver(equipe["ver"], revisao, "x")
    fluxo.enviar(equipe["eng"], revisao)
    with pytest.raises(fluxo.ErroFluxo):
        fluxo.enviar(equipe["eng"], revisao)
    with pytest.raises(fluxo.ErroFluxo):
        fluxo.emitir(equipe["apr"], revisao)  # ainda não verificada


def test_autor_nao_verifica_a_propria_revisao(app, criar_usuario, equipamento):
    duplo = criar_usuario(email="duplo@exemplo.com", perfis=["engenheiro", "verificador"])
    estudo = fluxo.criar_estudo(duplo, "exemplo", equipamento, "X")
    fluxo.enviar(duplo, estudo.revisao_atual)
    with pytest.raises(fluxo.SemPermissao, match="autor"):
        fluxo.verificar(duplo, estudo.revisao_atual)
    with pytest.raises(fluxo.SemPermissao, match="autor"):
        fluxo.devolver(duplo, estudo.revisao_atual, "x")
    app.config["EXIGIR_SEGREGACAO"] = False
    fluxo.verificar(duplo, estudo.revisao_atual)
    assert estudo.revisao_atual.status == "verificado"


def test_admin_pode_tudo(equipe, estudo):
    revisao = estudo.revisao_atual
    admin = equipe["admin"]
    fluxo.enviar(admin, revisao)
    fluxo.verificar(admin, revisao)
    fluxo.emitir(admin, revisao)
    assert revisao.status == "emitido"


def test_enviar_exige_entradas(equipe, estudo):
    revisao = estudo.revisao_atual
    revisao.entradas = None
    revisao.resultados = None
    with pytest.raises(fluxo.ErroFluxo, match="Preencha"):
        fluxo.enviar(equipe["eng"], revisao)


# --------------------------------------------------------------------------- imutabilidade


def test_revisao_emitida_nao_pode_ser_editada(equipe, estudo):
    revisao = estudo.revisao_atual
    levar_ate_emitido(equipe, revisao)
    with pytest.raises(fluxo.ErroFluxo, match="emitid"):
        fluxo.salvar_entradas(equipe["eng"], revisao, revisao.entradas)
    with pytest.raises(fluxo.ErroFluxo):
        fluxo.enviar(equipe["eng"], revisao)
    with pytest.raises(fluxo.ErroFluxo):
        fluxo.excluir_rascunho(equipe["admin"], revisao)


def test_revisao_emitida_e_imutavel_no_banco(equipe, estudo):
    """Mesmo contornando o serviço, o banco recusa alterar uma revisão emitida."""
    revisao = estudo.revisao_atual
    levar_ate_emitido(equipe, revisao)
    hash_original = revisao.hash_entradas

    revisao.entradas = {"grandeza": "pressao", "valor": 99, "de": "bar", "para": "kPa"}
    with pytest.raises(RevisaoImutavel, match="entradas"):
        db.session.commit()
    db.session.rollback()

    revisao.status = "rascunho"
    with pytest.raises(RevisaoImutavel):
        db.session.commit()
    db.session.rollback()

    db.session.delete(revisao)
    with pytest.raises(RevisaoImutavel):
        db.session.commit()
    db.session.rollback()

    recarregada = db.session.get(Revisao, revisao.id)
    assert recarregada.status == "emitido"
    assert recarregada.entradas["valor"] == 1.0
    assert recarregada.hash_entradas == hash_original


def test_hash_estavel_e_sensivel():
    a = fluxo.calcular_hash_entradas({"b": 1, "a": 2}, "1.0.0")
    assert a == fluxo.calcular_hash_entradas({"a": 2, "b": 1}, "1.0.0")
    assert a != fluxo.calcular_hash_entradas({"a": 2, "b": 1}, "1.0.1")
    assert a != fluxo.calcular_hash_entradas({"a": 2, "b": 1.5}, "1.0.0")
    assert len(a) == 64


# --------------------------------------------------------------------------- nova revisão


def test_nova_revisao_copia_entradas(equipe, estudo):
    rev0 = estudo.revisao_atual
    fluxo.salvar_entradas(equipe["eng"], rev0, {**rev0.entradas, "valor": 7})
    levar_ate_emitido(equipe, rev0)

    rev1 = fluxo.nova_revisao(equipe["eng2"], estudo)
    db.session.commit()
    assert (rev1.rev, rev1.status) == (1, "rascunho")
    assert rev1.entradas == rev0.entradas
    assert rev1.elaborado_por == equipe["eng2"].id
    assert rev1.verificado_por is None and rev1.hash_entradas is None
    assert estudo.revisao_atual.id == rev1.id
    assert rev0.status == "emitido"


def test_nova_revisao_so_depois_de_emitida(equipe, estudo):
    with pytest.raises(fluxo.ErroFluxo, match="em andamento"):
        fluxo.nova_revisao(equipe["eng"], estudo)


def test_nova_revisao_exige_engenheiro(equipe, estudo):
    levar_ate_emitido(equipe, estudo.revisao_atual)
    with pytest.raises(fluxo.SemPermissao):
        fluxo.nova_revisao(equipe["ver"], estudo)


# --------------------------------------------------------------------------- edição e versão


def test_salvar_entradas_invalidas(equipe, estudo):
    with pytest.raises(ValidationError):
        fluxo.salvar_entradas(equipe["eng"], estudo.revisao_atual, {"valor": "abc"})


def test_so_autor_edita(equipe, estudo):
    with pytest.raises(fluxo.SemPermissao):
        fluxo.salvar_entradas(equipe["eng2"], estudo.revisao_atual, {})


def test_rascunho_desatualizado_recalcula(app, equipe, estudo, monkeypatch):
    revisao = estudo.revisao_atual
    ferramenta = app.extensions["ferramentas"]["exemplo"]
    monkeypatch.setattr(ferramenta, "versao_calculo", "1.1.0")
    assert revisao.versao_desatualizada
    with pytest.raises(fluxo.ErroFluxo, match="Recalcule"):
        fluxo.enviar(equipe["eng"], revisao)

    fluxo.recalcular_versao_atual(equipe["eng"], revisao)
    db.session.commit()
    assert revisao.versao_calculo == "1.1.0"
    assert not revisao.versao_desatualizada
    registro = db.session.scalar(select(Auditoria).where(Auditoria.acao == "recalcular_versao"))
    assert registro.detalhes["de"] == "1.0.0" and registro.detalhes["para"] == "1.1.0"
    fluxo.enviar(equipe["eng"], revisao)


def test_emitida_nao_fica_desatualizada(app, equipe, estudo, monkeypatch):
    levar_ate_emitido(equipe, estudo.revisao_atual)
    monkeypatch.setattr(app.extensions["ferramentas"]["exemplo"], "versao_calculo", "9.9.9")
    assert not estudo.revisao_atual.versao_desatualizada


# --------------------------------------------------------------------------- exclusão (6.3)


def test_excluir_unico_rascunho_apaga_estudo(equipe, estudo):
    estudo_id = estudo.id
    assert fluxo.excluir_rascunho(equipe["eng"], estudo.revisao_atual) is True
    db.session.commit()
    assert db.session.get(Estudo, estudo_id) is None
    assert acoes()[-1] == "excluir_estudo"


def test_excluir_rascunho_de_revisao_posterior(equipe, estudo):
    levar_ate_emitido(equipe, estudo.revisao_atual)
    rev1 = fluxo.nova_revisao(equipe["eng"], estudo)
    db.session.commit()
    assert fluxo.excluir_rascunho(equipe["eng"], rev1) is False
    db.session.commit()
    assert [r.rev for r in estudo.revisoes] == [0]
    assert acoes()[-1] == "excluir_revisao"


def test_excluir_so_autor_ou_admin(equipe, estudo):
    with pytest.raises(fluxo.SemPermissao):
        fluxo.excluir_rascunho(equipe["eng2"], estudo.revisao_atual)
    assert fluxo.excluir_rascunho(equipe["admin"], estudo.revisao_atual)
