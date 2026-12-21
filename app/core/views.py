"""Painel e verificação de saúde."""

from flask import current_app, jsonify, render_template
from flask_login import current_user
from sqlalchemy import text

from app.core import bp
from app.core.estudos import consulta_estudos
from app.core.registry import ferramentas_por_categoria
from app.extensions import db

ITENS_POR_QUADRO = 8


def _listar(consulta) -> list:
    return db.session.execute(consulta.limit(ITENS_POR_QUADRO)).all()


@bp.route("/")
def painel():
    usuario = current_user
    consulta, atual = consulta_estudos(usuario)
    recentes = consulta.order_by(atual.criado_em.desc())

    meus_rascunhos = _listar(
        recentes.where(
            atual.elaborado_por == usuario.id, atual.status.in_(("rascunho", "devolvido"))
        )
    )

    aguardando = []
    if usuario.tem_perfil("verificador"):
        pendentes = recentes.where(atual.status == "em_verificacao")
        if current_app.config.get("EXIGIR_SEGREGACAO", True):
            pendentes = pendentes.where(atual.elaborado_por != usuario.id)
        aguardando += _listar(pendentes)
    if usuario.tem_perfil("aprovador"):
        aguardando += _listar(recentes.where(atual.status == "verificado"))

    emitidos = _listar(consulta.where(atual.status == "emitido").order_by(atual.emitido_em.desc()))

    return render_template(
        "core/painel.html",
        categorias=ferramentas_por_categoria(current_app),
        quadros=[
            ("Meus rascunhos", "pencil-square", meus_rascunhos),
            ("Aguardando minha verificação/aprovação", "hourglass-split", aguardando),
            ("Últimos emitidos", "patch-check", emitidos),
        ],
        pode_criar=usuario.tem_perfil("engenheiro"),
    )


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
    from app import VERSAO  # noqa: PLC0415

    return jsonify(status="ok" if status == 200 else "erro", banco=banco, versao=VERSAO), status
