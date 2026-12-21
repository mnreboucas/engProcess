"""Serviço de PDF comum (Seção 8): memória de cálculo com WeasyPrint.

- `gerar_pdf(revisao)` monta o HTML (template da ferramenta, que estende `core/pdf_base.html`)
  e devolve os bytes. Rascunhos levam marca d'água; versão de cálculo diferente da atual, tarja.
- `arquivar_pdf_oficial(revisao)` é chamado na emissão: grava o arquivo oficial em disco.
  Revisão emitida nunca regenera PDF (D4): o download serve o arquivo gravado.
"""

import re
import unicodedata
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from flask import current_app, render_template
from jinja2 import TemplateNotFound

from app.core.models import Revisao, agora_utc
from app.logging_config import obter_logger

log = obter_logger("pdf")


class ErroPdf(Exception):
    """Falha ao gerar ou arquivar o PDF."""


# --------------------------------------------------------------------------- nomes e caminhos


def _ascii(texto: str) -> str:
    return unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")


def nome_seguro(bruto: str) -> str:
    """Só letras, números, espaço, hífen e ponto (nome de arquivo portátil)."""
    limpo = re.sub(r"[^A-Za-z0-9 .-]+", " ", _ascii(bruto))
    return re.sub(r" {2,}", " ", limpo).strip(" .")


def nome_arquivo(revisao: Revisao, extensao: str = "pdf") -> str:
    """`MC-API2000-2026-0001 Rev 0 - TQ-001 - ECO JOR.pdf` (só letras, números, espaço, - e .)."""
    estudo = revisao.estudo
    equipamento = estudo.equipamento
    bruto = f"{estudo.numero} Rev {revisao.rev} - {equipamento.tag} - {equipamento.estacao.sigla}"
    return f"{nome_seguro(bruto)}.{extensao}"


def pasta_pdfs() -> Path:
    pasta = current_app.config.get("PDF_DIR") or Path(current_app.instance_path) / "pdfs"
    return Path(pasta)


def caminho_absoluto(pdf_caminho: str) -> Path:
    """Resolve o caminho gravado na revisão (relativo à pasta de PDFs) sem sair dela."""
    base = pasta_pdfs().resolve()
    caminho = (base / pdf_caminho).resolve()
    if not caminho.is_relative_to(base):
        raise ErroPdf("Caminho de PDF fora da pasta de PDFs.")
    return caminho


# --------------------------------------------------------------------------- recursos locais


def _pasta_estatica() -> Path:
    return Path(current_app.static_folder).resolve()


def _pastas_permitidas() -> list[Path]:
    pastas = [_pasta_estatica(), Path(current_app.instance_path).resolve()]
    logo = current_app.config.get("LOGO_PDF")
    if logo:
        pastas.append(Path(logo).resolve().parent)
    return pastas


def criar_buscador():
    """`url_fetcher` do WeasyPrint: só arquivos locais permitidos e `data:`; nada de rede."""
    from urllib.parse import unquote, urlparse

    from weasyprint.urls import URLFetcher

    pastas = _pastas_permitidas()

    class BuscadorLocal(URLFetcher):
        def fetch(self, url, headers=None):
            if url.startswith("file:"):
                caminho = Path(unquote(urlparse(url).path)).resolve()
                if not any(caminho.is_relative_to(pasta) for pasta in pastas):
                    log.warning("arquivo fora das pastas permitidas", extra={"url": url[:200]})
                    raise ValueError(f"Arquivo não permitido no PDF: {url[:80]}")
            return super().fetch(url, headers)

    return BuscadorLocal(allowed_protocols=("file", "data"))


def _uri_logo() -> str | None:
    logo = current_app.config.get("LOGO_PDF")
    if logo and Path(logo).is_file():
        return Path(logo).resolve().as_uri()
    return None


# --------------------------------------------------------------------------- conteúdo


def _agora_local() -> datetime:
    return agora_utc().astimezone(ZoneInfo(current_app.config["FUSO_HORARIO"]))


def contexto_pdf(revisao: Revisao) -> dict:
    from app.core.fluxo import calcular_hash_entradas

    estudo = revisao.estudo
    ferramenta = estudo.ferramenta
    emitido = revisao.status == "emitido"
    codigo = revisao.hash_entradas or calcular_hash_entradas(
        revisao.entradas, revisao.versao_calculo
    )
    # Quadro de revisões: emitidas anteriores + a revisão deste documento (Seção 8).
    quadro = [r for r in estudo.revisoes if r.status == "emitido" and r.rev < revisao.rev]
    quadro.append(revisao)
    versao_atual = ferramenta.versao_calculo if ferramenta else None
    nome_ferramenta = ferramenta.nome if ferramenta else estudo.ferramenta_slug
    resultado = revisao.resultados or {}
    titulo = (
        ferramenta.titulo_pdf if ferramenta else None
    ) or f"Memória de cálculo – {nome_ferramenta}"
    contexto = {
        "revisao": revisao,
        "estudo": estudo,
        "equipamento": estudo.equipamento,
        "estacao": estudo.equipamento.estacao,
        "ferramenta": ferramenta,
        "titulo": titulo,
        "emitido": emitido,
        "codigo_verificacao": codigo[:12],
        "quadro_revisoes": quadro,
        "versao_atual": versao_atual,
        "versao_divergente": bool(versao_atual and revisao.versao_calculo != versao_atual),
        "gerado_em": _agora_local(),
        "logo": _uri_logo(),
        "entradas": revisao.entradas or {},
        "resultados": resultado.get("resultados", {}),
        "passos": resultado.get("passos", []),
        "alertas": resultado.get("alertas", []),
        "verificacoes": resultado.get("verificacoes", []),
    }
    if ferramenta and ferramenta.contexto_pdf:
        contexto.update(ferramenta.contexto_pdf(contexto))
    return contexto


def renderizar_html(revisao: Revisao) -> str:
    contexto = contexto_pdf(revisao)
    ferramenta = contexto["ferramenta"]
    candidatos = [ferramenta.template_pdf] if ferramenta else []
    candidatos.append("core/pdf_generico.html")
    for nome in candidatos:
        try:
            return render_template(nome, **contexto)
        except TemplateNotFound:
            continue
    raise ErroPdf("Template de PDF não encontrado.")  # pragma: no cover


def gerar_pdf(revisao: Revisao) -> bytes:
    from weasyprint import CSS, HTML

    html = renderizar_html(revisao)
    buscador = criar_buscador()
    css = CSS(filename=str(_pasta_estatica() / "css" / "pdf.css"), url_fetcher=buscador)
    documento = HTML(string=html, base_url=_pasta_estatica().as_uri() + "/", url_fetcher=buscador)
    return documento.write_pdf(stylesheets=[css])


def arquivar_pdf_oficial(revisao: Revisao) -> str:
    """Gera e grava o PDF oficial da revisão emitida. Devolve o caminho relativo gravado."""
    if revisao.status != "emitido":
        raise ErroPdf("Só revisões emitidas têm PDF oficial arquivado.")
    conteudo = gerar_pdf(revisao)
    relativo = Path(revisao.estudo.numero) / nome_arquivo(revisao)
    destino = caminho_absoluto(str(relativo))
    destino.parent.mkdir(parents=True, exist_ok=True)
    if destino.exists():
        # Só `emitir()` chama esta função, e a revisão ainda não está emitida no banco:
        # um arquivo já existente é sobra de uma emissão cuja transação falhou.
        orfao = destino.with_name(f"{destino.name}.orfao-{agora_utc():%Y%m%dT%H%M%S}")
        destino.rename(orfao)
        log.warning("PDF órfão de emissão anterior renomeado", extra={"arquivo": orfao.name})
    try:
        # "xb": nunca sobrescreve um PDF oficial já gravado.
        with open(destino, "xb") as arquivo:
            arquivo.write(conteudo)
    except FileExistsError as erro:
        raise ErroPdf(f"Já existe um PDF oficial em {relativo}.") from erro
    log.info(
        "PDF oficial arquivado",
        extra={"numero": revisao.estudo.numero, "rev": revisao.rev, "bytes": len(conteudo)},
    )
    return relativo.as_posix()
