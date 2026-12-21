from flask_login import login_user

from app.core.auth import perfil_requerido
from app.core.models import Usuario


def test_tem_perfil_multiplos():
    usuario = Usuario(nome="A", email="a@a", perfis=["engenheiro", "verificador"])
    assert usuario.tem_perfil("verificador")
    assert usuario.tem_perfil("aprovador", "engenheiro")
    assert not usuario.tem_perfil("aprovador")


def test_admin_tem_todos_os_perfis():
    assert Usuario(nome="A", email="a@a", perfis=["admin"]).tem_perfil("aprovador")


def test_sem_perfis():
    assert not Usuario(nome="A", email="a@a", perfis=[]).tem_perfil("leitor")


def test_perfil_requerido(app, client, criar_usuario, logar):
    @app.get("/so-aprovador")
    @perfil_requerido("aprovador")
    def so_aprovador():
        return "ok"

    criar_usuario(email="eng@exemplo.com", perfis=["engenheiro"])
    criar_usuario(email="apr@exemplo.com", perfis=["engenheiro", "aprovador"])

    logar(email="eng@exemplo.com")
    assert client.get("/so-aprovador").status_code == 403
    client.post("/logout")
    logar(email="apr@exemplo.com")
    assert client.get("/so-aprovador").status_code == 200


def test_perfil_requerido_json_403(app, client, criar_usuario, logar):
    @app.post("/api-restrita")
    @perfil_requerido("admin")
    def api_restrita():
        return {"ok": True}

    criar_usuario()
    logar()
    resposta = client.post("/api-restrita", json={})
    assert resposta.status_code == 403
    assert resposta.get_json() == {"erro": "sem_permissao"}


def test_user_loader(app, criar_usuario):
    usuario = criar_usuario()
    with app.test_request_context():
        login_user(usuario)
        from app.core.models import carregar_usuario

        assert carregar_usuario(str(usuario.id)).email == "eng@exemplo.com"


def test_hash_de_senha_padrao_e_scrypt(app):
    app.config.pop("METODO_HASH_SENHA")
    usuario = Usuario(nome="A", email="a@a")
    usuario.definir_senha("senha-forte-123")
    assert usuario.senha_hash.startswith("scrypt:")
    assert usuario.verificar_senha("senha-forte-123")
