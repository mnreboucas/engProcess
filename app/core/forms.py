"""Formulários do núcleo (Flask-WTF, com CSRF)."""

from flask import current_app
from flask_wtf import FlaskForm
from flask_wtf.file import FileAllowed, FileField, FileRequired
from wtforms import (
    BooleanField,
    DateField,
    EmailField,
    PasswordField,
    SelectField,
    SelectMultipleField,
    StringField,
    SubmitField,
    TextAreaField,
)
from wtforms.validators import DataRequired, Email, EqualTo, Length, Optional, ValidationError
from wtforms.widgets import CheckboxInput, ListWidget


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


# --------------------------------------------------------------------------- estudos


class NovoEstudoForm(FlaskForm):
    ferramenta = SelectField("Ferramenta", validators=[DataRequired()])
    equipamento = SelectField("Equipamento", coerce=int, validators=[DataRequired()])
    titulo = StringField("Título", validators=[DataRequired(), Length(max=200)])
    enviar = SubmitField("Criar estudo")


class ImportarEstudoForm(FlaskForm):
    arquivo = FileField(
        "Arquivo JSON exportado",
        validators=[
            FileRequired("Escolha o arquivo."),
            FileAllowed(["json"], "Envie o arquivo .json exportado de um estudo."),
        ],
    )
    equipamento = SelectField("Equipamento", coerce=int, validators=[Optional()])
    titulo = StringField("Título", validators=[Optional(), Length(max=200)])
    enviar = SubmitField("Importar estudo")


class EnviarForm(FlaskForm):
    descricao_revisao = StringField(
        "Descrição da revisão", validators=[Optional(), Length(max=200)]
    )


class DevolverForm(FlaskForm):
    comentario = TextAreaField(
        "Motivo da devolução",
        validators=[DataRequired(message="Informe o motivo da devolução."), Length(max=4000)],
    )


class FiltroEstudosForm(FlaskForm):
    """Filtros da lista de estudos (GET, sem CSRF)."""

    class Meta:
        csrf = False

    q = StringField("Busca")
    ferramenta = SelectField("Ferramenta", validators=[Optional()])
    estacao = SelectField("Estação", validators=[Optional()])
    status = SelectField("Status", validators=[Optional()])
    autor = SelectField("Autor", validators=[Optional()])
    de = DateField("Criado de", validators=[Optional()])
    ate = DateField("até", validators=[Optional()])


# --------------------------------------------------------------------------- administração


class CheckboxesMultiplos(SelectMultipleField):
    widget = ListWidget(prefix_label=False)
    option_widget = CheckboxInput()


class UsuarioForm(FlaskForm):
    nome = StringField("Nome", validators=[DataRequired(), Length(max=120)])
    email = EmailField("E-mail", validators=[DataRequired(), Email(), Length(max=254)])
    matricula = StringField("Matrícula", validators=[Optional(), Length(max=30)])
    registro_profissional = StringField("CREA", validators=[Optional(), Length(max=30)])
    perfis = CheckboxesMultiplos("Perfis", choices=[])
    ativo = BooleanField("Ativo", default=True)
    senha = PasswordField("Senha", validators=[Optional(), validar_politica_senha])
    enviar = SubmitField("Salvar")


class EstacaoForm(FlaskForm):
    sigla = StringField("Sigla", validators=[DataRequired(), Length(max=20)])
    nome = StringField("Nome", validators=[DataRequired(), Length(max=120)])
    polo = StringField("Polo", validators=[Optional(), Length(max=80)])
    ativo = BooleanField("Ativa", default=True)
    enviar = SubmitField("Salvar")


class EquipamentoForm(FlaskForm):
    estacao_id = SelectField("Estação", coerce=int, validators=[DataRequired()])
    tag = StringField("Tag", validators=[DataRequired(), Length(max=40)])
    tipo = SelectField("Tipo", validators=[DataRequired()])
    descricao = StringField("Descrição", validators=[Optional(), Length(max=200)])
    enviar = SubmitField("Salvar")


class ImportarEquipamentosForm(FlaskForm):
    arquivo = FileField(
        "Arquivo CSV",
        validators=[
            FileRequired("Escolha o arquivo."),
            FileAllowed(["csv", "txt"], "Envie um arquivo .csv."),
        ],
    )
    enviar = SubmitField("Importar")
