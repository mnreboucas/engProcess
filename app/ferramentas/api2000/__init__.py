"""Ferramenta API Std 2000: respiro de tanques atmosféricos e avaliação de dispositivos.

Calcula as vazões requeridas de inspiração, expiração e emergência por fogo (Seção 14.5),
avalia as válvulas PV, escotilhas e respiros instalados (Seção 14.7) e emite a memória de
cálculo em PDF (Seção 14.10).
"""

from flask import Blueprint

from app.core.registry import Ferramenta
from app.ferramentas.api2000 import views
from app.ferramentas.api2000.calc import VERSAO_CALCULO, calcular
from app.ferramentas.api2000.relatorio import TITULO_PDF, contexto_pdf, planilha
from app.ferramentas.api2000.schema import Entradas

bp = Blueprint("api2000", __name__, template_folder="templates", static_folder="static")
bp.add_url_rule("/", "index", views.index)
bp.add_url_rule("/revisao/<int:revisao_id>", "revisao", views.revisao)

FERRAMENTA = Ferramenta(
    slug="api2000",
    nome="Respiro de tanques (API 2000)",
    categoria="Alívio e segurança",
    icone="speedometer2",
    descricao="Vazões de inspiração, expiração e fogo; avaliação de válvulas PV e escotilhas.",
    norma="API Std 2000, 7ª ed. (2014/2020)",
    versao_calculo=VERSAO_CALCULO,
    blueprint=bp,
    schema_entradas=Entradas,
    calcular=calcular,
    template_pdf="api2000/pdf.html",
    contexto_pdf=contexto_pdf,
    titulo_pdf=TITULO_PDF,
    planilha=planilha,
)
