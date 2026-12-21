import pytest

from app import create_app
from app.core.models import Usuario
from app.extensions import db, limiter

SENHA = "senha-forte-123"


@pytest.fixture
def app():
    app = create_app("teste")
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
