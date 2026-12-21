from sqlalchemy import select

from app.core.models import Auditoria, Usuario
from app.extensions import db

SENHA = "senha-do-admin-1"


def criar(app, *args):
    return app.test_cli_runner().invoke(
        args=["criar-admin", "--nome", "Admin", "--email", "Admin@Exemplo.com", *args]
    )


def test_criar_admin(app):
    resultado = criar(app, "--senha", SENHA, "--crea", "RN-123")
    assert resultado.exit_code == 0, resultado.output
    usuario = db.session.scalar(select(Usuario))
    assert usuario.email == "admin@exemplo.com"
    assert usuario.perfis == ["admin"]
    assert usuario.registro_profissional == "RN-123"
    assert usuario.verificar_senha(SENHA)
    assert db.session.scalar(select(Auditoria)).acao == "criar_admin"


def test_criar_admin_por_prompt(app):
    resultado = app.test_cli_runner().invoke(
        args=["criar-admin"], input=f"Admin\nadmin@exemplo.com\n{SENHA}\n{SENHA}\n"
    )
    assert resultado.exit_code == 0, resultado.output
    assert SENHA not in resultado.output


def test_criar_admin_senha_curta(app):
    resultado = criar(app, "--senha", "curta")
    assert resultado.exit_code != 0
    assert "pelo menos 10" in resultado.output
    assert db.session.scalar(select(Usuario)) is None


def test_criar_admin_email_duplicado(app):
    assert criar(app, "--senha", SENHA).exit_code == 0
    resultado = criar(app, "--senha", SENHA)
    assert resultado.exit_code != 0
    assert "Já existe" in resultado.output
