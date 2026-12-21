"""Endpoints JSON do núcleo: cálculo ao vivo (Seção 5.3) e gravação de entradas.

Envelopes conforme a Seção 11.1: 200 sucesso (erros de domínio vêm em `alertas`), 400 validação,
401/403 acesso, 500 só para falha real (logada).
"""

from flask import abort, jsonify, request
from flask_login import current_user
from pydantic import ValidationError

from app.core import bp
from app.core.fluxo import ErroFluxo, obter_ferramenta, salvar_entradas
from app.core.models import Revisao
from app.core.validacao import resposta_validacao
from app.extensions import db
from app.logging_config import obter_logger

log = obter_logger("api")


def _corpo_json() -> dict:
    dados = request.get_json(silent=True)
    if not isinstance(dados, dict):
        abort(400)
    return dados


def envelope(resultado: dict | None) -> dict:
    resultado = resultado or {}
    return {
        "resultados": resultado.get("resultados", {}),
        "passos": resultado.get("passos", []),
        "alertas": resultado.get("alertas", []),
        "verificacoes": resultado.get("verificacoes", []),
    }


@bp.post("/ferramentas/<slug>/calcular")
def calcular(slug: str):
    try:
        ferramenta = obter_ferramenta(slug)
    except ErroFluxo:
        abort(404)
    dados = _corpo_json()
    try:
        entradas = ferramenta.schema_entradas.model_validate(dados)
    except ValidationError as erro:
        log.warning("entradas inválidas", extra={"ferramenta": slug})
        corpo, status = resposta_validacao(erro)
        return jsonify(corpo), status
    # `calcular()` nunca deve lançar (D9); se lançar, o handler global loga e responde 500.
    return jsonify(envelope(ferramenta.calcular(entradas)))


@bp.post("/revisoes/<int:revisao_id>/entradas")
def gravar_entradas(revisao_id: int):
    revisao = db.get_or_404(Revisao, revisao_id)
    dados = _corpo_json()
    try:
        salvar_entradas(current_user, revisao, dados)
    except ValidationError as erro:
        db.session.rollback()
        corpo, status = resposta_validacao(erro)
        return jsonify(corpo), status
    except ErroFluxo as erro:
        db.session.rollback()
        codigo = "sem_permissao" if erro.status_http == 403 else "conflito"
        return jsonify(erro=codigo, mensagem=erro.mensagem), erro.status_http
    db.session.commit()
    return jsonify(
        {**envelope(revisao.resultados), "versao_calculo": revisao.versao_calculo, "salvo": True}
    )
