"""Regras de negócio dos estudos: numeração, edição e fluxo de status (Seções 6.2, 7 e 7.1).

As views só chamam estas funções; toda checagem de perfil e de estado acontece aqui, no servidor.
Cada função grava auditoria e deixa o commit para quem chama (uma transação por ação).
"""

import hashlib
import json
from datetime import datetime
from zoneinfo import ZoneInfo

from flask import current_app
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.core.models import (
    STATUS_EDITAVEIS,
    Equipamento,
    Estudo,
    Revisao,
    Usuario,
    agora_utc,
    registrar_auditoria,
)
from app.core.registry import Ferramenta
from app.extensions import db
from app.logging_config import obter_logger

log = obter_logger("fluxo")

TENTATIVAS_NUMERACAO = 5


class ErroFluxo(Exception):
    """Ação não permitida no estado atual ou para o perfil do usuário."""

    def __init__(self, mensagem: str, status_http: int = 409) -> None:
        super().__init__(mensagem)
        self.mensagem = mensagem
        self.status_http = status_http


class SemPermissao(ErroFluxo):
    def __init__(self, mensagem: str) -> None:
        super().__init__(mensagem, status_http=403)


# --------------------------------------------------------------------------- utilitários


def calcular_hash_entradas(entradas: dict | None, versao_calculo: str | None) -> str:
    """SHA-256 do JSON canônico das entradas + versão do cálculo (D5)."""
    canonico = json.dumps(
        {"entradas": entradas, "versao_calculo": versao_calculo},
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(canonico.encode("utf-8")).hexdigest()


def obter_ferramenta(slug: str) -> Ferramenta:
    ferramenta = current_app.extensions.get("ferramentas", {}).get(slug)
    if ferramenta is None:
        raise ErroFluxo(f"Ferramenta {slug!r} não está instalada.", status_http=404)
    return ferramenta


def _exigir_perfil(usuario: Usuario, *perfis: str, acao: str) -> None:
    if not usuario.tem_perfil(*perfis):
        raise SemPermissao(f"Seu perfil não permite {acao}.")


def _exigir_status(revisao: Revisao, *status: str, acao: str) -> None:
    if revisao.status not in status:
        raise ErroFluxo(f"Não é possível {acao}: a revisão está {revisao.status_rotulo.lower()}.")


def _eh_autor(usuario: Usuario, revisao: Revisao) -> bool:
    return revisao.elaborado_por == usuario.id or usuario.tem_perfil("admin")


def _detalhes(revisao: Revisao, **extras) -> dict:
    return {"numero": revisao.estudo.numero, "rev": revisao.rev, **extras}


def pode_ver_rascunhos(usuario: Usuario) -> bool:
    """Leitores só veem revisões emitidas (Seção 6.1)."""
    return usuario.tem_perfil("engenheiro", "verificador", "aprovador")


def pode_ver_revisao(usuario: Usuario, revisao: Revisao) -> bool:
    return revisao.status == "emitido" or pode_ver_rascunhos(usuario)


def pode_editar_revisao(usuario: Usuario, revisao: Revisao) -> bool:
    return revisao.editavel and usuario.tem_perfil("engenheiro") and _eh_autor(usuario, revisao)


# --------------------------------------------------------------------------- criação


def _ano_local() -> int:
    return datetime.now(ZoneInfo(current_app.config["FUSO_HORARIO"])).year


def _proximo_sequencial(slug: str, ano: int) -> int:
    atual = db.session.scalar(
        select(func.max(Estudo.sequencial)).where(Estudo.ferramenta_slug == slug, Estudo.ano == ano)
    )
    return (atual or 0) + 1


def formatar_numero_estudo(slug: str, ano: int, sequencial: int) -> str:
    """`MC-<SLUG>-<ANO>-<SEQ>`, ex.: `MC-API2000-2026-0001` (D10)."""
    return f"MC-{slug.upper()}-{ano:04d}-{sequencial:04d}"


def entradas_padrao(ferramenta: Ferramenta) -> dict | None:
    """Entradas iniciais: os valores padrão do schema, se todos os campos tiverem padrão."""
    try:
        return ferramenta.schema_entradas().model_dump(mode="json")
    except Exception:  # noqa: BLE001 — schema com campos obrigatórios: começa vazio
        return None


def criar_estudo(
    usuario: Usuario, ferramenta_slug: str, equipamento: Equipamento, titulo: str
) -> Estudo:
    """Cria o estudo com número sequencial e a revisão 0 em rascunho."""
    _exigir_perfil(usuario, "engenheiro", acao="criar estudos")
    ferramenta = obter_ferramenta(ferramenta_slug)
    ano = _ano_local()

    for tentativa in range(TENTATIVAS_NUMERACAO):
        sequencial = _proximo_sequencial(ferramenta.slug, ano)
        estudo = Estudo(
            numero=formatar_numero_estudo(ferramenta.slug, ano, sequencial),
            ferramenta_slug=ferramenta.slug,
            ano=ano,
            sequencial=sequencial,
            equipamento=equipamento,
            titulo=titulo.strip(),
            criado_por=usuario.id,
        )
        revisao = Revisao(estudo=estudo, rev=0, status="rascunho", elaborado_por=usuario.id)
        _aplicar_calculo(revisao, ferramenta, entradas_padrao(ferramenta))
        try:
            # SAVEPOINT: se outro usuário pegou o mesmo número, tenta o próximo.
            with db.session.begin_nested():
                db.session.add(estudo)
                db.session.flush()
            break
        except IntegrityError:
            log.warning("colisão na numeração do estudo", extra={"tentativa": tentativa + 1})
    else:  # pragma: no cover — só ocorre com concorrência extrema
        raise ErroFluxo("Não foi possível gerar o número do estudo. Tente novamente.")

    registrar_auditoria(
        "criar_estudo",
        usuario=usuario,
        entidade="estudo",
        entidade_id=estudo.id,
        detalhes={"numero": estudo.numero, "ferramenta": ferramenta.slug},
    )
    log.info("estudo criado", extra={"numero": estudo.numero, "usuario_id": usuario.id})
    return estudo


# --------------------------------------------------------------------------- edição


def _aplicar_calculo(revisao: Revisao, ferramenta: Ferramenta, entradas: dict | None) -> None:
    """Valida as entradas, calcula e grava resultados com a versão atual do cálculo."""
    if entradas is None:
        revisao.entradas = None
        revisao.resultados = None
        revisao.versao_calculo = ferramenta.versao_calculo
        return
    modelo: BaseModel = ferramenta.schema_entradas.model_validate(entradas)
    revisao.entradas = modelo.model_dump(mode="json")
    revisao.resultados = ferramenta.calcular(modelo)
    revisao.versao_calculo = ferramenta.versao_calculo


def salvar_entradas(usuario: Usuario, revisao: Revisao, entradas: dict) -> Revisao:
    """Grava novas entradas num rascunho. Levanta `pydantic.ValidationError` se inválidas."""
    _exigir_perfil(usuario, "engenheiro", acao="editar estudos")
    _exigir_status(revisao, *STATUS_EDITAVEIS, acao="editar")
    if not _eh_autor(usuario, revisao):
        raise SemPermissao("Só o autor da revisão pode editá-la.")
    ferramenta = obter_ferramenta(revisao.estudo.ferramenta_slug)
    _aplicar_calculo(revisao, ferramenta, entradas)
    revisao.atualizado_em = agora_utc()
    registrar_auditoria(
        "editar_entradas",
        usuario=usuario,
        entidade="revisao",
        entidade_id=revisao.id,
        detalhes=_detalhes(revisao),
    )
    return revisao


def recalcular_versao_atual(usuario: Usuario, revisao: Revisao) -> Revisao:
    """Recalcula um rascunho desatualizado com a versão atual do cálculo (D6, Seção 5.4)."""
    _exigir_perfil(usuario, "engenheiro", acao="recalcular estudos")
    _exigir_status(revisao, *STATUS_EDITAVEIS, acao="recalcular")
    if not _eh_autor(usuario, revisao):
        raise SemPermissao("Só o autor da revisão pode recalculá-la.")
    ferramenta = obter_ferramenta(revisao.estudo.ferramenta_slug)
    versao_anterior = revisao.versao_calculo
    _aplicar_calculo(revisao, ferramenta, revisao.entradas)
    revisao.atualizado_em = agora_utc()
    registrar_auditoria(
        "recalcular_versao",
        usuario=usuario,
        entidade="revisao",
        entidade_id=revisao.id,
        detalhes=_detalhes(revisao, de=versao_anterior, para=ferramenta.versao_calculo),
    )
    return revisao


# --------------------------------------------------------------------------- transições (7.1)


def enviar(usuario: Usuario, revisao: Revisao, descricao_revisao: str | None = None) -> None:
    """rascunho/devolvido → em_verificacao. Perfil: engenheiro (autor)."""
    _exigir_perfil(usuario, "engenheiro", acao="enviar para verificação")
    _exigir_status(revisao, *STATUS_EDITAVEIS, acao="enviar para verificação")
    if not _eh_autor(usuario, revisao):
        raise SemPermissao("Só o autor da revisão pode enviá-la para verificação.")
    if revisao.entradas is None or revisao.resultados is None:
        raise ErroFluxo("Preencha e calcule as entradas antes de enviar para verificação.")
    if revisao.versao_desatualizada:
        raise ErroFluxo("Recalcule com a versão atual do cálculo antes de enviar.")

    if descricao_revisao is not None:
        revisao.descricao_revisao = descricao_revisao.strip() or None
    revisao.status = "em_verificacao"
    revisao.enviado_em = agora_utc()
    revisao.comentario_verificacao = None
    registrar_auditoria(
        "enviar_verificacao",
        usuario=usuario,
        entidade="revisao",
        entidade_id=revisao.id,
        detalhes=_detalhes(revisao),
    )


def _exigir_segregacao(usuario: Usuario, revisao: Revisao, acao: str) -> None:
    """Quem elaborou não verifica a própria revisão (configurável: EXIGIR_SEGREGACAO)."""
    if current_app.config.get("EXIGIR_SEGREGACAO", True) and revisao.elaborado_por == usuario.id:
        raise SemPermissao(f"O autor da revisão não pode {acao}.")


def verificar(usuario: Usuario, revisao: Revisao) -> None:
    """em_verificacao → verificado. Perfil: verificador."""
    _exigir_perfil(usuario, "verificador", acao="verificar")
    _exigir_status(revisao, "em_verificacao", acao="verificar")
    _exigir_segregacao(usuario, revisao, "verificá-la")
    revisao.status = "verificado"
    revisao.verificador = usuario
    revisao.verificado_por = usuario.id
    revisao.verificado_em = agora_utc()
    registrar_auditoria(
        "verificar",
        usuario=usuario,
        entidade="revisao",
        entidade_id=revisao.id,
        detalhes=_detalhes(revisao),
    )


def devolver(usuario: Usuario, revisao: Revisao, comentario: str) -> None:
    """em_verificacao → devolvido, com comentário obrigatório. Perfil: verificador."""
    _exigir_perfil(usuario, "verificador", acao="devolver")
    _exigir_status(revisao, "em_verificacao", acao="devolver")
    _exigir_segregacao(usuario, revisao, "devolvê-la")
    comentario = (comentario or "").strip()
    if not comentario:
        raise ErroFluxo("Informe o motivo da devolução.", status_http=400)
    revisao.status = "devolvido"
    revisao.comentario_verificacao = comentario
    revisao.devolvido_em = agora_utc()
    registrar_auditoria(
        "devolver",
        usuario=usuario,
        entidade="revisao",
        entidade_id=revisao.id,
        detalhes=_detalhes(revisao, comentario=comentario),
    )


def emitir(usuario: Usuario, revisao: Revisao) -> None:
    """verificado → emitido. Perfil: aprovador.

    Congela a revisão, grava o hash (D3, D5) e gera e arquiva o PDF oficial (D4). Se o PDF
    falhar, nada é emitido: a exceção sobe e quem chama faz rollback.
    """
    from app.core import pdf

    _exigir_perfil(usuario, "aprovador", acao="aprovar e emitir")
    _exigir_status(revisao, "verificado", acao="emitir")
    # Sem autoflush: as consultas feitas ao montar o PDF não podem gravar `status=emitido`
    # antes de `pdf_caminho`; tudo vai ao banco num único flush (a trava de imutabilidade
    # recusaria gravar o caminho numa revisão que o banco já considera emitida).
    try:
        with db.session.no_autoflush:
            revisao.hash_entradas = calcular_hash_entradas(revisao.entradas, revisao.versao_calculo)
            revisao.aprovador = usuario
            revisao.aprovado_por = usuario.id
            revisao.emitido_em = agora_utc()
            revisao.status = "emitido"
            revisao.pdf_caminho = pdf.arquivar_pdf_oficial(revisao)
    except Exception as erro:
        log.exception("falha ao gerar o PDF oficial", extra={"numero": revisao.estudo.numero})
        raise ErroFluxo(
            "Não foi possível gerar o PDF oficial; a revisão não foi emitida.", status_http=500
        ) from erro
    registrar_auditoria(
        "emitir",
        usuario=usuario,
        entidade="revisao",
        entidade_id=revisao.id,
        detalhes=_detalhes(revisao, hash=revisao.hash_entradas, pdf=revisao.pdf_caminho),
    )
    log.info("revisão emitida", extra={"numero": revisao.estudo.numero, "rev": revisao.rev})


def nova_revisao(usuario: Usuario, estudo: Estudo) -> Revisao:
    """Cria a próxima revisão (rascunho) copiando as entradas da última emitida."""
    _exigir_perfil(usuario, "engenheiro", acao="criar revisões")
    atual = estudo.revisao_atual
    if atual.status != "emitido":
        raise ErroFluxo("Já existe uma revisão em andamento para este estudo.")
    ferramenta = obter_ferramenta(estudo.ferramenta_slug)
    nova = Revisao(estudo=estudo, rev=atual.rev + 1, status="rascunho", elaborado_por=usuario.id)
    try:
        _aplicar_calculo(nova, ferramenta, atual.entradas)
    except Exception:  # noqa: BLE001 — schema mudou: mantém as entradas para correção manual
        nova.entradas = atual.entradas
        nova.resultados = atual.resultados
        nova.versao_calculo = atual.versao_calculo
    db.session.add(nova)
    db.session.flush()
    registrar_auditoria(
        "nova_revisao",
        usuario=usuario,
        entidade="revisao",
        entidade_id=nova.id,
        detalhes=_detalhes(nova, origem=atual.rev),
    )
    return nova


def excluir_rascunho(usuario: Usuario, revisao: Revisao) -> bool:
    """Exclui um rascunho (autor ou admin, Seção 6.3). Devolve True se o estudo foi apagado.

    Se for a única revisão, o estudo inteiro é excluído; senão, só a revisão.
    """
    _exigir_status(revisao, *STATUS_EDITAVEIS, acao="excluir")
    if not _eh_autor(usuario, revisao):
        raise SemPermissao("Só o autor ou um administrador pode excluir este rascunho.")
    estudo = revisao.estudo
    detalhes = _detalhes(revisao)
    apagar_estudo = len(estudo.revisoes) == 1
    if apagar_estudo:
        db.session.delete(estudo)
        registrar_auditoria(
            "excluir_estudo",
            usuario=usuario,
            entidade="estudo",
            entidade_id=estudo.id,
            detalhes=detalhes,
        )
    else:
        estudo.revisoes.remove(revisao)
        registrar_auditoria(
            "excluir_revisao",
            usuario=usuario,
            entidade="revisao",
            entidade_id=revisao.id,
            detalhes=detalhes,
        )
    return apagar_estudo
