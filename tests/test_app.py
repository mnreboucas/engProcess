import pytest

from app import VERSAO, create_app
from app.config import obter_config


def test_config_invalida():
    with pytest.raises(RuntimeError, match="APP_ENV inválido"):
        obter_config("inexistente")


def test_producao_exige_secret_key(monkeypatch):
    from app.config import ProdConfig

    monkeypatch.setattr(ProdConfig, "SECRET_KEY", "dev-inseguro-troque-em-producao")
    with pytest.raises(RuntimeError, match="SECRET_KEY"):
        create_app("producao")


def test_producao_cookies_seguros(monkeypatch, tmp_path):
    from app.config import ProdConfig

    monkeypatch.setattr(ProdConfig, "SECRET_KEY", "uma-chave-de-verdade")
    monkeypatch.setattr(ProdConfig, "SQLALCHEMY_DATABASE_URI", f"sqlite:///{tmp_path}/p.db")
    app = create_app("producao")
    assert app.config["SESSION_COOKIE_SECURE"] is True
    assert app.config["SESSION_COOKIE_HTTPONLY"] is True
    assert app.config["SESSION_COOKIE_SAMESITE"] == "Lax"
    assert app.config["PERMANENT_SESSION_LIFETIME"].total_seconds() == 8 * 3600


def test_saude_publica(client):
    resposta = client.get("/saude")
    assert resposta.status_code == 200
    assert resposta.get_json() == {"status": "ok", "banco": "ok", "versao": VERSAO}


def test_instance_path_por_variavel(monkeypatch, tmp_path):
    from app import create_app

    monkeypatch.setenv("INSTANCE_PATH", str(tmp_path / "dados"))
    app = create_app("teste")
    assert app.instance_path == str(tmp_path / "dados")
    assert (tmp_path / "dados").is_dir()


def test_estaticos_locais_sem_cdn(client, criar_usuario, logar):
    criar_usuario()
    logar()
    html = client.get("/").get_data(as_text=True)
    assert "cdn" not in html.lower()
    assert "/static/vendor/bootstrap/css/bootstrap.min.css" in html
    assert client.get("/static/vendor/bootstrap/js/bootstrap.bundle.min.js").status_code == 200
    assert client.get("/static/vendor/bootstrap-icons/bootstrap-icons.min.css").status_code == 200


def test_rota_inexistente_404(client, criar_usuario, logar):
    criar_usuario()
    logar()
    resposta = client.get("/nao-existe")
    assert resposta.status_code == 404
    assert "Página não encontrada" in resposta.get_data(as_text=True)


def test_rota_inexistente_404_json(client, criar_usuario, logar):
    criar_usuario()
    logar()
    resposta = client.get("/nao-existe", headers={"Accept": "application/json"})
    assert resposta.status_code == 404
    assert resposta.get_json() == {"erro": "nao_encontrado"}


def test_erro_interno_500_generico(app, client, criar_usuario, logar, caplog):
    @app.get("/explode")
    def explode():
        raise ValueError("segredo interno")

    criar_usuario()
    logar()
    resposta = client.get("/explode")
    assert resposta.status_code == 500
    assert "segredo interno" not in resposta.get_data(as_text=True)

    resposta = client.get("/explode", headers={"Accept": "application/json"})
    assert resposta.status_code == 500
    assert resposta.get_json() == {"erro": "interno"}


def test_envio_acima_do_limite_recebe_413(app, client):
    app.config["MAX_CONTENT_LENGTH"] = 1024
    resposta = client.post("/login", data={"email": "x" * 2048})
    assert resposta.status_code == 413
    assert "Arquivo grande demais" in resposta.get_data(as_text=True)
