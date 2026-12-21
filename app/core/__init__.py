"""Núcleo comum da plataforma (blueprint `core`)."""

from flask import Blueprint

bp = Blueprint("core", __name__, template_folder="templates")

from app.core import (  # noqa: E402,F401  (registra as rotas)
    admin,
    api,
    auth,
    estudos,
    intercambio_views,
    views,
)
