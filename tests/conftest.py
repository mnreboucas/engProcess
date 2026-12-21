import pytest

from app import create_app
from app.core.models import Usuario
from app.extensions import db, limiter

SENHA = "senha-forte-123"


@pytest.fixture
def app(tmp_path):
    app = create_app("teste")
    app.config["PDF_DIR"] = str(tmp_path / "pdfs")
    with app.app_context():
        db.create_all()
        limiter.reset()
        yield app
        db.session.remove()
        db.drop_all()


@pytest.fixture
def client(app):
    return app.test_client()


@pytest.fixture
def criar_usuario(app):
    def _criar(email="eng@exemplo.com", perfis=("engenheiro",), ativo=True, senha=SENHA):
        usuario = Usuario(nome="Maria Engenheira", email=email, perfis=list(perfis), ativo=ativo)
        usuario.definir_senha(senha)
        db.session.add(usuario)
        db.session.commit()
        return usuario

    return _criar


@pytest.fixture
def logar(client):
    def _logar(email="eng@exemplo.com", senha=SENHA):
        return client.post("/login", data={"email": email, "senha": senha})

    return _logar


@pytest.fixture
def equipe(criar_usuario):
    """Um usuário por perfil."""
    return {
        "eng": criar_usuario(email="eng@exemplo.com", perfis=["engenheiro"]),
        "eng2": criar_usuario(email="eng2@exemplo.com", perfis=["engenheiro"]),
        "ver": criar_usuario(email="ver@exemplo.com", perfis=["verificador"]),
        "apr": criar_usuario(email="apr@exemplo.com", perfis=["aprovador"]),
        "leitor": criar_usuario(email="leitor@exemplo.com", perfis=["leitor"]),
        "admin": criar_usuario(email="admin@exemplo.com", perfis=["admin"]),
    }


@pytest.fixture
def equipamento(app):
    from app.core.models import Equipamento, Estacao

    estacao = Estacao(sigla="ECO JOR", nome="Estação Coletora Jordão", polo="Alto do Rodrigues")
    equipamento = Equipamento(estacao=estacao, tag="TQ-001", tipo="tanque", descricao="Óleo")
    db.session.add_all([estacao, equipamento])
    db.session.commit()
    return equipamento


@pytest.fixture
def como(client):
    """Troca o usuário logado: `como("ver")`."""

    def _como(chave):
        client.post("/logout")
        resposta = client.post("/login", data={"email": f"{chave}@exemplo.com", "senha": SENHA})
        assert resposta.status_code == 302, f"login de {chave} falhou"
        return client

    return _como
