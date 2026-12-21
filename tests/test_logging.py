import logging

from app.logging_config import FormatadorEstruturado, obter_logger


def test_requisicao_logada_com_request_id(capsys, client):
    resposta = client.get("/saude")
    request_id = resposta.headers["X-Request-ID"]
    saida = capsys.readouterr().out
    linha = next(linha for linha in saida.splitlines() if "requisição" in linha)
    partes = linha.split(" | ")
    assert partes[1] == "INFO"
    assert partes[2] == "engprocess.http"
    assert f"request_id={request_id}" in linha
    assert "caminho=/saude" in linha
    assert "status=200" in linha
    assert "metodo=GET" in linha


def test_request_id_do_proxy_e_reaproveitado(client):
    resposta = client.get("/saude", headers={"X-Request-ID": "abc123"})
    assert resposta.headers["X-Request-ID"] == "abc123"


def test_dados_sensiveis_mascarados():
    registro = logging.LogRecord("engprocess.t", logging.INFO, "", 0, "teste", (), None)
    registro.senha = "minha-senha"
    registro.csrf_token = "valor-do-token"
    registro.usuario_id = 7
    linha = FormatadorEstruturado().format(registro)
    assert "minha-senha" not in linha
    assert "valor-do-token" not in linha
    assert "senha=***" in linha
    assert "usuario_id=7" in linha


def test_senha_nao_vai_para_o_log(capsys, client, criar_usuario):
    criar_usuario()
    client.post("/login", data={"email": "eng@exemplo.com", "senha": "senha-secreta-x"})
    saida = capsys.readouterr().out
    assert "tentativa de login falhou" in saida
    assert "senha-secreta-x" not in saida


def test_obter_logger_hierarquia():
    assert obter_logger("x").name == "engprocess.x"


def test_log_em_arquivo(tmp_path):
    from app import create_app
    from app.config import TestConfig

    class ComArquivo(TestConfig):
        LOG_FILE = str(tmp_path / "app.log")

    app = create_app(ComArquivo)
    app.test_client().get("/saude")
    assert "requisição" in (tmp_path / "app.log").read_text()
