from flask import abort, render_template
from flask_login import current_user
from pydantic import ValidationError

from app.core import fluxo
from app.core.models import Revisao
from app.extensions import db
from app.ferramentas.api2000 import tabelas
from app.ferramentas.api2000.schema import CAMPOS, GRUPOS, Entradas, dispositivo_padrao


def entradas_completas(dados: dict | None) -> dict:
    """Entradas gravadas completadas com os padrões (dados inválidos ficam como estão)."""
    if not dados:
        return Entradas().model_dump()
    try:
        return Entradas.model_validate(dados).model_dump()
    except ValidationError:
        return {**Entradas().model_dump(), **dados}


def _contexto(entradas: dict, revisao: Revisao | None, editavel: bool) -> dict:
    from app.ferramentas.api2000 import FERRAMENTA

    return {
        "ferramenta": FERRAMENTA,
        "revisao": revisao,
        "editavel": editavel,
        "e": entradas,
        "campos": CAMPOS,
        "grupos": GRUPOS,
        "t": tabelas,
        "checklist_textos": dict(tabelas.CHECKLIST),
        "dispositivo_padrao": dispositivo_padrao(),
    }


def index():
    """Calculadora avulsa (sem estudo)."""
    return render_template("api2000/form.html", **_contexto(entradas_completas(None), None, True))


def revisao(revisao_id: int):
    """Tela da ferramenta para uma revisão de estudo (contrato: endpoint `revisao`)."""
    rev = db.get_or_404(Revisao, revisao_id)
    if rev.estudo.ferramenta_slug != "api2000" or not fluxo.pode_ver_revisao(current_user, rev):
        abort(404)
    editavel = fluxo.pode_editar_revisao(current_user, rev)
    return render_template(
        "api2000/form.html", **_contexto(entradas_completas(rev.entradas), rev, editavel)
    )
