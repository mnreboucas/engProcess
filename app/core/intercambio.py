"""Exportação e importação de estudos (Seção 16): JSON completo e planilha Excel.

- `exportar_estudo()` monta o JSON do estudo com as revisões visíveis ao usuário.
- `importar_estudo()` cria um estudo novo, em rascunho, a partir desse JSON (Seção 16.1).
- `gerar_planilha()` produz o Excel de uma revisão com as 5 abas da Seção 16.2.
"""

import io
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from sqlalchemy import select

from app.core import fluxo
from app.core.models import Equipamento, Estacao, Estudo, Revisao, Usuario, agora_utc
from app.core.registry import Ferramenta
from app.extensions import db

FORMATO = "engprocess-estudo"
VERSAO_FORMATO = 1
TAMANHO_MAXIMO_JSON = 2 * 1024 * 1024  # 2 MiB


def _iso(valor: datetime | None) -> str | None:
    return valor.isoformat() if valor else None


def _nome(usuario: Usuario | None) -> str | None:
    return usuario.nome if usuario else None


# --------------------------------------------------------------------------- exportação JSON


def exportar_revisao(revisao: Revisao) -> dict:
    return {
        "rev": revisao.rev,
        "status": revisao.status,
        "descricao_revisao": revisao.descricao_revisao,
        "versao_calculo": revisao.versao_calculo,
        "hash_entradas": revisao.hash_entradas,
        "elaborado_por": _nome(revisao.elaborador),
        "verificado_por": _nome(revisao.verificador),
        "aprovado_por": _nome(revisao.aprovador),
        "criado_em": _iso(revisao.criado_em),
        "emitido_em": _iso(revisao.emitido_em),
        "entradas": revisao.entradas,
        "resultados": revisao.resultados,
    }


def exportar_estudo(estudo: Estudo, revisoes: list[Revisao]) -> dict:
    """JSON do estudo (Seção 16.1). `revisoes`: as que o usuário pode ver, em ordem de rev."""
    ultima = revisoes[-1]
    entradas = ultima.entradas or {}
    ferramenta = estudo.ferramenta

    def por_revisao(chave: str) -> dict[str, Any]:
        return {
            str(r.rev): (r.entradas or {}).get(chave)
            for r in revisoes
            if isinstance(r.entradas, dict) and chave in r.entradas
        }

    dados = {
        "formato": FORMATO,
        "versao_formato": VERSAO_FORMATO,
        "exportado_em": _iso(agora_utc()),
        "ferramenta": {
            "slug": estudo.ferramenta_slug,
            "nome": ferramenta.nome if ferramenta else None,
            "norma": ferramenta.norma if ferramenta else None,
        },
        "versao_calculo": ultima.versao_calculo,
        "identificacao": entradas.get("identificacao") if isinstance(entradas, dict) else None,
        "estudo": {
            "numero": estudo.numero,
            "titulo": estudo.titulo,
            "criado_em": _iso(estudo.criado_em),
            "estacao": {
                "sigla": estudo.equipamento.estacao.sigla,
                "nome": estudo.equipamento.estacao.nome,
            },
            "equipamento": {
                "tag": estudo.equipamento.tag,
                "tipo": estudo.equipamento.tipo,
                "descricao": estudo.equipamento.descricao,
            },
        },
        "revisoes": [exportar_revisao(r) for r in revisoes],
    }
    # Atalhos da Seção 16.1, quando as entradas da ferramenta têm essas partes (ex.: api2000).
    for chave in ("dispositivos", "checklist"):
        valores = por_revisao(chave)
        if valores:
            dados[f"{chave}_por_revisao"] = valores
    if isinstance(entradas, dict) and "premissas" in entradas:
        dados["premissas"] = entradas["premissas"]
    return dados


def nome_arquivo_estudo(estudo: Estudo, extensao: str) -> str:
    """`MC-API2000-2026-0001 - TQ-001 - ECO JOR.json` (mesmo padrão do PDF, sem a revisão)."""
    from app.core.pdf import nome_seguro  # noqa: PLC0415

    equipamento = estudo.equipamento
    bruto = f"{estudo.numero} - {equipamento.tag} - {equipamento.estacao.sigla}"
    return f"{nome_seguro(bruto)}.{extensao}"


# --------------------------------------------------------------------------- importação JSON


class _Modelo(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class _FerramentaArquivo(_Modelo):
    slug: str = Field(min_length=1, max_length=40)


class _EstacaoArquivo(_Modelo):
    sigla: str = Field(min_length=1, max_length=20)


class _EquipamentoArquivo(_Modelo):
    tag: str = Field(min_length=1, max_length=40)


class _EstudoArquivo(_Modelo):
    numero: str = Field("", max_length=40)
    titulo: str = Field(min_length=1, max_length=200)
    estacao: _EstacaoArquivo
    equipamento: _EquipamentoArquivo


class _RevisaoArquivo(_Modelo):
    rev: int = Field(ge=0)
    versao_calculo: str | None = Field(None, max_length=20)
    entradas: dict
    resultados: dict | None = None


class ArquivoEstudo(_Modelo):
    """Validação do JSON importado (só o que a importação usa; o resto é ignorado)."""

    formato: str
    versao_formato: int
    ferramenta: _FerramentaArquivo
    estudo: _EstudoArquivo
    revisoes: list[_RevisaoArquivo] = Field(min_length=1)

    @field_validator("formato")
    @classmethod
    def _formato(cls, valor: str) -> str:
        if valor != FORMATO:
            raise ValueError("O arquivo não é uma exportação de estudo do engProcess.")
        return valor

    @field_validator("versao_formato")
    @classmethod
    def _versao(cls, valor: int) -> int:
        if valor > VERSAO_FORMATO:
            raise ValueError(
                f"Formato versão {valor} é mais novo que o suportado ({VERSAO_FORMATO})."
            )
        return valor

    @property
    def ultima_revisao(self) -> _RevisaoArquivo:
        return max(self.revisoes, key=lambda r: r.rev)


class ErroImportacao(Exception):
    def __init__(self, mensagens: list[str]) -> None:
        super().__init__("; ".join(mensagens))
        self.mensagens = mensagens


def ler_arquivo_estudo(conteudo: bytes) -> ArquivoEstudo:
    """Lê e valida o JSON. Levanta `ErroImportacao` com mensagens em português."""
    from app.core.validacao import detalhes_validacao  # noqa: PLC0415

    if len(conteudo) > TAMANHO_MAXIMO_JSON:
        raise ErroImportacao(["Arquivo maior que 2 MB."])
    try:
        return ArquivoEstudo.model_validate_json(conteudo)
    except ValidationError as erro:
        if any(e["type"] == "json_invalid" for e in erro.errors()):
            raise ErroImportacao(["O arquivo não é um JSON válido."]) from None
        raise ErroImportacao(
            [f"{d['campo']}: {d['mensagem']}" for d in detalhes_validacao(erro)]
        ) from None


def equipamento_do_arquivo(arquivo: ArquivoEstudo) -> Equipamento | None:
    """Equipamento cadastrado com a mesma estação (sigla) e tag do arquivo, se houver."""
    return db.session.scalar(
        select(Equipamento)
        .join(Equipamento.estacao)
        .where(
            Estacao.sigla == arquivo.estudo.estacao.sigla.upper(),
            Equipamento.tag == arquivo.estudo.equipamento.tag.upper(),
        )
    )


def importar_estudo(
    usuario: Usuario,
    arquivo: ArquivoEstudo,
    equipamento: Equipamento | None = None,
    titulo: str | None = None,
) -> Estudo:
    """Cria um estudo novo com a última revisão do arquivo como Rev 0 em rascunho.

    Mesma versão do cálculo: recalcula (reproduz os resultados exportados).
    Versão diferente: mantém resultados e versão do arquivo; a revisão abre com o aviso de
    versão desatualizada e o botão "Recalcular" (Seção 5.4). As entradas são sempre validadas.
    """
    from app.core.validacao import detalhes_validacao  # noqa: PLC0415

    ferramenta: Ferramenta = fluxo.obter_ferramenta(arquivo.ferramenta.slug)
    equipamento = equipamento or equipamento_do_arquivo(arquivo)
    if equipamento is None:
        raise ErroImportacao(
            [
                f"Equipamento {arquivo.estudo.equipamento.tag} da estação "
                f"{arquivo.estudo.estacao.sigla} não está cadastrado: escolha um equipamento."
            ]
        )
    origem = arquivo.ultima_revisao
    try:
        modelo = ferramenta.schema_entradas.model_validate(origem.entradas)
    except ValidationError as erro:
        raise ErroImportacao(
            [f"entradas.{d['campo']}: {d['mensagem']}" for d in detalhes_validacao(erro)]
        ) from None

    estudo = fluxo.criar_estudo(
        usuario, ferramenta.slug, equipamento, (titulo or arquivo.estudo.titulo).strip()
    )
    revisao = estudo.revisao_atual
    versao_arquivo = origem.versao_calculo
    if versao_arquivo == ferramenta.versao_calculo or origem.resultados is None:
        revisao.entradas = modelo.model_dump(mode="json")
        revisao.resultados = ferramenta.calcular(modelo)
        revisao.versao_calculo = ferramenta.versao_calculo
    else:
        revisao.entradas = modelo.model_dump(mode="json")
        revisao.resultados = origem.resultados
        revisao.versao_calculo = versao_arquivo

    from app.core.models import registrar_auditoria  # noqa: PLC0415

    registrar_auditoria(
        "importar_estudo",
        usuario=usuario,
        entidade="estudo",
        entidade_id=estudo.id,
        detalhes={
            "numero": estudo.numero,
            "origem": arquivo.estudo.numero or None,
            "rev_origem": origem.rev,
            "versao_calculo": versao_arquivo,
        },
    )
    return estudo


# --------------------------------------------------------------------------- planilha Excel


def _valor_celula(valor: Any) -> Any:
    if valor is None:
        return None
    if isinstance(valor, bool):
        return "Sim" if valor else "Não"
    if isinstance(valor, int | float | str):
        return valor
    return str(valor)


def planilha_generica(contexto: dict) -> dict:
    """Linhas das abas Entradas, Resultados e Dispositivos para ferramentas sem `planilha`."""

    def achatar(prefixo: str, valor: Any, saida: list) -> None:
        if isinstance(valor, dict):
            for chave, item in valor.items():
                achatar(f"{prefixo}.{chave}" if prefixo else chave, item, saida)
        elif isinstance(valor, list):
            for i, item in enumerate(valor):
                achatar(f"{prefixo}.{i}", item, saida)
        else:
            saida.append((prefixo, valor, "", "informado"))

    entradas: list = []
    achatar("", contexto.get("entradas") or {}, entradas)
    resultados = [
        (chave, valor, "", "")
        for chave, valor in (contexto.get("resultados") or {}).items()
        if not isinstance(valor, dict | list)
    ]
    return {"entradas": entradas, "resultados": resultados, "dispositivos": None}


ABAS = (
    ("Entradas", ("Campo", "Valor", "Unidade", "Origem")),
    ("Resultados", ("Grandeza", "Valor", "Unidade", "Referência")),
    ("Passos", ("Título", "Equação", "Substituição", "Resultado", "Unidade", "Referência")),
    ("Dispositivos", None),
    ("Verificações", ("Item", "Critério", "Status", "Percentual (%)")),
)


def gerar_planilha(revisao: Revisao) -> bytes:
    """Excel da revisão com as 5 abas da Seção 16.2 (cabeçalho em negrito, 1ª linha congelada)."""
    from openpyxl import Workbook  # noqa: PLC0415
    from openpyxl.styles import Font  # noqa: PLC0415
    from openpyxl.utils import get_column_letter  # noqa: PLC0415

    ferramenta = revisao.estudo.ferramenta
    resultado = revisao.resultados or {}
    contexto = {
        "revisao": revisao,
        "entradas": revisao.entradas or {},
        "resultados": resultado.get("resultados", {}),
        "passos": resultado.get("passos", []),
        "alertas": resultado.get("alertas", []),
        "verificacoes": resultado.get("verificacoes", []),
    }
    gerar = (ferramenta.planilha if ferramenta else None) or planilha_generica
    dados = gerar(contexto)
    dispositivos = dados.get("dispositivos") or {"colunas": ("Tag", "Status"), "linhas": []}

    linhas = {
        "Entradas": dados.get("entradas", []),
        "Resultados": dados.get("resultados", []),
        "Passos": [
            (
                p.get("titulo"),
                p.get("equacao"),
                p.get("substituicao"),
                p.get("resultado"),
                p.get("unidade"),
                p.get("referencia"),
            )
            for p in contexto["passos"]
        ],
        "Dispositivos": dispositivos["linhas"],
        "Verificações": [
            (
                v.get("item"),
                v.get("criterio"),
                v.get("status"),
                round(v["percentual"], 1) if isinstance(v.get("percentual"), float) else None,
            )
            for v in contexto["verificacoes"]
        ],
    }

    livro = Workbook()
    livro.remove(livro.active)
    negrito = Font(bold=True)
    for nome, cabecalho in ABAS:
        aba = livro.create_sheet(nome)
        cabecalho = cabecalho or tuple(dispositivos["colunas"])
        aba.append(list(cabecalho))
        for celula in aba[1]:
            celula.font = negrito
        for linha in linhas[nome]:
            aba.append([_valor_celula(v) for v in linha])
        aba.freeze_panes = "A2"
        for indice, _ in enumerate(cabecalho, start=1):
            letra = get_column_letter(indice)
            maior = max((len(str(c.value)) for c in aba[letra] if c.value is not None), default=8)
            aba.column_dimensions[letra].width = min(max(10, maior + 2), 70)

    livro.properties.title = f"{revisao.estudo.numero} Rev {revisao.rev}"
    livro.properties.creator = "engProcess"
    buffer = io.BytesIO()
    livro.save(buffer)
    return buffer.getvalue()
