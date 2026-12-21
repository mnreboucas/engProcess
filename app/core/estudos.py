"""Telas de estudos: lista com filtros, criação, detalhe e ações do fluxo (Seções 7 e 9)."""

import io
from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from flask import (
    abort,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from flask_login import current_user
from flask_sqlalchemy.pagination import SelectPagination
from sqlalchemy import func, or_, select
from sqlalchemy.orm import aliased

from app.core import bp, fluxo, pdf
from app.core.forms import DevolverForm, EnviarForm, FiltroEstudosForm, NovoEstudoForm
from app.core.models import (
    STATUS_REVISAO,
    Auditoria,
    Equipamento,
    Estacao,
    Estudo,
    Revisao,
    Usuario,
    registrar_auditoria,
)
from app.extensions import db
from app.logging_config import obter_logger

log = obter_logger("estudos")

# Downloads ficam na auditoria, mas não poluem o histórico do estudo.
ACOES_FORA_DO_HISTORICO = ("download_pdf", "download_json", "download_excel")


class PaginacaoLinhas(SelectPagination):
    """Como `db.paginate`, mas devolve linhas inteiras (estudo, revisão atual)."""

    def _query_items(self) -> list:
        consulta = self._query_args["select"].limit(self.per_page).offset(self._query_offset)
        return list(self._query_args["session"].execute(consulta).all())


def consulta_revisao_atual():
    """Subconsulta: id da revisão mais recente de cada estudo."""
    ultima = (
        select(Revisao.estudo_id, func.max(Revisao.rev).label("rev"))
        .group_by(Revisao.estudo_id)
        .subquery()
    )
    atual = aliased(Revisao)
    return atual, ultima


def consulta_estudos(usuario: Usuario):
    """Estudos visíveis ao usuário, junto com a revisão atual (leitor: só com emissão)."""
    atual, ultima = consulta_revisao_atual()
    consulta = (
        select(Estudo, atual)
        .join(ultima, ultima.c.estudo_id == Estudo.id)
        .join(atual, (atual.estudo_id == Estudo.id) & (atual.rev == ultima.c.rev))
        .join(Estudo.equipamento)
        .join(Equipamento.estacao)
    )
    if not fluxo.pode_ver_rascunhos(usuario):
        emitidos = select(Revisao.estudo_id).where(Revisao.status == "emitido")
        consulta = consulta.where(Estudo.id.in_(emitidos))
    return consulta, atual


def _inicio_dia_utc(dia, fuso: str) -> datetime:
    return datetime.combine(dia, time.min, ZoneInfo(fuso)).astimezone(UTC)


def _opcoes_filtro(form: FiltroEstudosForm) -> None:
    ferramentas = current_app.extensions.get("ferramentas", {})
    form.ferramenta.choices = [("", "Todas")] + [(s, f.nome) for s, f in ferramentas.items()]
    estacoes = db.session.scalars(select(Estacao).order_by(Estacao.sigla))
    form.estacao.choices = [("", "Todas")] + [(str(e.id), e.sigla) for e in estacoes]
    form.status.choices = [("", "Todos")] + [(k, v[0]) for k, v in STATUS_REVISAO.items()]
    autores = db.session.scalars(select(Usuario).order_by(Usuario.nome))
    form.autor.choices = [("", "Todos")] + [(str(u.id), u.nome) for u in autores]


@bp.get("/estudos")
def estudos():
    form = FiltroEstudosForm(request.args)
    _opcoes_filtro(form)
    form.validate()
    consulta, atual = consulta_estudos(current_user)

    busca = (form.q.data or "").strip()
    if busca:
        # Número exato (busca rápida da navbar): vai direto ao estudo.
        exato = db.session.scalar(
            consulta.where(func.upper(Estudo.numero) == busca.upper()).limit(1)
        )
        if exato is not None and len(request.args) == 1:
            return redirect(url_for("core.estudo", estudo_id=exato.id))
        termo = f"%{busca}%"
        consulta = consulta.where(
            or_(
                Estudo.numero.ilike(termo),
                Estudo.titulo.ilike(termo),
                Equipamento.tag.ilike(termo),
                Equipamento.descricao.ilike(termo),
                Estacao.sigla.ilike(termo),
                Estacao.nome.ilike(termo),
            )
        )
    if form.ferramenta.data:
        consulta = consulta.where(Estudo.ferramenta_slug == form.ferramenta.data)
    if form.estacao.data:
        consulta = consulta.where(Estacao.id == int(form.estacao.data))
    if form.status.data:
        consulta = consulta.where(atual.status == form.status.data)
    if form.autor.data:
        consulta = consulta.where(Estudo.criado_por == int(form.autor.data))
    fuso = current_app.config["FUSO_HORARIO"]
    if form.de.data and not form.de.errors:
        consulta = consulta.where(Estudo.criado_em >= _inicio_dia_utc(form.de.data, fuso))
    if form.ate.data and not form.ate.errors:
        limite = _inicio_dia_utc(form.ate.data + timedelta(days=1), fuso)
        consulta = consulta.where(Estudo.criado_em < limite)

    consulta = consulta.order_by(Estudo.criado_em.desc(), Estudo.id.desc())
    pagina = PaginacaoLinhas(
        select=consulta,
        session=db.session(),
        page=request.args.get("page", 1, type=int),
        per_page=current_app.config["ESTUDOS_POR_PAGINA"],
        error_out=False,
    )
    args = {k: v for k, v in request.args.items() if k != "page" and v}
    return render_template("core/estudos.html", form=form, pagina=pagina, args=args)


@bp.route("/estudos/novo", methods=["GET", "POST"])
def novo_estudo():
    if not current_user.tem_perfil("engenheiro"):
        abort(403)
    ferramentas = current_app.extensions.get("ferramentas", {})
    form = NovoEstudoForm(ferramenta=request.args.get("ferramenta"))
    form.ferramenta.choices = [(s, f.nome) for s, f in ferramentas.items()]
    equipamentos = db.session.scalars(
        select(Equipamento)
        .join(Equipamento.estacao)
        .where(Estacao.ativo.is_(True))
        .order_by(Estacao.sigla, Equipamento.tag)
    ).all()
    form.equipamento.choices = [(e.id, f"{e.tag} – {e.estacao.sigla}") for e in equipamentos]

    if form.validate_on_submit():
        equipamento = db.get_or_404(Equipamento, form.equipamento.data)
        try:
            estudo = fluxo.criar_estudo(
                current_user, form.ferramenta.data, equipamento, form.titulo.data
            )
        except fluxo.ErroFluxo as erro:
            db.session.rollback()
            flash(erro.mensagem, "danger")
        else:
            db.session.commit()
            flash(f"Estudo {estudo.numero} criado.", "success")
            return redirect(url_ferramenta(estudo.revisao_atual))
    return render_template(
        "core/novo_estudo.html",
        form=form,
        sem_ferramentas=not ferramentas,
        sem_equipamentos=not equipamentos,
    )


def url_ferramenta(revisao: Revisao) -> str:
    """Tela da ferramenta para a revisão (contrato: endpoint `<blueprint>.revisao`)."""
    ferramenta = revisao.estudo.ferramenta
    if ferramenta is None:
        return url_for("core.estudo", estudo_id=revisao.estudo_id)
    return url_for(f"{ferramenta.blueprint.name}.revisao", revisao_id=revisao.id)


def _revisoes_visiveis(estudo: Estudo) -> list[Revisao]:
    if fluxo.pode_ver_rascunhos(current_user):
        return list(estudo.revisoes)
    return estudo.revisoes_emitidas


def _historico(estudo: Estudo) -> list[Auditoria]:
    ids_revisoes = [r.id for r in estudo.revisoes]
    return db.session.scalars(
        select(Auditoria)
        .where(Auditoria.acao.not_in(ACOES_FORA_DO_HISTORICO))
        .where(
            or_(
                (Auditoria.entidade == "estudo") & (Auditoria.entidade_id == estudo.id),
                (Auditoria.entidade == "revisao") & (Auditoria.entidade_id.in_(ids_revisoes)),
            )
        )
        .order_by(Auditoria.data_hora.desc(), Auditoria.id.desc())
    ).all()


@bp.get("/estudos/<int:estudo_id>")
def estudo(estudo_id: int):
    estudo = db.get_or_404(Estudo, estudo_id)
    revisoes = _revisoes_visiveis(estudo)
    if not revisoes:
        abort(404)
    rev_pedida = request.args.get("rev", type=int)
    revisao = next((r for r in revisoes if r.rev == rev_pedida), revisoes[-1])
    acoes = acoes_disponiveis(current_user, revisao)
    return render_template(
        "core/estudo.html",
        estudo=estudo,
        revisao=revisao,
        revisoes=revisoes,
        historico=_historico(estudo) if fluxo.pode_ver_rascunhos(current_user) else [],
        acoes=acoes,
        mostrar_fluxo=bool(acoes & {"enviar", "verificar", "devolver", "emitir", "excluir"}),
        form_enviar=EnviarForm(descricao_revisao=revisao.descricao_revisao),
        form_devolver=DevolverForm(),
        url_ferramenta=url_ferramenta(revisao),
    )


def acoes_disponiveis(usuario: Usuario, revisao: Revisao) -> set[str]:
    """Botões que a tela deve exibir. A checagem definitiva é sempre feita em `fluxo`."""
    acoes: set[str] = set()
    autor = revisao.elaborado_por == usuario.id or usuario.tem_perfil("admin")
    segregado = not (
        current_app.config.get("EXIGIR_SEGREGACAO", True) and revisao.elaborado_por == usuario.id
    )
    atual = revisao.estudo.revisao_atual.id == revisao.id
    if revisao.editavel and autor:
        acoes.add("excluir")
        if usuario.tem_perfil("engenheiro"):
            acoes |= {"editar", "enviar"}
            if revisao.versao_desatualizada:
                acoes.add("recalcular")
    if revisao.status == "em_verificacao" and usuario.tem_perfil("verificador") and segregado:
        acoes |= {"verificar", "devolver"}
    if revisao.status == "verificado" and usuario.tem_perfil("aprovador"):
        acoes.add("emitir")
    if revisao.status == "emitido" and atual and usuario.tem_perfil("engenheiro"):
        acoes.add("nova_revisao")
    return acoes


def _executar(revisao: Revisao, acao, mensagem: str, *args):
    try:
        resultado = acao(current_user, revisao, *args)
    except fluxo.ErroFluxo as erro:
        db.session.rollback()
        flash(erro.mensagem, "danger")
        return None, False
    db.session.commit()
    flash(mensagem, "success")
    return resultado, True


def _voltar(revisao: Revisao):
    return redirect(url_for("core.estudo", estudo_id=revisao.estudo_id, rev=revisao.rev))


@bp.post("/revisoes/<int:revisao_id>/enviar")
def acao_enviar(revisao_id: int):
    revisao = db.get_or_404(Revisao, revisao_id)
    form = EnviarForm()
    if not form.validate():
        flash("Descrição da revisão inválida.", "danger")
        return _voltar(revisao)
    _executar(
        revisao, fluxo.enviar, "Revisão enviada para verificação.", form.descricao_revisao.data
    )
    return _voltar(revisao)


@bp.post("/revisoes/<int:revisao_id>/verificar")
def acao_verificar(revisao_id: int):
    revisao = db.get_or_404(Revisao, revisao_id)
    _executar(revisao, fluxo.verificar, "Revisão verificada.")
    return _voltar(revisao)


@bp.post("/revisoes/<int:revisao_id>/devolver")
def acao_devolver(revisao_id: int):
    revisao = db.get_or_404(Revisao, revisao_id)
    form = DevolverForm()
    if not form.validate():
        flash("Informe o motivo da devolução.", "danger")
        return _voltar(revisao)
    _executar(revisao, fluxo.devolver, "Revisão devolvida ao autor.", form.comentario.data)
    return _voltar(revisao)


@bp.post("/revisoes/<int:revisao_id>/emitir")
def acao_emitir(revisao_id: int):
    revisao = db.get_or_404(Revisao, revisao_id)
    _executar(revisao, fluxo.emitir, "Revisão aprovada e emitida.")
    return _voltar(revisao)


@bp.post("/revisoes/<int:revisao_id>/recalcular")
def acao_recalcular(revisao_id: int):
    revisao = db.get_or_404(Revisao, revisao_id)
    _executar(revisao, fluxo.recalcular_versao_atual, "Recalculado com a versão atual.")
    destino = request.form.get("voltar")
    if destino == "ferramenta":
        return redirect(url_ferramenta(revisao))
    return _voltar(revisao)


@bp.post("/estudos/<int:estudo_id>/nova-revisao")
def acao_nova_revisao(estudo_id: int):
    estudo = db.get_or_404(Estudo, estudo_id)
    try:
        nova = fluxo.nova_revisao(current_user, estudo)
    except fluxo.ErroFluxo as erro:
        db.session.rollback()
        flash(erro.mensagem, "danger")
        return redirect(url_for("core.estudo", estudo_id=estudo.id))
    db.session.commit()
    flash(f"{nova.rotulo} criada em rascunho.", "success")
    return redirect(url_ferramenta(nova))


@bp.post("/revisoes/<int:revisao_id>/excluir")
def acao_excluir(revisao_id: int):
    revisao = db.get_or_404(Revisao, revisao_id)
    estudo_id, numero = revisao.estudo_id, revisao.estudo.numero
    try:
        apagou_estudo = fluxo.excluir_rascunho(current_user, revisao)
    except fluxo.ErroFluxo as erro:
        db.session.rollback()
        flash(erro.mensagem, "danger")
        return _voltar(revisao)
    db.session.commit()
    if apagou_estudo:
        flash(f"Estudo {numero} excluído.", "success")
        return redirect(url_for("core.estudos"))
    flash("Rascunho excluído.", "success")
    return redirect(url_for("core.estudo", estudo_id=estudo_id))


@bp.get("/revisoes/<int:revisao_id>/pdf")
def pdf_revisao(revisao_id: int):
    """PDF da revisão. Emitida: serve o arquivo oficial arquivado (nunca regenera, D4).
    Demais: gera na hora, com marca d'água de rascunho."""
    revisao = db.get_or_404(Revisao, revisao_id)
    if not fluxo.pode_ver_revisao(current_user, revisao):
        abort(404)
    nome = pdf.nome_arquivo(revisao)
    baixar = request.args.get("baixar") == "1"

    if revisao.status == "emitido":
        caminho = pdf.caminho_absoluto(revisao.pdf_caminho) if revisao.pdf_caminho else None
        if caminho is None or not caminho.is_file():
            log.error(
                "PDF oficial ausente",
                extra={"numero": revisao.estudo.numero, "rev": revisao.rev},
            )
            abort(404)
        resposta = send_file(
            caminho, mimetype="application/pdf", as_attachment=baixar, download_name=nome
        )
    else:
        resposta = send_file(
            io.BytesIO(pdf.gerar_pdf(revisao)),
            mimetype="application/pdf",
            as_attachment=baixar,
            download_name=nome,
        )
        resposta.headers["Cache-Control"] = "no-store"

    registrar_auditoria(
        "download_pdf",
        usuario=current_user,
        entidade="revisao",
        entidade_id=revisao.id,
        detalhes={
            "numero": revisao.estudo.numero,
            "rev": revisao.rev,
            "oficial": revisao.status == "emitido",
        },
    )
    db.session.commit()
    return resposta
