"""Páginas do núcleo. Fase 1: painel (ainda sem estudos) e verificação de saúde."""

from flask import current_app, jsonify, render_template
from flask_login import login_required
from sqlalchemy import text

from app.core import bp
from app.core.registry import ferramentas_por_categoria
from app.extensions import db


@bp.route("/")
@login_required
def painel():
    return render_template("core/painel.html", categorias=ferramentas_por_categoria(current_app))


@bp.route("/saude")
def saude():
    """Verificação de saúde para monitoramento (público; não expõe dados)."""
    try:
        db.session.execute(text("SELECT 1"))
        banco = "ok"
    except Exception:  # noqa: BLE001 — qualquer falha do banco vira "erro"
        current_app.logger.exception("falha na verificação de saúde do banco")
        banco = "erro"
    status = 200 if banco == "ok" else 503
    return jsonify(status="ok" if status == 200 else "erro", banco=banco), status
