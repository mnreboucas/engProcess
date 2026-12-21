"""Plataforma de ferramentas de cálculo de engenharia — application factory."""

import os
import time
import uuid

from flask import Flask, g, request
from werkzeug.middleware.proxy_fix import ProxyFix

from app.config import obter_config
from app.extensions import csrf, db, limiter, login_manager, migrate
from app.logging_config import configurar_logging, obter_logger

VERSAO = "1.0.0"  # versão da plataforma (exibida em /saude); o pyproject lê daqui


def create_app(config: str | type | None = None) -> Flask:
    # INSTANCE_PATH: pasta de dados (banco SQLite e PDFs). Em produção, /var/lib/plataforma.
    app = Flask(
        __name__,
        instance_relative_config=True,
        instance_path=os.environ.get("INSTANCE_PATH") or None,
    )

    config_cls = config if isinstance(config, type) else obter_config(config)
    app.config.from_object(config_cls)
    _validar_config(app)

    os.makedirs(app.instance_path, exist_ok=True)
    configurar_logging(app)

    if app.config["PROXIES_REVERSOS"]:
        n = app.config["PROXIES_REVERSOS"]
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=n, x_proto=n, x_host=n)

    db.init_app(app)
    migrate.init_app(app, db, render_as_batch=True)  # ALTER TABLE seguro no SQLite
    csrf.init_app(app)
    limiter.init_app(app)
    login_manager.init_app(app)
    login_manager.login_view = "core.login"
    login_manager.session_protection = "strong"

    from app.core import bp as core_bp
    from app.core import models  # noqa: F401  (registra modelos para as migrações)
    from app.core.cli import registrar_comandos
    from app.core.errors import registrar_handlers
    from app.core.models import ROTULOS_AUDITORIA
    from app.core.registry import descobrir_ferramentas, ferramentas_por_categoria
    from app.core.units import (
        formatar_auto,
        formatar_data,
        formatar_data_hora,
        formatar_entrada,
        formatar_numero,
    )

    app.register_blueprint(core_bp)
    descobrir_ferramentas(app)
    registrar_handlers(app)
    registrar_comandos(app)

    fuso = app.config["FUSO_HORARIO"]
    app.jinja_env.filters["data"] = lambda d: formatar_data(d, fuso)
    app.jinja_env.filters["data_hora"] = lambda d: formatar_data_hora(d, fuso)
    app.jinja_env.filters["numero"] = formatar_numero
    app.jinja_env.filters["entrada"] = formatar_entrada
    app.jinja_env.filters["auto"] = formatar_auto

    @app.context_processor
    def contexto_global():
        return {
            "categorias_ferramentas": ferramentas_por_categoria(app),
            "rotulos_auditoria": ROTULOS_AUDITORIA,
        }

    _registrar_log_de_requisicoes(app)
    _exigir_login_por_padrao(app)
    return app


def _validar_config(app: Flask) -> None:
    if app.config.get("SESSION_COOKIE_SECURE") and app.config["SECRET_KEY"].startswith("dev-"):
        raise RuntimeError("Defina SECRET_KEY no ambiente antes de rodar em produção.")


def _registrar_log_de_requisicoes(app: Flask) -> None:
    log = obter_logger("http")

    @app.before_request
    def iniciar_requisicao():
        # Reaproveita o X-Request-ID do nginx, se houver; senão gera um novo.
        recebido = request.headers.get("X-Request-ID", "")
        g.request_id = recebido[:64] if recebido.isascii() and recebido else uuid.uuid4().hex[:16]
        g.inicio = time.perf_counter()

    @app.after_request
    def finalizar_requisicao(resposta):
        resposta.headers["X-Request-ID"] = g.get("request_id", "-")
        if request.endpoint != "static":
            duracao_ms = round((time.perf_counter() - g.get("inicio", time.perf_counter())) * 1000)
            log.info(
                "requisição",
                extra={
                    "metodo": request.method,
                    "caminho": request.path,
                    "status": resposta.status_code,
                    "duracao_ms": duracao_ms,
                },
            )
        return resposta


# Endpoints acessíveis sem login (Seção 10: tudo exige login, exceto /login).
# `/saude` é público para o monitoramento do deploy (Seção 18) e não expõe dados.
ENDPOINTS_PUBLICOS = {"core.login", "core.saude", "static"}


def _exigir_login_por_padrao(app: Flask) -> None:
    """Toda rota — inclusive de ferramentas futuras — exige login, salvo as públicas."""
    from flask_login import current_user

    @app.before_request
    def checar_login():
        # Rotas inexistentes também exigem login (não revela o que existe a anônimos).
        if request.endpoint in ENDPOINTS_PUBLICOS:
            return None
        if not current_user.is_authenticated:
            return login_manager.unauthorized()
        return None
