from flask import abort, render_template
from flask_login import current_user

from app.core import fluxo
from app.core.models import Revisao
from app.extensions import db
from app.ferramentas.exemplo.schema import Entradas
from app.ferramentas.exemplo.tabelas import FATORES, ROTULOS_GRANDEZA


def _contexto(entradas: dict, revisao: Revisao | None, editavel: bool) -> dict:
    from app.ferramentas.exemplo import FERRAMENTA

    return {
        "ferramenta": FERRAMENTA,
        "revisao": revisao,
        "editavel": editavel,
        "e": entradas,
        "unidades": {g: list(f) for g, f in FATORES.items()},
        "grandezas": ROTULOS_GRANDEZA,
    }


def index():
    """Calculadora avulsa (sem estudo)."""
    return render_template(
        "exemplo/form.html", **_contexto(Entradas().model_dump(), None, editavel=True)
    )


def revisao(revisao_id: int):
    """Tela da ferramenta para uma revisão de estudo (contrato: endpoint `revisao`)."""
    rev = db.get_or_404(Revisao, revisao_id)
    if rev.estudo.ferramenta_slug != "exemplo" or not fluxo.pode_ver_revisao(current_user, rev):
        abort(404)
    entradas = rev.entradas or Entradas().model_dump()
    editavel = fluxo.pode_editar_revisao(current_user, rev)
    return render_template("exemplo/form.html", **_contexto(entradas, rev, editavel))
