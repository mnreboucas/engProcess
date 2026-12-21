"""Rotas de exportação (JSON e Excel) e importação de estudos (Seção 16)."""

import io
import json

from flask import abort, current_app, flash, redirect, render_template, send_file, url_for
from flask_login import current_user
from sqlalchemy import select

from app.core import bp, fluxo, intercambio
from app.core.estudos import _revisoes_visiveis
from app.core.forms import ImportarEstudoForm
from app.core.models import Equipamento, Estacao, Estudo, Revisao, registrar_auditoria
from app.extensions import db
from app.logging_config import obter_logger

log = obter_logger("intercambio")


@bp.get("/estudos/<int:estudo_id>/exportar.json")
def exportar_json(estudo_id: int):
    estudo = db.get_or_404(Estudo, estudo_id)
    revisoes = _revisoes_visiveis(estudo)
    if not revisoes:
        abort(404)
    dados = intercambio.exportar_estudo(estudo, revisoes)
    conteudo = json.dumps(dados, ensure_ascii=False, indent=2).encode("utf-8")
    registrar_auditoria(
        "download_json",
        usuario=current_user,
        entidade="estudo",
        entidade_id=estudo.id,
        detalhes={"numero": estudo.numero, "revisoes": [r.rev for r in revisoes]},
    )
    db.session.commit()
    return send_file(
        io.BytesIO(conteudo),
        mimetype="application/json",
        as_attachment=True,
        download_name=intercambio.nome_arquivo_estudo(estudo, "json"),
    )


@bp.get("/revisoes/<int:revisao_id>/excel")
def exportar_excel(revisao_id: int):
    revisao = db.get_or_404(Revisao, revisao_id)
    if not fluxo.pode_ver_revisao(current_user, revisao):
        abort(404)
    from app.core.pdf import nome_arquivo  # noqa: PLC0415

    conteudo = intercambio.gerar_planilha(revisao)
    registrar_auditoria(
        "download_excel",
        usuario=current_user,
        entidade="revisao",
        entidade_id=revisao.id,
        detalhes={"numero": revisao.estudo.numero, "rev": revisao.rev},
    )
    db.session.commit()
    return send_file(
        io.BytesIO(conteudo),
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=nome_arquivo(revisao, "xlsx"),
    )


@bp.route("/estudos/importar", methods=["GET", "POST"])
def importar_estudo():
    if not current_user.tem_perfil("engenheiro"):
        abort(403)
    form = ImportarEstudoForm()
    equipamentos = db.session.scalars(
        select(Equipamento)
        .join(Equipamento.estacao)
        .where(Estacao.ativo.is_(True))
        .order_by(Estacao.sigla, Equipamento.tag)
    ).all()
    form.equipamento.choices = [(0, "O mesmo do arquivo (estação e tag)")] + [
        (e.id, e.rotulo) for e in equipamentos
    ]
    erros: list[str] = []
    if form.validate_on_submit():
        conteudo = form.arquivo.data.read(intercambio.TAMANHO_MAXIMO_JSON + 1)
        equipamento = db.session.get(Equipamento, form.equipamento.data or 0)
        try:
            arquivo = intercambio.ler_arquivo_estudo(conteudo)
            estudo = intercambio.importar_estudo(
                current_user, arquivo, equipamento, form.titulo.data or None
            )
        except intercambio.ErroImportacao as erro:
            db.session.rollback()
            erros = erro.mensagens
        except fluxo.ErroFluxo as erro:
            db.session.rollback()
            erros = [erro.mensagem]
        else:
            db.session.commit()
            log.info("estudo importado", extra={"numero": estudo.numero})
            revisao = estudo.revisao_atual
            if revisao.versao_desatualizada:
                flash(
                    f"Estudo {estudo.numero} importado com a versão {revisao.versao_calculo} do "
                    "cálculo. Recalcule com a versão atual antes de enviar.",
                    "warning",
                )
            else:
                flash(f"Estudo {estudo.numero} importado em rascunho.", "success")
            return redirect(url_for("core.estudo", estudo_id=estudo.id))
    return render_template(
        "core/importar_estudo.html",
        form=form,
        erros=erros,
        tem_ferramentas=bool(current_app.extensions.get("ferramentas")),
    )
