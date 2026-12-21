"""Formulários do núcleo (Flask-WTF, com CSRF)."""

from flask import current_app
from flask_wtf import FlaskForm
from wtforms import EmailField, PasswordField, SubmitField
from wtforms.validators import DataRequired, Email, EqualTo, ValidationError


class LoginForm(FlaskForm):
    email = EmailField("E-mail", validators=[DataRequired(), Email()])
    senha = PasswordField("Senha", validators=[DataRequired()])
    enviar = SubmitField("Entrar")


def validar_politica_senha(form, campo) -> None:
    minimo = current_app.config["SENHA_TAMANHO_MINIMO"]
    if len(campo.data or "") < minimo:
        raise ValidationError(f"A senha deve ter pelo menos {minimo} caracteres.")


class TrocaSenhaForm(FlaskForm):
    senha_atual = PasswordField("Senha atual", validators=[DataRequired()])
    nova_senha = PasswordField("Nova senha", validators=[DataRequired(), validar_politica_senha])
    confirmacao = PasswordField(
        "Confirme a nova senha",
        validators=[DataRequired(), EqualTo("nova_senha", message="As senhas não conferem.")],
    )
    enviar = SubmitField("Alterar senha")
