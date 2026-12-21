"""Administração: usuários, estações e equipamentos (só admin)."""

import pytest
from sqlalchemy import select

from app.core.models import Auditoria, Equipamento, Estacao, Usuario
from app.extensions import db
from tests.conftest import SENHA


@pytest.fixture
def admin(como, equipe):
    return como("admin")


@pytest.mark.parametrize(
    "url",
    ["/admin/usuarios", "/admin/estacoes", "/admin/equipamentos", "/admin/usuarios/novo", "/admin"],
)
def test_somente_admin(como, equipe, url):
    assert como("eng").get(url).status_code == 403


def test_admin_redireciona(admin):
    assert admin.get("/admin").headers["Location"].endswith("/admin/usuarios")


def test_criar_usuario_com_perfis_multiplos(admin):
    r = admin.post(
        "/admin/usuarios/novo",
        data={
            "nome": "Novo Eng",
            "email": "Novo@Exemplo.com",
            "perfis": ["engenheiro", "verificador"],
            "ativo": "y",
            "senha": "senha-nova-123",
            "registro_profissional": "RN-1",
        },
    )
    assert r.status_code == 302
    novo = db.session.scalar(select(Usuario).where(Usuario.email == "novo@exemplo.com"))
    assert novo.perfis == ["engenheiro", "verificador"]
    assert novo.verificar_senha("senha-nova-123")
    registro = db.session.scalar(select(Auditoria).where(Auditoria.acao == "criar_usuario"))
    assert "senha-nova-123" not in str(registro.detalhes)


def test_criar_usuario_validacoes(admin):
    base = {"nome": "X", "email": "eng@exemplo.com", "perfis": ["leitor"], "ativo": "y"}
    assert "Já existe um usuário" in admin.post(
        "/admin/usuarios/novo", data={**base, "senha": "senha-nova-123"}
    ).get_data(as_text=True)
    assert "Defina uma senha" in admin.post(
        "/admin/usuarios/novo", data={**base, "email": "x@exemplo.com"}
    ).get_data(as_text=True)
    assert "pelo menos 10" in admin.post(
        "/admin/usuarios/novo", data={**base, "email": "x@exemplo.com", "senha": "curta"}
    ).get_data(as_text=True)


def test_editar_usuario_e_desativar(admin, equipe, client):
    eng = equipe["eng"]
    r = admin.post(
        f"/admin/usuarios/{eng.id}",
        data={"nome": "Eng Editado", "email": eng.email, "perfis": ["engenheiro"]},
    )
    assert r.status_code == 302
    assert db.session.get(Usuario, eng.id).ativo is False
    assert db.session.get(Usuario, eng.id).verificar_senha(SENHA)  # senha mantida
    client.post("/logout")
    assert client.post("/login", data={"email": eng.email, "senha": SENHA}).status_code == 200


def test_admin_nao_remove_o_proprio_admin(admin, equipe):
    eu = equipe["admin"]
    r = admin.post(
        f"/admin/usuarios/{eu.id}",
        data={"nome": "Admin", "email": eu.email, "perfis": ["engenheiro"], "ativo": "y"},
    )
    assert "Você não pode remover" in r.get_data(as_text=True)
    assert db.session.get(Usuario, eu.id).perfis == ["admin"]


def test_estacoes_e_equipamentos(admin):
    assert (
        admin.get("/admin/equipamentos/novo").headers["Location"].endswith("/admin/estacoes/nova")
    )

    admin.post("/admin/estacoes/nova", data={"sigla": "eco jor", "nome": "Jordão", "ativo": "y"})
    estacao = db.session.scalar(select(Estacao))
    assert estacao.sigla == "ECO JOR"
    duplicada = admin.post("/admin/estacoes/nova", data={"sigla": "ECO JOR", "nome": "X"})
    assert "Já existe uma estação" in duplicada.get_data(as_text=True)

    dados = {"estacao_id": estacao.id, "tag": "tq-001", "tipo": "tanque", "descricao": "Óleo"}
    assert admin.post("/admin/equipamentos/novo", data=dados).status_code == 302
    equipamento = db.session.scalar(select(Equipamento))
    assert equipamento.tag == "TQ-001"
    assert "Já existe um equipamento" in admin.post(
        "/admin/equipamentos/novo", data=dados
    ).get_data(as_text=True)

    admin.post(f"/admin/equipamentos/{equipamento.id}", data={**dados, "tipo": "vaso"})
    assert db.session.get(Equipamento, equipamento.id).tipo == "vaso"
    admin.post(f"/admin/estacoes/{estacao.id}", data={"sigla": "ECO JOR", "nome": "Jordão"})
    assert db.session.get(Estacao, estacao.id).ativo is False

    listagem = admin.get(f"/admin/equipamentos?estacao={estacao.id}").get_data(as_text=True)
    assert "TQ-001" in listagem and "Vaso de pressão" in listagem
    acoes = set(db.session.scalars(select(Auditoria.acao)))
    assert {"criar_estacao", "editar_estacao", "criar_equipamento", "editar_equipamento"} <= acoes


def test_estacao_inativa_nao_aparece_em_novo_estudo(como, equipe, equipamento):
    equipamento.estacao.ativo = False
    db.session.commit()
    assert "Nenhum equipamento cadastrado" in como("eng").get("/estudos/novo").get_data(
        as_text=True
    )
