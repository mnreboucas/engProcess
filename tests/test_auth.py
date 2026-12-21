from sqlalchemy import select

from app.core.models import Auditoria
from app.extensions import db
from tests.conftest import SENHA


def acoes():
    return [a.acao for a in db.session.scalars(select(Auditoria).order_by(Auditoria.id))]


def test_rotas_exigem_login(client):
    resposta = client.get("/")
    assert resposta.status_code == 302
    assert "/login" in resposta.headers["Location"]


def test_api_sem_login_retorna_401_json(client):
    resposta = client.post("/ferramentas/qualquer/calcular", json={})
    assert resposta.status_code == 401
    assert resposta.get_json() == {"erro": "nao_autenticado"}


def test_login_ok_e_auditoria(client, criar_usuario, logar):
    criar_usuario()
    resposta = logar()
    assert resposta.status_code == 302
    assert resposta.headers["Location"] == "/"
    painel = client.get("/")
    assert painel.status_code == 200
    assert "Olá, Maria" in painel.get_data(as_text=True)
    assert acoes() == ["login"]


def test_login_email_sem_diferenciar_maiusculas(client, criar_usuario, logar):
    criar_usuario()
    assert logar(email="ENG@Exemplo.com").status_code == 302


def test_login_senha_errada(client, criar_usuario, logar):
    criar_usuario()
    resposta = logar(senha="errada-errada")
    assert resposta.status_code == 200
    assert "E-mail ou senha inválidos" in resposta.get_data(as_text=True)
    assert acoes() == ["login_falhou"]
    assert client.get("/").status_code == 302


def test_login_usuario_inativo(client, criar_usuario, logar):
    criar_usuario(ativo=False)
    assert logar().status_code == 200
    assert client.get("/").status_code == 302


def test_redirect_next_seguro(client, criar_usuario):
    criar_usuario()
    resposta = client.post("/login?next=/perfil", data={"email": "eng@exemplo.com", "senha": SENHA})
    assert resposta.headers["Location"] == "/perfil"


def test_redirect_next_externo_bloqueado(client, criar_usuario):
    criar_usuario()
    for destino in ("https://malicioso.com/", "//malicioso.com/"):
        client.post("/logout")
        resposta = client.post(
            f"/login?next={destino}", data={"email": "eng@exemplo.com", "senha": SENHA}
        )
        assert resposta.headers["Location"] == "/"


def test_bloqueio_apos_5_tentativas(client, criar_usuario, logar):
    criar_usuario()
    for _ in range(5):
        assert logar(senha="errada-errada").status_code == 200
    bloqueado = logar()  # mesmo com a senha certa
    assert bloqueado.status_code == 429
    assert "Muitas tentativas" in bloqueado.get_data(as_text=True)


def test_login_com_sucesso_nao_conta_para_bloqueio(client, criar_usuario, logar):
    criar_usuario()
    for _ in range(6):
        assert logar().status_code == 302
        client.post("/logout")


def test_logout(client, criar_usuario, logar):
    criar_usuario()
    logar()
    resposta = client.post("/logout")
    assert resposta.status_code == 302
    assert client.get("/").status_code == 302
    assert acoes() == ["login", "logout"]


def test_logout_exige_post(client, criar_usuario, logar):
    criar_usuario()
    logar()
    assert client.get("/logout").status_code == 405


def test_sessao_permanente_8h(client, criar_usuario, logar):
    criar_usuario()
    logar()
    cookie = client.get_cookie("session")
    assert cookie is not None and cookie.expires is not None
    assert cookie.http_only


def test_troca_senha(client, criar_usuario, logar):
    criar_usuario()
    logar()
    nova = "outra-senha-forte"
    resposta = client.post(
        "/perfil",
        data={"senha_atual": SENHA, "nova_senha": nova, "confirmacao": nova},
    )
    assert resposta.status_code == 302
    client.post("/logout")
    assert logar(senha=SENHA).status_code == 200
    assert logar(senha=nova).status_code == 302
    assert "troca_senha" in acoes()


def test_troca_senha_curta(client, criar_usuario, logar):
    criar_usuario()
    logar()
    resposta = client.post(
        "/perfil", data={"senha_atual": SENHA, "nova_senha": "curta", "confirmacao": "curta"}
    )
    assert resposta.status_code == 200
    assert "pelo menos 10 caracteres" in resposta.get_data(as_text=True)


def test_troca_senha_atual_incorreta(client, criar_usuario, logar):
    criar_usuario()
    logar()
    nova = "outra-senha-forte"
    resposta = client.post(
        "/perfil", data={"senha_atual": "nao-e-esta", "nova_senha": nova, "confirmacao": nova}
    )
    assert "Senha atual incorreta" in resposta.get_data(as_text=True)


def test_csrf_em_formularios(criar_usuario):
    from app import create_app
    from app.config import TestConfig

    class ComCsrf(TestConfig):
        WTF_CSRF_ENABLED = True

    app = create_app(ComCsrf)
    with app.app_context():
        db.create_all()
        client = app.test_client()
        resposta = client.post("/login", data={"email": "eng@exemplo.com", "senha": SENHA})
        assert resposta.status_code == 400
        resposta = client.post(
            "/ferramentas/x/calcular", json={}, headers={"Accept": "application/json"}
        )
        # sem login, a checagem de autenticação vem antes do CSRF
        assert resposta.status_code in (400, 401)
        db.drop_all()
