"""Logging estruturado da aplicação (Seção 11.2).

Formato: ``timestamp | nível | logger | mensagem | extras``, com ``request_id`` por requisição.
Destino: stdout (capturado pelo journald via systemd) e, opcionalmente, arquivo com rotação.
Nunca registrar senhas, tokens CSRF ou conteúdo integral de PDFs.
"""

import logging
import sys
from logging.handlers import RotatingFileHandler

from flask import Flask, g, has_request_context

# Atributos padrão de LogRecord; tudo o que não estiver aqui veio de `extra=` e vira "extras".
_ATRIBUTOS_PADRAO = set(logging.LogRecord("", 0, "", 0, "", (), None).__dict__) | {
    "message",
    "asctime",
    "request_id",
    "taskName",
}

# Chaves que nunca devem aparecer no log, mesmo se passadas em `extra=`.
_CHAVES_SENSIVEIS = {"senha", "password", "csrf_token", "token", "senha_atual", "nova_senha"}


class HandlerStdout(logging.StreamHandler):
    """Escreve sempre no `sys.stdout` corrente (resolve o stream a cada registro)."""

    def __init__(self) -> None:
        super().__init__(sys.stdout)

    @property
    def stream(self):
        return sys.stdout

    @stream.setter
    def stream(self, _valor) -> None:
        pass


class FiltroRequestId(logging.Filter):
    """Anexa o `request_id` da requisição corrente (ou `-` fora de requisição)."""

    def filter(self, record: logging.LogRecord) -> bool:
        if has_request_context():
            record.request_id = getattr(g, "request_id", "-")
        else:
            record.request_id = "-"
        return True


class FormatadorEstruturado(logging.Formatter):
    def __init__(self) -> None:
        super().__init__(datefmt="%Y-%m-%dT%H:%M:%S%z")

    def format(self, record: logging.LogRecord) -> str:
        record.message = record.getMessage()
        extras = {
            chave: ("***" if chave.lower() in _CHAVES_SENSIVEIS else valor)
            for chave, valor in record.__dict__.items()
            if chave not in _ATRIBUTOS_PADRAO
        }
        partes = [
            self.formatTime(record, self.datefmt),
            record.levelname,
            record.name,
            record.message,
            f"request_id={getattr(record, 'request_id', '-')}",
        ]
        partes.extend(f"{chave}={valor}" for chave, valor in sorted(extras.items()))
        linha = " | ".join(partes)
        if record.exc_info:
            linha += "\n" + self.formatException(record.exc_info)
        return linha


def configurar_logging(app: Flask) -> None:
    nivel = logging.getLevelName(str(app.config.get("LOG_LEVEL", "INFO")).upper())
    formatador = FormatadorEstruturado()
    filtro = FiltroRequestId()

    handlers: list[logging.Handler] = []
    saida = HandlerStdout()
    handlers.append(saida)

    arquivo = app.config.get("LOG_FILE")
    if arquivo:
        handlers.append(RotatingFileHandler(arquivo, maxBytes=10 * 1024 * 1024, backupCount=5))

    for handler in handlers:
        handler.setFormatter(formatador)
        handler.addFilter(filtro)

    raiz = logging.getLogger("engprocess")
    raiz.handlers.clear()
    raiz.setLevel(nivel)
    raiz.propagate = False
    for handler in handlers:
        raiz.addHandler(handler)

    # O logger do Flask (`app.logger`) passa a usar o mesmo formato.
    app.logger.handlers.clear()
    app.logger.setLevel(nivel)
    for handler in handlers:
        app.logger.addHandler(handler)
    app.logger.propagate = False


def obter_logger(nome: str) -> logging.Logger:
    """Logger filho de `engprocess` (ex.: `obter_logger("auth")` → `engprocess.auth`)."""
    return logging.getLogger(f"engprocess.{nome}")
