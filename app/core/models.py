"""Modelos do núcleo.

Fase 1: `Usuario` e `Auditoria`. Estacao, Equipamento, Estudo e Revisao entram na Fase 2.
Datas sempre em UTC (Seção 12); a exibição converte para o fuso local em `core.units`.
"""

from datetime import UTC, datetime

from flask import has_request_context, request
from flask_login import UserMixin
from sqlalchemy import JSON, DateTime, ForeignKey, String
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
        # werkzeug usa scrypt por padrão (Seção 3: hash forte).
        self.senha_hash = generate_password_hash(senha)

    def verificar_senha(self, senha: str) -> bool:
        return check_password_hash(self.senha_hash, senha)

    def tem_perfil(self, *perfis: str) -> bool:
        """True se o usuário tem algum dos perfis pedidos (ou é admin)."""
        meus = set(self.perfis or [])
        return "admin" in meus or bool(meus.intersection(perfis))

    @property
    def perfis_rotulos(self) -> list[str]:
        return [PERFIS_ROTULOS.get(p, p) for p in (self.perfis or [])]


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


@login_manager.user_loader
def carregar_usuario(usuario_id: str) -> Usuario | None:
    return db.session.get(Usuario, int(usuario_id))
