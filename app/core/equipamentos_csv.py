"""Importação da lista de equipamentos por CSV (Seção 16.3).

Colunas: `estacao_sigla`, `tag`, `tipo`, `descricao` (opcional). Aceita vírgula ou ponto e
vírgula (padrão do Excel em português) e UTF-8 (com ou sem BOM) ou Windows-1252. A importação
é tudo ou nada: com qualquer linha inválida, nada é gravado e os erros vêm com o número da linha.
Equipamento já cadastrado (mesma estação e tag) tem tipo e descrição atualizados.
"""

import csv
import io
from dataclasses import dataclass, field

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import select

from app.core.models import TIPOS_EQUIPAMENTO, Equipamento, Estacao
from app.core.validacao import detalhes_validacao
from app.extensions import db

COLUNAS = ("estacao_sigla", "tag", "tipo", "descricao")
OBRIGATORIAS = ("estacao_sigla", "tag", "tipo")
TAMANHO_MAXIMO = 1024 * 1024  # 1 MiB
MAXIMO_LINHAS = 5000
MODELO_CSV = (
    "estacao_sigla;tag;tipo;descricao\r\n"
    "ECO JOR;TQ-001;tanque;Tanque de óleo\r\n"
    "ECO JOR;B-101A;bomba;Bomba de transferência\r\n"
)

_TIPOS_POR_ROTULO = {rotulo.lower(): chave for chave, rotulo in TIPOS_EQUIPAMENTO.items()}


class LinhaEquipamento(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")

    estacao_sigla: str = Field(min_length=1, max_length=20)
    tag: str = Field(min_length=1, max_length=40)
    tipo: str
    descricao: str | None = Field(None, max_length=200)

    @field_validator("estacao_sigla", "tag")
    @classmethod
    def _maiusculas(cls, valor: str) -> str:
        return valor.upper()

    @field_validator("tipo")
    @classmethod
    def _tipo(cls, valor: str) -> str:
        chave = valor.strip().lower()
        if chave in TIPOS_EQUIPAMENTO:
            return chave
        if chave in _TIPOS_POR_ROTULO:
            return _TIPOS_POR_ROTULO[chave]
        raise ValueError(f"Tipo desconhecido; use um de: {', '.join(TIPOS_EQUIPAMENTO)}.")

    @field_validator("descricao")
    @classmethod
    def _vazia(cls, valor: str | None) -> str | None:
        return valor or None


@dataclass
class ResultadoImportacao:
    erros: list[tuple[int, str]] = field(default_factory=list)  # (linha, mensagem)
    criados: int = 0
    atualizados: int = 0

    @property
    def ok(self) -> bool:
        return not self.erros


def _decodificar(conteudo: bytes) -> str:
    try:
        return conteudo.decode("utf-8-sig")
    except UnicodeDecodeError:
        return conteudo.decode("cp1252", errors="replace")


def _delimitador(texto: str) -> str:
    primeira = texto.splitlines()[0] if texto else ""
    return ";" if primeira.count(";") > primeira.count(",") else ","


def ler_csv(conteudo: bytes) -> tuple[list[tuple[int, LinhaEquipamento]], list[tuple[int, str]]]:
    """Valida o arquivo. Devolve (linhas válidas, erros), com o número da linha no arquivo."""
    if len(conteudo) > TAMANHO_MAXIMO:
        return [], [(0, "Arquivo maior que 1 MB.")]
    texto = _decodificar(conteudo)
    if not texto.strip():
        return [], [(0, "Arquivo vazio.")]
    leitor = csv.DictReader(io.StringIO(texto), delimiter=_delimitador(texto))
    cabecalho = [(c or "").strip().lower() for c in (leitor.fieldnames or [])]
    faltando = [c for c in OBRIGATORIAS if c not in cabecalho]
    if faltando:
        return [], [(1, f"Cabeçalho sem a(s) coluna(s): {', '.join(faltando)}.")]
    leitor.fieldnames = cabecalho

    validas: list[tuple[int, LinhaEquipamento]] = []
    erros: list[tuple[int, str]] = []
    vistos: dict[tuple[str, str], int] = {}
    for numero, bruta in enumerate(leitor, start=2):
        if numero - 1 > MAXIMO_LINHAS:
            erros.append((numero, f"Máximo de {MAXIMO_LINHAS} linhas por arquivo."))
            break
        if not any((v or "").strip() for k, v in bruta.items() if k):
            continue  # linha em branco
        try:
            linha = LinhaEquipamento.model_validate({k: bruta.get(k) or "" for k in COLUNAS})
        except ValidationError as erro:
            for d in detalhes_validacao(erro):
                erros.append((numero, f"{d['campo']}: {d['mensagem']}"))
            continue
        chave = (linha.estacao_sigla, linha.tag)
        if chave in vistos:
            erros.append((numero, f"Tag {linha.tag} repetida (já na linha {vistos[chave]})."))
            continue
        vistos[chave] = numero
        validas.append((numero, linha))
    if not validas and not erros:
        erros.append((0, "Nenhum equipamento no arquivo."))
    return validas, erros


def importar_equipamentos(conteudo: bytes) -> ResultadoImportacao:
    """Valida e grava (sem commit). Com erro em qualquer linha, nada é gravado."""
    validas, erros = ler_csv(conteudo)
    resultado = ResultadoImportacao(erros=erros)
    estacoes = {e.sigla.upper(): e for e in db.session.scalars(select(Estacao))}
    for numero, linha in validas:
        if linha.estacao_sigla not in estacoes:
            resultado.erros.append(
                (numero, f"estacao_sigla: estação {linha.estacao_sigla} não cadastrada.")
            )
    if not resultado.ok:
        resultado.erros.sort()
        return resultado

    for _, linha in validas:
        estacao = estacoes[linha.estacao_sigla]
        existente = db.session.scalar(
            select(Equipamento).where(
                Equipamento.estacao_id == estacao.id, Equipamento.tag == linha.tag
            )
        )
        if existente is None:
            db.session.add(
                Equipamento(
                    estacao=estacao, tag=linha.tag, tipo=linha.tipo, descricao=linha.descricao
                )
            )
            resultado.criados += 1
        else:
            existente.tipo = linha.tipo
            existente.descricao = linha.descricao
            resultado.atualizados += 1
    db.session.flush()
    return resultado
