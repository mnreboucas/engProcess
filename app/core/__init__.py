"""Núcleo comum da plataforma (blueprint `core`)."""

from flask import Blueprint

bp = Blueprint("core", __name__, template_folder="templates")

from app.core import auth, views  # noqa: E402,F401  (registra as rotas no blueprint)
