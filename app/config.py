"""Configurações da aplicação.

Segredos vêm sempre de variáveis de ambiente (arquivo `.env` fora do git; ver `.env.example`).
A configuração ativa é escolhida por `APP_ENV`: `desenvolvimento` (padrão), `producao` ou `teste`.
"""

import os
from datetime import timedelta


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-inseguro-troque-em-producao")
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "sqlite:///engprocess.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Sessão: expira após 8 h de inatividade (Seção 10). A sessão é renovada a cada requisição.
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    SESSION_REFRESH_EACH_REQUEST = True
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = False
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"

    WTF_CSRF_TIME_LIMIT = None  # o token vale enquanto a sessão for válida

    # Flask-Limiter: 5 tentativas de login com falha bloqueiam o IP por 15 min (Seção 10).
    RATELIMIT_STORAGE_URI = os.environ.get("RATELIMIT_STORAGE_URI", "memory://")
    RATELIMIT_ENABLED = True
    LIMITE_LOGIN = os.environ.get("LIMITE_LOGIN", "5 per 15 minutes")

    SENHA_TAMANHO_MINIMO = 10

    # O autor de uma revisão não pode verificá-la nem devolvê-la (segregação de funções).
    EXIGIR_SEGREGACAO = os.environ.get("EXIGIR_SEGREGACAO", "1") != "0"

    ESTUDOS_POR_PAGINA = 20

    # Teto de qualquer requisição (uploads de JSON e CSV); o nginx usa o mesmo valor.
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024

    # PDFs oficiais arquivados na emissão (padrão: instance/pdfs). Logotipo opcional do cabeçalho.
    PDF_DIR = os.environ.get("PDF_DIR")
    LOGO_PDF = os.environ.get("LOGO_PDF")

    FUSO_HORARIO = os.environ.get("FUSO_HORARIO", "America/Sao_Paulo")

    LOG_LEVEL = os.environ.get("LOG_LEVEL", "INFO")
    LOG_FILE = os.environ.get("LOG_FILE")  # ex.: /var/log/plataforma/app.log (opcional)

    # Número de proxies reversos à frente da aplicação (nginx = 1). Usado pelo ProxyFix.
    PROXIES_REVERSOS = int(os.environ.get("PROXIES_REVERSOS", "0"))


class DevConfig(Config):
    DEBUG = True
    LOG_LEVEL = os.environ.get("LOG_LEVEL", "DEBUG")


class ProdConfig(Config):
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True
    PROXIES_REVERSOS = int(os.environ.get("PROXIES_REVERSOS", "1"))


class TestConfig(Config):
    TESTING = True
    SECRET_KEY = "chave-de-teste"
    SQLALCHEMY_DATABASE_URI = "sqlite://"
    WTF_CSRF_ENABLED = False
    LOG_LEVEL = "DEBUG"
    METODO_HASH_SENHA = "pbkdf2:sha256:1000"  # só para acelerar os testes


CONFIGS = {
    "desenvolvimento": DevConfig,
    "producao": ProdConfig,
    "teste": TestConfig,
}


def obter_config(nome: str | None = None) -> type[Config]:
    nome = nome or os.environ.get("APP_ENV", "desenvolvimento")
    try:
        return CONFIGS[nome]
    except KeyError as exc:
        raise RuntimeError(f"APP_ENV inválido: {nome!r}. Use um de: {', '.join(CONFIGS)}.") from exc
