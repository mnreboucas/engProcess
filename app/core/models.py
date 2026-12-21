"""Modelos do núcleo (Seção 6).

Datas sempre em UTC (Seção 12); a exibição converte para o fuso local em `core.units`.
"""

from datetime import UTC, datetime

from flask import current_app, has_request_context, request
from flask_login import UserMixin
from sqlalchemy import (
    JSON,
    DateTime,
    ForeignKey,
    String,
    Text,
    UniqueConstraint,
    event,
    inspect,
    select,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db, login_manager


def agora_utc() -> datetime:
    return datetime.now(UTC)


# Perfis da Seção 6.1. `admin` pode tudo.
PERFIS = ("leitor", "engenheiro", "verificador", "aprovador", "admin")
PERFIS_ROTULOS = {
    "leitor": "Leitor",
    "engenheiro": "Engenheiro",
    "verificador": "Verificador",
    "aprovador": "Aprovador",
    "admin": "Administrador",
}


class Usuario(UserMixin, db.Model):
    __tablename__ = "usuario"

    id: Mapped[int] = mapped_column(primary_key=True)
    nome: Mapped[str] = mapped_column(String(120))
    email: Mapped[str] = mapped_column(String(254), unique=True, index=True)
    matricula: Mapped[str | None] = mapped_column(String(30))
    registro_profissional: Mapped[str | None] = mapped_column(String(30))  # CREA
    senha_hash: Mapped[str] = mapped_column(String(255))
    perfis: Mapped[list[str]] = mapped_column(JSON, default=list)
    ativo: Mapped[bool] = mapped_column(default=True)
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    def __repr__(self) -> str:
        return f"<Usuario {self.email}>"

    @property
    def is_active(self) -> bool:  # usado pelo Flask-Login
        return self.ativo

    def definir_senha(self, senha: str) -> None:
        # scrypt por padrão (Seção 3: hash forte). Os testes usam um método mais rápido.
        metodo = current_app.config.get("METODO_HASH_SENHA", "scrypt")
        self.senha_hash = generate_password_hash(senha, method=metodo)

    def verificar_senha(self, senha: str) -> bool:
        return check_password_hash(self.senha_hash, senha)

    def tem_perfil(self, *perfis: str) -> bool:
        """True se o usuário tem algum dos perfis pedidos (ou é admin)."""
        meus = set(self.perfis or [])
        return "admin" in meus or bool(meus.intersection(perfis))

    @property
    def perfis_rotulos(self) -> list[str]:
        return [PERFIS_ROTULOS.get(p, p) for p in (self.perfis or [])]


ROTULOS_AUDITORIA = {
    "login": "Login",
    "login_falhou": "Falha de login",
    "logout": "Logout",
    "troca_senha": "Troca de senha",
    "criar_admin": "Administrador criado",
    "criar_estudo": "Estudo criado",
    "editar_entradas": "Entradas editadas",
    "recalcular_versao": "Recalculado com nova versão",
    "enviar_verificacao": "Enviado para verificação",
    "verificar": "Verificado",
    "devolver": "Devolvido",
    "emitir": "Aprovado e emitido",
    "nova_revisao": "Nova revisão",
    "excluir_revisao": "Rascunho excluído",
    "excluir_estudo": "Estudo excluído",
    "download_pdf": "PDF baixado",
    "download_json": "JSON exportado",
    "download_excel": "Excel exportado",
    "importar_estudo": "Estudo importado",
    "importar_equipamentos": "Equipamentos importados (CSV)",
}


class Auditoria(db.Model):
    __tablename__ = "auditoria"

    id: Mapped[int] = mapped_column(primary_key=True)
    usuario_id: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"), index=True)
    acao: Mapped[str] = mapped_column(String(60), index=True)
    entidade: Mapped[str | None] = mapped_column(String(60))
    entidade_id: Mapped[int | None]
    detalhes: Mapped[dict | None] = mapped_column(JSON)
    data_hora: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=agora_utc, index=True
    )
    ip: Mapped[str | None] = mapped_column(String(45))

    usuario: Mapped[Usuario | None] = relationship()

    def __repr__(self) -> str:
        return f"<Auditoria {self.acao} {self.entidade}:{self.entidade_id}>"


def registrar_auditoria(
    acao: str,
    *,
    usuario: Usuario | None = None,
    entidade: str | None = None,
    entidade_id: int | None = None,
    detalhes: dict | None = None,
) -> Auditoria:
    """Cria um registro de auditoria na sessão atual (o commit fica a cargo de quem chama)."""
    registro = Auditoria(
        usuario_id=usuario.id if usuario else None,
        acao=acao,
        entidade=entidade,
        entidade_id=entidade_id,
        detalhes=detalhes,
        ip=request.remote_addr if has_request_context() else None,
    )
    db.session.add(registro)
    return registro


class Estacao(db.Model):
    __tablename__ = "estacao"

    id: Mapped[int] = mapped_column(primary_key=True)
    sigla: Mapped[str] = mapped_column(String(20), unique=True)  # ex.: "ECO JOR"
    nome: Mapped[str] = mapped_column(String(120))
    polo: Mapped[str | None] = mapped_column(String(80))
    ativo: Mapped[bool] = mapped_column(default=True)

    equipamentos: Mapped[list["Equipamento"]] = relationship(
        back_populates="estacao", order_by="Equipamento.tag"
    )

    def __repr__(self) -> str:
        return f"<Estacao {self.sigla}>"


TIPOS_EQUIPAMENTO = {
    "tanque": "Tanque",
    "vaso": "Vaso de pressão",
    "bomba": "Bomba",
    "trocador": "Trocador de calor",
    "tubulacao": "Tubulação",
    "outro": "Outro",
}


class Equipamento(db.Model):
    __tablename__ = "equipamento"
    __table_args__ = (UniqueConstraint("estacao_id", "tag", name="uq_equipamento_estacao_tag"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    estacao_id: Mapped[int] = mapped_column(ForeignKey("estacao.id"), index=True)
    tag: Mapped[str] = mapped_column(String(40))  # ex.: "TQ-001"
    tipo: Mapped[str] = mapped_column(String(20), default="tanque")
    descricao: Mapped[str | None] = mapped_column(String(200))
    dados_cadastrais: Mapped[dict | None] = mapped_column(JSON)

    estacao: Mapped[Estacao] = relationship(back_populates="equipamentos")

    def __repr__(self) -> str:
        return f"<Equipamento {self.tag}>"

    @property
    def tipo_rotulo(self) -> str:
        return TIPOS_EQUIPAMENTO.get(self.tipo, self.tipo)

    @property
    def rotulo(self) -> str:
        return f"{self.tag} – {self.estacao.sigla}"


class Estudo(db.Model):
    __tablename__ = "estudo"
    __table_args__ = (
        # Garante a sequência única por ferramenta e ano (D10, Seção 6.2).
        UniqueConstraint("ferramenta_slug", "ano", "sequencial", name="uq_estudo_sequencia"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    numero: Mapped[str] = mapped_column(String(40), unique=True)  # MC-<SLUG>-<ANO>-<SEQ>
    ferramenta_slug: Mapped[str] = mapped_column(String(40), index=True)
    ano: Mapped[int]
    sequencial: Mapped[int]
    equipamento_id: Mapped[int] = mapped_column(ForeignKey("equipamento.id"), index=True)
    titulo: Mapped[str] = mapped_column(String(200))
    criado_por: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)

    equipamento: Mapped[Equipamento] = relationship()
    autor: Mapped[Usuario] = relationship()
    revisoes: Mapped[list["Revisao"]] = relationship(
        back_populates="estudo", order_by="Revisao.rev", cascade="all, delete-orphan"
    )

    def __repr__(self) -> str:
        return f"<Estudo {self.numero}>"

    @property
    def revisao_atual(self) -> "Revisao":
        return self.revisoes[-1]

    @property
    def revisoes_emitidas(self) -> list["Revisao"]:
        return [r for r in self.revisoes if r.status == "emitido"]

    @property
    def ferramenta(self):
        """Objeto `Ferramenta` registrado (ou None se a ferramenta foi removida)."""
        return current_app.extensions.get("ferramentas", {}).get(self.ferramenta_slug)


# Fluxo da Seção 7. `devolvido` é estado explícito (D8).
STATUS_REVISAO = {
    "rascunho": ("Rascunho", "secondary"),
    "em_verificacao": ("Em verificação", "warning"),
    "verificado": ("Verificado", "info"),
    "devolvido": ("Devolvido", "danger"),
    "emitido": ("Emitido", "success"),
}
STATUS_EDITAVEIS = ("rascunho", "devolvido")


class RevisaoImutavel(Exception):
    """Tentativa de alterar ou apagar uma revisão emitida (D3)."""


class Revisao(db.Model):
    __tablename__ = "revisao"
    __table_args__ = (UniqueConstraint("estudo_id", "rev", name="uq_revisao_estudo_rev"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    estudo_id: Mapped[int] = mapped_column(ForeignKey("estudo.id"), index=True)
    rev: Mapped[int] = mapped_column(default=0)  # 0, 1, 2…
    status: Mapped[str] = mapped_column(String(20), default="rascunho", index=True)
    entradas: Mapped[dict | None] = mapped_column(JSON)
    resultados: Mapped[dict | None] = mapped_column(JSON)
    versao_calculo: Mapped[str | None] = mapped_column(String(20))
    hash_entradas: Mapped[str | None] = mapped_column(String(64))
    descricao_revisao: Mapped[str | None] = mapped_column(String(200))
    comentario_verificacao: Mapped[str | None] = mapped_column(Text)
    pdf_caminho: Mapped[str | None] = mapped_column(String(255))

    elaborado_por: Mapped[int] = mapped_column(ForeignKey("usuario.id"))
    verificado_por: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))
    aprovado_por: Mapped[int | None] = mapped_column(ForeignKey("usuario.id"))

    criado_em: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=agora_utc)
    atualizado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    enviado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    verificado_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    devolvido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    emitido_em: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    estudo: Mapped[Estudo] = relationship(back_populates="revisoes")
    elaborador: Mapped[Usuario] = relationship(foreign_keys=[elaborado_por])
    verificador: Mapped[Usuario | None] = relationship(foreign_keys=[verificado_por])
    aprovador: Mapped[Usuario | None] = relationship(foreign_keys=[aprovado_por])

    def __repr__(self) -> str:
        return f"<Revisao {self.estudo_id} rev {self.rev} {self.status}>"

    @property
    def rotulo(self) -> str:
        return f"Rev {self.rev}"

    @property
    def status_rotulo(self) -> str:
        return STATUS_REVISAO[self.status][0]

    @property
    def status_cor(self) -> str:
        return STATUS_REVISAO[self.status][1]

    @property
    def editavel(self) -> bool:
        return self.status in STATUS_EDITAVEIS

    @property
    def versao_desatualizada(self) -> bool:
        """Rascunho calculado com versão diferente da atual da ferramenta (D6)."""
        ferramenta = self.estudo.ferramenta
        return bool(
            self.editavel
            and ferramenta
            and self.versao_calculo
            and self.versao_calculo != ferramenta.versao_calculo
        )


@event.listens_for(Revisao, "before_update")
def _bloquear_alteracao_emitida(mapper, conexao, revisao: Revisao) -> None:
    """Revisão emitida é imutável (D3): nenhuma coluna pode mudar depois da emissão.

    O status gravado é lido do banco: o histórico do objeto não é confiável se ele expirou.
    """
    tabela = Revisao.__table__
    status_gravado = conexao.scalar(select(tabela.c.status).where(tabela.c.id == revisao.id))
    if status_gravado != "emitido":
        return
    estado = inspect(revisao)
    alteradas = [
        coluna.key
        for coluna in mapper.column_attrs
        if estado.attrs[coluna.key].history.has_changes()
    ]
    if alteradas:
        raise RevisaoImutavel(
            f"Revisão emitida não pode ser alterada (campos: {', '.join(alteradas)})."
        )


@event.listens_for(Revisao, "before_delete")
def _bloquear_exclusao_emitida(mapper, conexao, revisao: Revisao) -> None:
    tabela = Revisao.__table__
    status_gravado = conexao.scalar(select(tabela.c.status).where(tabela.c.id == revisao.id))
    if "emitido" in (status_gravado, revisao.status):
        raise RevisaoImutavel("Revisão emitida não pode ser excluída.")


@login_manager.user_loader
def carregar_usuario(usuario_id: str) -> Usuario | None:
    return db.session.get(Usuario, int(usuario_id))
