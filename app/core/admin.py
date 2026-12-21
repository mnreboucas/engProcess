"""Administração: usuários e perfis, estações e equipamentos (Seção 9). Só perfil `admin`."""

from flask import Response, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func, select

from app.core import bp, equipamentos_csv
from app.core.forms import EquipamentoForm, EstacaoForm, ImportarEquipamentosForm, UsuarioForm
from app.core.models import (
    PERFIS,
    PERFIS_ROTULOS,
    TIPOS_EQUIPAMENTO,
    Equipamento,
    Estacao,
    Usuario,
    registrar_auditoria,
)
from app.extensions import db


@bp.before_request
def _somente_admin():
    if request.endpoint and request.endpoint.startswith("core.admin_"):
        if not current_user.is_authenticated:
            return None  # o guard global de login trata
        if not current_user.tem_perfil("admin"):
            abort(403)
    return None


@bp.get("/admin")
def admin_inicio():
    return redirect(url_for("core.admin_usuarios"))


# --------------------------------------------------------------------------- usuários


@bp.get("/admin/usuarios")
def admin_usuarios():
    usuarios = db.session.scalars(select(Usuario).order_by(Usuario.nome)).all()
    return render_template("core/admin/usuarios.html", usuarios=usuarios)


@bp.route("/admin/usuarios/novo", methods=["GET", "POST"])
@bp.route("/admin/usuarios/<int:usuario_id>", methods=["GET", "POST"])
def admin_usuario(usuario_id: int | None = None):
    usuario = db.get_or_404(Usuario, usuario_id) if usuario_id else None
    form = UsuarioForm(obj=usuario)
    form.perfis.choices = [(p, PERFIS_ROTULOS[p]) for p in PERFIS]

    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        duplicado = db.session.scalar(
            select(Usuario).where(
                func.lower(Usuario.email) == email, Usuario.id != (usuario_id or 0)
            )
        )
        if duplicado:
            form.email.errors.append("Já existe um usuário com este e-mail.")
        elif usuario is None and not form.senha.data:
            form.senha.errors.append("Defina uma senha inicial.")
        elif (
            usuario is not None
            and usuario.id == current_user.id
            and ("admin" not in form.perfis.data or not form.ativo.data)
        ):
            form.perfis.errors.append(
                "Você não pode remover seu próprio perfil de administrador nem se desativar."
            )
        else:
            novo = usuario is None
            if novo:
                usuario = Usuario()
                db.session.add(usuario)
            usuario.nome = form.nome.data.strip()
            usuario.email = email
            usuario.matricula = form.matricula.data or None
            usuario.registro_profissional = form.registro_profissional.data or None
            usuario.perfis = [p for p in PERFIS if p in form.perfis.data]
            usuario.ativo = form.ativo.data
            if form.senha.data:
                usuario.definir_senha(form.senha.data)
            db.session.flush()
            registrar_auditoria(
                "criar_usuario" if novo else "editar_usuario",
                usuario=current_user,
                entidade="usuario",
                entidade_id=usuario.id,
                detalhes={
                    "email": usuario.email,
                    "perfis": usuario.perfis,
                    "ativo": usuario.ativo,
                    "senha_redefinida": bool(form.senha.data),
                },
            )
            db.session.commit()
            flash(f"Usuário {usuario.email} salvo.", "success")
            return redirect(url_for("core.admin_usuarios"))
    return render_template("core/admin/usuario_form.html", form=form, usuario=usuario)


# --------------------------------------------------------------------------- estações


@bp.get("/admin/estacoes")
def admin_estacoes():
    estacoes = db.session.scalars(select(Estacao).order_by(Estacao.sigla)).all()
    return render_template("core/admin/estacoes.html", estacoes=estacoes)


@bp.route("/admin/estacoes/nova", methods=["GET", "POST"])
@bp.route("/admin/estacoes/<int:estacao_id>", methods=["GET", "POST"])
def admin_estacao(estacao_id: int | None = None):
    estacao = db.get_or_404(Estacao, estacao_id) if estacao_id else None
    form = EstacaoForm(obj=estacao)
    if form.validate_on_submit():
        sigla = form.sigla.data.strip().upper()
        duplicada = db.session.scalar(
            select(Estacao).where(Estacao.sigla == sigla, Estacao.id != (estacao_id or 0))
        )
        if duplicada:
            form.sigla.errors.append("Já existe uma estação com esta sigla.")
        else:
            nova = estacao is None
            if nova:
                estacao = Estacao()
                db.session.add(estacao)
            estacao.sigla = sigla
            estacao.nome = form.nome.data.strip()
            estacao.polo = form.polo.data or None
            estacao.ativo = form.ativo.data
            db.session.flush()
            registrar_auditoria(
                "criar_estacao" if nova else "editar_estacao",
                usuario=current_user,
                entidade="estacao",
                entidade_id=estacao.id,
                detalhes={"sigla": estacao.sigla, "ativo": estacao.ativo},
            )
            db.session.commit()
            flash(f"Estação {estacao.sigla} salva.", "success")
            return redirect(url_for("core.admin_estacoes"))
    return render_template("core/admin/estacao_form.html", form=form, estacao=estacao)


# --------------------------------------------------------------------------- equipamentos


@bp.get("/admin/equipamentos")
def admin_equipamentos():
    estacao_id = request.args.get("estacao", type=int)
    consulta = (
        select(Equipamento).join(Equipamento.estacao).order_by(Estacao.sigla, Equipamento.tag)
    )
    if estacao_id:
        consulta = consulta.where(Equipamento.estacao_id == estacao_id)
    equipamentos = db.session.scalars(consulta).all()
    estacoes = db.session.scalars(select(Estacao).order_by(Estacao.sigla)).all()
    return render_template(
        "core/admin/equipamentos.html",
        equipamentos=equipamentos,
        estacoes=estacoes,
        estacao_id=estacao_id,
    )


@bp.route("/admin/equipamentos/novo", methods=["GET", "POST"])
@bp.route("/admin/equipamentos/<int:equipamento_id>", methods=["GET", "POST"])
def admin_equipamento(equipamento_id: int | None = None):
    equipamento = db.get_or_404(Equipamento, equipamento_id) if equipamento_id else None
    form = EquipamentoForm(obj=equipamento)
    estacoes = db.session.scalars(select(Estacao).order_by(Estacao.sigla)).all()
    form.estacao_id.choices = [(e.id, f"{e.sigla} – {e.nome}") for e in estacoes]
    form.tipo.choices = list(TIPOS_EQUIPAMENTO.items())
    if not estacoes:
        flash("Cadastre uma estação antes de cadastrar equipamentos.", "warning")
        return redirect(url_for("core.admin_estacao"))

    if form.validate_on_submit():
        tag = form.tag.data.strip().upper()
        duplicado = db.session.scalar(
            select(Equipamento).where(
                Equipamento.estacao_id == form.estacao_id.data,
                Equipamento.tag == tag,
                Equipamento.id != (equipamento_id or 0),
            )
        )
        if duplicado:
            form.tag.errors.append("Já existe um equipamento com esta tag nesta estação.")
        else:
            novo = equipamento is None
            if novo:
                equipamento = Equipamento()
                db.session.add(equipamento)
            equipamento.estacao_id = form.estacao_id.data
            equipamento.tag = tag
            equipamento.tipo = form.tipo.data
            equipamento.descricao = form.descricao.data or None
            db.session.flush()
            registrar_auditoria(
                "criar_equipamento" if novo else "editar_equipamento",
                usuario=current_user,
                entidade="equipamento",
                entidade_id=equipamento.id,
                detalhes={"tag": equipamento.tag, "estacao_id": equipamento.estacao_id},
            )
            db.session.commit()
            flash(f"Equipamento {equipamento.tag} salvo.", "success")
            return redirect(url_for("core.admin_equipamentos"))
    return render_template("core/admin/equipamento_form.html", form=form, equipamento=equipamento)


@bp.route("/admin/equipamentos/importar", methods=["GET", "POST"])
def admin_importar_equipamentos():
    form = ImportarEquipamentosForm()
    resultado = None
    if form.validate_on_submit():
        conteudo = form.arquivo.data.read(equipamentos_csv.TAMANHO_MAXIMO + 1)
        resultado = equipamentos_csv.importar_equipamentos(conteudo)
        if resultado.ok:
            registrar_auditoria(
                "importar_equipamentos",
                usuario=current_user,
                entidade="equipamento",
                detalhes={"criados": resultado.criados, "atualizados": resultado.atualizados},
            )
            db.session.commit()
            flash(
                f"Importação concluída: {resultado.criados} equipamento(s) criado(s) e "
                f"{resultado.atualizados} atualizado(s).",
                "success",
            )
            return redirect(url_for("core.admin_equipamentos"))
        db.session.rollback()
    return render_template(
        "core/admin/importar_equipamentos.html",
        form=form,
        resultado=resultado,
        colunas=equipamentos_csv.COLUNAS,
        tipos=TIPOS_EQUIPAMENTO,
    )


@bp.get("/admin/equipamentos/modelo.csv")
def admin_modelo_csv():
    return Response(
        "\ufeff" + equipamentos_csv.MODELO_CSV,
        mimetype="text/csv",
        headers={"Content-Disposition": "attachment; filename=modelo-equipamentos.csv"},
    )
