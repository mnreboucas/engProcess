"""Comandos de linha de comando do núcleo (`flask criar-admin`)."""

import click
from flask import Flask, current_app
from sqlalchemy import func, select

from app.core.models import Usuario, registrar_auditoria
from app.extensions import db
from app.logging_config import obter_logger

log = obter_logger("cli")


def registrar_comandos(app: Flask) -> None:
    @app.cli.command("criar-admin")
    @click.option("--nome", prompt="Nome", help="Nome completo do administrador.")
    @click.option("--email", prompt="E-mail", help="E-mail de login (único).")
    @click.option("--matricula", default=None, help="Matrícula (opcional).")
    @click.option("--crea", "registro_profissional", default=None, help="CREA (opcional).")
    @click.option(
        "--senha",
        prompt="Senha",
        hide_input=True,
        confirmation_prompt="Confirme a senha",
        help="Senha (mínimo de 10 caracteres). Prefira digitar no prompt.",
    )
    def criar_admin(nome, email, matricula, registro_profissional, senha):
        """Cria um usuário administrador."""
        email = email.strip().lower()
        minimo = current_app.config["SENHA_TAMANHO_MINIMO"]
        if len(senha) < minimo:
            raise click.ClickException(f"A senha deve ter pelo menos {minimo} caracteres.")
        if db.session.scalar(select(Usuario).where(func.lower(Usuario.email) == email)):
            raise click.ClickException(f"Já existe um usuário com o e-mail {email}.")

        usuario = Usuario(
            nome=nome.strip(),
            email=email,
            matricula=matricula,
            registro_profissional=registro_profissional,
            perfis=["admin"],
        )
        usuario.definir_senha(senha)
        db.session.add(usuario)
        db.session.flush()
        registrar_auditoria(
            "criar_admin",
            usuario=usuario,
            entidade="usuario",
            entidade_id=usuario.id,
            detalhes={"origem": "cli"},
        )
        db.session.commit()
        log.info("administrador criado via CLI", extra={"usuario_id": usuario.id})
        click.echo(f"Administrador {email} criado.")
