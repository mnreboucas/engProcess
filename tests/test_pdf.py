"""Serviço de PDF (Seção 8) e critérios de aceite da Fase 3."""

import io
import re
from pathlib import Path

import pytest
from pypdf import PdfReader
from sqlalchemy import select

from app.core import fluxo, pdf
from app.core.models import Auditoria, Revisao
from app.extensions import db


@pytest.fixture
def estudo(app, equipe, equipamento):
    estudo = fluxo.criar_estudo(equipe["eng"], "exemplo", equipamento, "Pressão de ajuste da PV")
    db.session.commit()
    return estudo


def ler(conteudo: bytes) -> PdfReader:
    return PdfReader(io.BytesIO(conteudo))


def textos(conteudo: bytes) -> list[str]:
    # pypdf junta palavras sem espaço em alguns pontos; normaliza para comparar.
    return [re.sub(r"\s+", " ", p.extract_text()) for p in ler(conteudo).pages]


def emitir(equipe, revisao, descricao="Emissão inicial"):
    fluxo.enviar(equipe["eng"], revisao, descricao)
    fluxo.verificar(equipe["ver"], revisao)
    fluxo.emitir(equipe["apr"], revisao)
    db.session.commit()


# --------------------------------------------------------------------------- nome do arquivo


def test_nome_arquivo_padrao(estudo):
    nome = pdf.nome_arquivo(estudo.revisao_atual)
    assert re.fullmatch(r"MC-EXEMPLO-\d{4}-0001 Rev 0 - TQ-001 - ECO JOR\.pdf", nome)


def test_nome_arquivo_so_caracteres_seguros(estudo):
    estudo.equipamento.tag = "TQ/001: ação*"
    estudo.equipamento.estacao.sigla = "ECO JOÃO"
    nome = pdf.nome_arquivo(estudo.revisao_atual)
    assert re.fullmatch(r"[A-Za-z0-9 .-]+", nome)
    assert "TQ 001 acao - ECO JOAO.pdf" in nome


def test_caminho_fora_da_pasta_e_recusado(app):
    with pytest.raises(pdf.ErroPdf):
        pdf.caminho_absoluto("../../etc/passwd")


# --------------------------------------------------------------------------- conteúdo


def test_rascunho_texto_pesquisavel_e_marca_dagua(estudo):
    paginas = textos(pdf.gerar_pdf(estudo.revisao_atual))
    total = len(paginas)
    assert total >= 2  # capa + cálculo
    for i, texto in enumerate(paginas, start=1):
        assert f"Página {i} de {total}" in texto
        assert "RASCUNHO" in texto  # marca d'água em todas as páginas
        assert estudo.numero in texto  # cabeçalho em todas as páginas
        assert "ECO JOR" in texto and "TQ-001" in texto
        assert "NÃO EMITIDO" in texto  # rodapé
    capa = paginas[0]
    assert "Quadro de revisões" in capa and "Assinaturas" in capa
    assert "Documento não emitido" in capa
    assert "Memória de cálculo" in paginas[1]
    assert "100 kPa" in paginas[1]


def test_paginacao_com_muitas_paginas(estudo):
    """Conteúdo longo: cabeçalho, rodapé e 'Página X de Y' corretos em todas as páginas."""
    revisao = estudo.revisao_atual
    passo = revisao.resultados["passos"][0]
    revisao.resultados = {
        **revisao.resultados,
        "passos": [{**passo, "titulo": f"Passo de teste {i}"} for i in range(60)],
    }
    paginas = textos(pdf.gerar_pdf(revisao))
    total = len(paginas)
    assert total >= 5
    for i, texto in enumerate(paginas, start=1):
        assert f"Página {i} de {total}" in texto
        assert estudo.numero in texto
        assert "Código de verificação" in texto
    todo = " ".join(paginas)
    for i in range(60):
        assert f"{i + 1}. Passo de teste {i} " in todo + " "


def test_emitido_sem_marca_dagua_com_assinaturas_e_hash(equipe, estudo):
    revisao = estudo.revisao_atual
    equipe["eng"].registro_profissional = "RN-210123456"
    equipe["apr"].matricula = "123456"
    emitir(equipe, revisao)
    conteudo = pdf.caminho_absoluto(revisao.pdf_caminho).read_bytes()
    paginas = textos(conteudo)
    todo = " ".join(paginas)
    assert "RASCUNHO" not in todo and "NÃO EMITIDO" not in todo
    assert revisao.hash_entradas[:12] in paginas[0]
    assert "CREA RN-210123456" in paginas[0]
    assert "Matrícula 123456" in paginas[0]
    assert "Emitido em" in paginas[-1]
    assert ler(conteudo).metadata.title.startswith(estudo.numero)


def test_quadro_de_revisoes_inclui_emitidas_anteriores(equipe, estudo):
    emitir(equipe, estudo.revisao_atual)
    rev1 = fluxo.nova_revisao(equipe["eng"], estudo)
    db.session.commit()
    capa = textos(pdf.gerar_pdf(rev1))[0]
    linhas = re.findall(r"(?:^| )([01]) \d{2}/\d{2}/\d{4}", capa)
    assert linhas == ["0", "1"]
    assert "Emissão inicial" in capa


def test_tarja_de_versao_divergente(app, estudo, monkeypatch):
    monkeypatch.setattr(app.extensions["ferramentas"]["exemplo"], "versao_calculo", "1.1.0")
    capa = textos(pdf.gerar_pdf(estudo.revisao_atual))[0]
    assert "Calculado com versão 1.0.0 – versão atual 1.1.0" in capa


def test_alertas_e_verificacoes(estudo):
    revisao = estudo.revisao_atual
    revisao.resultados = {
        **revisao.resultados,
        "alertas": [{"nivel": "warning", "mensagem": "Teto frágil.", "referencia": "§3.3"}],
        "verificacoes": [
            {"item": "PV-01", "criterio": "Q ≥ Qreq", "status": "NÃO ATENDE", "percentual": 87.5}
        ],
    }
    todo = " ".join(textos(pdf.gerar_pdf(revisao)))
    assert "Atenção: Teto frágil." in todo
    assert "PV-01" in todo and "NÃO ATENDE" in todo and "87,5" in todo


def test_template_generico_quando_ferramenta_nao_tem(app, estudo, monkeypatch):
    monkeypatch.setattr(app.extensions["ferramentas"]["exemplo"], "template_pdf", "nao/existe.html")
    todo = " ".join(textos(pdf.gerar_pdf(estudo.revisao_atual)))
    assert "valor_convertido" in todo and "Entradas" in todo


def test_logotipo_configuravel(app, estudo, tmp_path):
    logo = tmp_path / "logo.png"
    # PNG 1x1 válido.
    logo.write_bytes(
        bytes.fromhex(
            "89504e470d0a1a0a0000000d4948445200000001000000010806000000"
            "1f15c4890000000d49444154789c6360f8cf00000301010018dd8db00000000049454e44ae426082"
        )
    )
    app.config["LOGO_PDF"] = str(logo)
    pagina = ler(pdf.gerar_pdf(estudo.revisao_atual)).pages[0]
    assert len(pagina.images) == 1


def test_recursos_externos_bloqueados(app, tmp_path):
    buscador = pdf.criar_buscador()
    with pytest.raises(ValueError):
        buscador.fetch("https://exemplo.com/imagem.png")
    fora = tmp_path.parent / "fora.txt"
    fora.write_text("x")
    with pytest.raises(ValueError, match="não permitido"):
        buscador.fetch(fora.as_uri())
    fonte = Path(app.static_folder) / "fonts" / "DejaVuSans.ttf"
    assert buscador.fetch(fonte.as_uri())


# --------------------------------------------------------------------------- emissão e arquivo


def test_emissao_arquiva_pdf_oficial(equipe, estudo):
    revisao = estudo.revisao_atual
    emitir(equipe, revisao)
    assert revisao.pdf_caminho == f"{estudo.numero}/{pdf.nome_arquivo(revisao)}"
    arquivo = pdf.caminho_absoluto(revisao.pdf_caminho)
    assert arquivo.is_file() and arquivo.read_bytes().startswith(b"%PDF")
    registro = db.session.scalar(select(Auditoria).where(Auditoria.acao == "emitir"))
    assert registro.detalhes["pdf"] == revisao.pdf_caminho


def test_falha_no_pdf_impede_emissao(equipe, estudo, monkeypatch):
    revisao = estudo.revisao_atual
    fluxo.enviar(equipe["eng"], revisao)
    fluxo.verificar(equipe["ver"], revisao)
    db.session.commit()

    def falha(_):
        raise RuntimeError("pango indisponível")

    monkeypatch.setattr(pdf, "gerar_pdf", falha)
    with pytest.raises(fluxo.ErroFluxo, match="PDF oficial"):
        fluxo.emitir(equipe["apr"], revisao)
    db.session.rollback()
    revisao = db.session.get(Revisao, revisao.id)
    assert revisao.status == "verificado" and revisao.pdf_caminho is None


def test_pdf_orfao_de_emissao_anterior_e_preservado(equipe, estudo):
    revisao = estudo.revisao_atual
    destino = pdf.caminho_absoluto(f"{estudo.numero}/{pdf.nome_arquivo(revisao)}")
    destino.parent.mkdir(parents=True)
    destino.write_bytes(b"sobra de uma transacao que falhou")
    emitir(equipe, revisao)
    assert destino.read_bytes().startswith(b"%PDF")
    orfaos = list(destino.parent.glob("*.orfao-*"))
    assert len(orfaos) == 1 and orfaos[0].read_bytes().startswith(b"sobra")


def test_pdf_caminho_imutavel_depois_de_emitido(equipe, estudo):
    from app.core.models import RevisaoImutavel

    revisao = estudo.revisao_atual
    emitir(equipe, revisao)
    revisao.pdf_caminho = "outro.pdf"
    with pytest.raises(RevisaoImutavel):
        db.session.commit()
    db.session.rollback()


# --------------------------------------------------------------------------- download


def test_download_emitido_serve_arquivo_sem_regenerar(como, equipe, estudo, monkeypatch):
    revisao = estudo.revisao_atual
    emitir(equipe, revisao)
    oficial = pdf.caminho_absoluto(revisao.pdf_caminho).read_bytes()

    def nao_regenere(_):
        raise AssertionError("PDF de revisão emitida não pode ser regenerado")

    monkeypatch.setattr(pdf, "gerar_pdf", nao_regenere)
    resposta = como("leitor").get(f"/revisoes/{revisao.id}/pdf?baixar=1")
    assert resposta.status_code == 200
    assert resposta.mimetype == "application/pdf"
    assert resposta.data == oficial
    disposicao = resposta.headers["Content-Disposition"]
    assert disposicao.startswith("attachment") and "Rev 0 - TQ-001 - ECO JOR.pdf" in disposicao
    registro = db.session.scalar(select(Auditoria).where(Auditoria.acao == "download_pdf"))
    assert registro.detalhes["oficial"] is True
    assert registro.usuario_id == equipe["leitor"].id


def test_download_rascunho_gera_na_hora(como, equipe, estudo):
    resposta = como("eng").get(f"/revisoes/{estudo.revisao_atual.id}/pdf")
    assert resposta.status_code == 200
    assert resposta.headers["Content-Disposition"].startswith("inline")
    assert resposta.headers["Cache-Control"] == "no-store"
    assert "RASCUNHO" in textos(resposta.data)[0]


def test_leitor_nao_baixa_rascunho(como, equipe, estudo):
    assert como("leitor").get(f"/revisoes/{estudo.revisao_atual.id}/pdf").status_code == 404


def test_pdf_oficial_ausente_nao_e_regenerado(como, equipe, estudo):
    revisao = estudo.revisao_atual
    emitir(equipe, revisao)
    pdf.caminho_absoluto(revisao.pdf_caminho).unlink()
    assert como("eng").get(f"/revisoes/{revisao.id}/pdf").status_code == 404


def test_downloads_fora_do_historico_do_estudo(como, equipe, estudo):
    cliente = como("eng")
    cliente.get(f"/revisoes/{estudo.revisao_atual.id}/pdf")
    pagina = cliente.get(f"/estudos/{estudo.id}").get_data(as_text=True)
    assert "PDF baixado" not in pagina
    assert "Pré-visualizar PDF" in pagina


def test_emissao_via_http_com_falha_no_pdf(como, equipe, estudo, monkeypatch):
    revisao = estudo.revisao_atual
    como("eng").post(f"/revisoes/{revisao.id}/enviar", data={})
    como("ver").post(f"/revisoes/{revisao.id}/verificar")
    monkeypatch.setattr(pdf, "gerar_pdf", lambda _: (_ for _ in ()).throw(OSError("disco")))
    resposta = como("apr").post(f"/revisoes/{revisao.id}/emitir", follow_redirects=True)
    assert "Não foi possível gerar o PDF oficial" in resposta.get_data(as_text=True)
    assert db.session.get(Revisao, revisao.id).status == "verificado"
