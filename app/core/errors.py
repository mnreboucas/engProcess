"""Handlers de erro e envelopes de resposta (Seção 11.1).

Rotas de API (JSON) recebem `{"erro": ...}`; páginas recebem um template amigável.
"""

from flask import Flask, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_wtf.csrf import CSRFError
from werkzeug.exceptions import HTTPException

from app.extensions import login_manager
from app.logging_config import obter_logger

log = obter_logger("erros")

_CODIGOS_JSON = {
    401: "nao_autenticado",
    403: "sem_permissao",
    404: "nao_encontrado",
    405: "metodo_nao_permitido",
    413: "arquivo_grande_demais",
    429: "muitas_tentativas",
}

_TITULOS = {
    400: "Requisição inválida",
    401: "Acesso não autenticado",
    403: "Sem permissão",
    404: "Página não encontrada",
    405: "Método não permitido",
    413: "Arquivo grande demais",
    429: "Muitas tentativas",
    500: "Erro interno",
}


def quer_json() -> bool:
    """A requisição espera JSON (chamada `fetch` ou endpoint de API)?"""
    if request.is_json or request.path.endswith("/calcular"):
        return True
    melhor = request.accept_mimetypes.best_match(["application/json", "text/html"])
    return (
        melhor == "application/json"
        and request.accept_mimetypes[melhor] > (request.accept_mimetypes["text/html"])
    )


def _pagina_erro(status: int, mensagem: str | None = None):
    return (
        render_template(
            "core/erro.html",
            status=status,
            titulo=_TITULOS.get(status, "Erro"),
            mensagem=mensagem,
        ),
        status,
    )


def registrar_handlers(app: Flask) -> None:
    @app.errorhandler(CSRFError)
    def erro_csrf(erro: CSRFError):
        log.warning("CSRF inválido", extra={"caminho": request.path})
        if quer_json():
            return jsonify(erro="csrf"), 400
        return _pagina_erro(400, "O formulário expirou. Recarregue a página e tente novamente.")

    @app.errorhandler(HTTPException)
    def erro_http(erro: HTTPException):
        status = erro.code or 500
        if quer_json():
            return jsonify(erro=_CODIGOS_JSON.get(status, "requisicao_invalida")), status
        if status == 429:
            return _pagina_erro(
                429, "Muitas tentativas de login. Aguarde alguns minutos e tente novamente."
            )
        if status == 413:
            limite = (current_app.config.get("MAX_CONTENT_LENGTH") or 0) // (1024 * 1024)
            return _pagina_erro(413, f"O envio passa do limite de {limite} MB.")
        return _pagina_erro(status)

    @app.errorhandler(Exception)
    def erro_interno(erro: Exception):
        # Detalhes só no log; o usuário recebe mensagem genérica.
        log.exception("exceção não tratada", extra={"caminho": request.path})
        if quer_json():
            return jsonify(erro="interno"), 500
        return _pagina_erro(500)

    @login_manager.unauthorized_handler
    def nao_autenticado():
        if quer_json():
            return jsonify(erro="nao_autenticado"), 401
        flash("Faça login para continuar.", "warning")
        return redirect(url_for("core.login", next=request.full_path.rstrip("?")))
