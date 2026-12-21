"""Ferramenta mínima de exemplo: conversor de unidades.

Demonstra o contrato de ferramenta plugável (Seção 5): basta esta pasta para a ferramenta
aparecer no menu, ter cálculo ao vivo e ser usada em estudos com todo o fluxo de revisão.
"""

from flask import Blueprint

from app.core.registry import Ferramenta
from app.ferramentas.exemplo import views
from app.ferramentas.exemplo.calc import VERSAO_CALCULO, calcular
from app.ferramentas.exemplo.schema import Entradas

bp = Blueprint("exemplo", __name__, template_folder="templates", static_folder="static")
bp.add_url_rule("/", "index", views.index)
bp.add_url_rule("/revisao/<int:revisao_id>", "revisao", views.revisao)

FERRAMENTA = Ferramenta(
    slug="exemplo",
    nome="Conversor de unidades",
    categoria="Utilitários",
    icone="arrow-left-right",
    descricao="Pressão, temperatura e vazão volumétrica.",
    norma="NIST SP 811 (2008)",
    versao_calculo=VERSAO_CALCULO,
    blueprint=bp,
    schema_entradas=Entradas,
    calcular=calcular,
    template_pdf="exemplo/pdf.html",
)
