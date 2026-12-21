"""Login, logout, troca de senha e autorização por perfil (Seções 6.1 e 10)."""

from functools import wraps
from urllib.parse import urlsplit

from flask import abort, current_app, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy import func, select

from app.core import bp
from app.core.forms import LoginForm, TrocaSenhaForm
from app.core.models import Usuario, registrar_auditoria
from app.extensions import db, limiter
from app.logging_config import obter_logger

log = obter_logger("auth")


def perfil_requerido(*perfis: str):
    """Restringe a view a usuários com algum dos perfis (admin sempre passa)."""

    def decorador(view):
        @wraps(view)
        @login_required
        def envoltorio(*args, **kwargs):
            if not current_user.tem_perfil(*perfis):
                abort(403)
            return view(*args, **kwargs)

        return envoltorio

    return decorador


def _destino_seguro(destino: str | None) -> str:
    """Aceita apenas caminhos relativos do próprio site (evita open redirect)."""
    if destino:
        partes = urlsplit(destino)
        if not partes.scheme and not partes.netloc and destino.startswith("/"):
            return destino
    return url_for("core.painel")


def _limite_login() -> str:
    return current_app.config["LIMITE_LOGIN"]


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit(
    _limite_login,
    methods=["POST"],
    # Só tentativas com falha contam para o bloqueio; login bem-sucedido redireciona (302).
    deduct_when=lambda resposta: resposta.status_code != 302,
)
def login():
    if current_user.is_authenticated:
        return redirect(url_for("core.painel"))

    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        usuario = db.session.scalar(select(Usuario).where(func.lower(Usuario.email) == email))
        if usuario and usuario.ativo and usuario.verificar_senha(form.senha.data):
            session.clear()
            session.permanent = True  # expira após PERMANENT_SESSION_LIFETIME de inatividade
            login_user(usuario)
            registrar_auditoria(
                "login", usuario=usuario, entidade="usuario", entidade_id=usuario.id
            )
            db.session.commit()
            log.info("login efetuado", extra={"usuario_id": usuario.id})
            return redirect(_destino_seguro(request.args.get("next")))

        registrar_auditoria(
            "login_falhou",
            usuario=usuario,
            entidade="usuario",
            entidade_id=usuario.id if usuario else None,
            detalhes={"email": email},
        )
        db.session.commit()
        log.warning("tentativa de login falhou", extra={"email": email})
        flash("E-mail ou senha inválidos.", "danger")

    return render_template("core/login.html", form=form)


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    registrar_auditoria(
        "logout", usuario=current_user, entidade="usuario", entidade_id=current_user.id
    )
    db.session.commit()
    log.info("logout", extra={"usuario_id": current_user.id})
    logout_user()
    session.clear()
    flash("Você saiu da plataforma.", "info")
    return redirect(url_for("core.login"))


@bp.route("/perfil", methods=["GET", "POST"])
@login_required
def perfil():
    form = TrocaSenhaForm()
    if form.validate_on_submit():
        if not current_user.verificar_senha(form.senha_atual.data):
            form.senha_atual.errors.append("Senha atual incorreta.")
        else:
            current_user.definir_senha(form.nova_senha.data)
            registrar_auditoria(
                "troca_senha",
                usuario=current_user,
                entidade="usuario",
                entidade_id=current_user.id,
            )
            db.session.commit()
            log.info("senha alterada", extra={"usuario_id": current_user.id})
            flash("Senha alterada com sucesso.", "success")
            return redirect(url_for("core.perfil"))
    return render_template("core/perfil.html", form=form)
