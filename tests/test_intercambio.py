"""Exportação/importação JSON e Excel (Seção 16) e critério de aceite da Fase 5."""

import io
import json
from pathlib import Path

import pytest
from openpyxl import load_workbook
from sqlalchemy import select

from app.core import fluxo, intercambio
from app.core.models import Auditoria, Estudo, Revisao
from app.extensions import db

EXEMPLO = Path(__file__).resolve().parent.parent / "examples" / "estudo-exemplo-api2000.json"


def exemplo() -> dict:
    return json.loads(EXEMPLO.read_text(encoding="utf-8"))


def enviar_arquivo(cliente, dados, **campos):
    conteudo = dados if isinstance(dados, bytes) else json.dumps(dados).encode("utf-8")
    return cliente.post(
        "/estudos/importar",
        data={"arquivo": (io.BytesIO(conteudo), "estudo.json"), **campos},
        content_type="multipart/form-data",
    )


def importar(cliente, dados=None, **campos) -> Estudo:
    resposta = enviar_arquivo(cliente, dados or exemplo(), **campos)
    assert resposta.status_code == 302, resposta.get_data(as_text=True)
    return db.session.scalar(select(Estudo).order_by(Estudo.id.desc()))


def exportar(cliente, estudo) -> dict:
    resposta = cliente.get(f"/estudos/{estudo.id}/exportar.json")
    assert resposta.status_code == 200 and resposta.mimetype == "application/json"
    return json.loads(resposta.data)


# --------------------------------------------------------------------------- critério de aceite


def test_exemplo_e_valido_e_reproduz_a_secao_17_2(app):
    arquivo = intercambio.ler_arquivo_estudo(EXEMPLO.read_bytes())
    assert arquivo.ferramenta.slug == "api2000"
    r = exemplo()["revisoes"][0]["resultados"]["resultados"]
    assert r["insp_projeto"] == pytest.approx(848.61, rel=0.005)
    assert r["exp_projeto"] == pytest.approx(385.42, rel=0.005)
    assert r["q_fogo"] == pytest.approx(20464.5, rel=0.005)
    assert [v["status"] for v in exemplo()["revisoes"][0]["resultados"]["verificacoes"]] == [
        "ATENDE",
        "ATENDE",
        "ATENDE",
        "OK",
    ]


def test_importar_e_reexportar_reproduz_os_resultados(como, equipe, equipamento):
    cliente = como("eng")
    original = exemplo()
    estudo = importar(cliente)
    revisao = estudo.revisao_atual
    assert revisao.status == "rascunho" and revisao.rev == 0
    assert estudo.equipamento_id == equipamento.id  # mesma estação e tag do arquivo
    assert estudo.titulo == original["estudo"]["titulo"]
    assert not revisao.versao_desatualizada
    assert revisao.entradas == original["revisoes"][0]["entradas"]
    assert revisao.resultados == original["revisoes"][0]["resultados"]

    reexportado = exportar(cliente, estudo)
    assert reexportado["revisoes"][0]["entradas"] == original["revisoes"][0]["entradas"]
    assert reexportado["revisoes"][0]["resultados"] == original["revisoes"][0]["resultados"]
    for chave in (
        "dispositivos_por_revisao",
        "checklist_por_revisao",
        "premissas",
        "identificacao",
        "versao_calculo",
    ):
        assert reexportado[chave] == original[chave], chave

    # Reimportar o que foi exportado dá de novo os mesmos resultados.
    segundo = importar(cliente, reexportado)
    assert segundo.id != estudo.id and segundo.numero != estudo.numero
    assert segundo.revisao_atual.resultados == original["revisoes"][0]["resultados"]

    auditoria = db.session.scalar(select(Auditoria).where(Auditoria.acao == "importar_estudo"))
    assert auditoria.detalhes["origem"] == "MC-API2000-2026-0001"


def test_exportacao_tem_as_chaves_da_secao_16_1(como, equipe, equipamento):
    dados = exportar(como("eng"), importar(como("eng")))
    for chave in (
        "identificacao",
        "estudo",
        "revisoes",
        "dispositivos_por_revisao",
        "checklist_por_revisao",
        "premissas",
        "versao_calculo",
        "exportado_em",
    ):
        assert chave in dados
    assert dados["formato"] == "engprocess-estudo"
    assert dados["dispositivos_por_revisao"]["0"][0]["tag"] == "PV-1"


# --------------------------------------------------------------------------- versão e validação


def test_versao_diferente_mantem_resultados_e_mostra_banner(como, equipe, equipamento):
    dados = exemplo()
    dados["revisoes"][0]["versao_calculo"] = "0.9.0"
    dados["revisoes"][0]["resultados"]["resultados"]["insp_projeto"] = 1.0  # resultado "antigo"
    cliente = como("eng")
    resposta = enviar_arquivo(cliente, dados)
    estudo = db.session.scalar(select(Estudo).order_by(Estudo.id.desc()))
    revisao = estudo.revisao_atual
    assert revisao.versao_calculo == "0.9.0" and revisao.versao_desatualizada
    assert revisao.resultados["resultados"]["insp_projeto"] == 1.0
    pagina = cliente.get(resposta.headers["Location"], follow_redirects=True)
    texto = pagina.get_data(as_text=True)
    assert "criado com a versão 0.9.0 do cálculo; a versão atual é 1.0.0" in texto
    cliente.post(f"/revisoes/{revisao.id}/recalcular")
    revisao = db.session.get(Revisao, revisao.id)
    assert revisao.versao_calculo == "1.0.0"
    assert revisao.resultados["resultados"]["insp_projeto"] == pytest.approx(848.61, rel=0.005)


def test_equipamento_escolhido_e_titulo(como, equipe, equipamento):
    from app.core.models import Equipamento

    outro = Equipamento(estacao=equipamento.estacao, tag="TQ-002", tipo="tanque")
    db.session.add(outro)
    db.session.commit()
    estudo = importar(como("eng"), equipamento=str(outro.id), titulo="Cópia para o TQ-002")
    assert estudo.equipamento_id == outro.id and estudo.titulo == "Cópia para o TQ-002"


@pytest.mark.parametrize(
    ("alterar", "mensagem"),
    [
        (lambda d: d.update(formato="outro"), "não é uma exportação de estudo"),
        (lambda d: d.update(versao_formato=99), "mais novo que o suportado"),
        (lambda d: d["ferramenta"].update(slug="inexistente"), "não está instalada"),
        (lambda d: d["estudo"]["equipamento"].update(tag="TQ-999"), "escolha um equipamento"),
        (lambda d: d["revisoes"][0]["entradas"]["entradas"].update(H=0), "entradas.entradas.H"),
        (lambda d: d.update(revisoes=[]), "revisoes"),
    ],
)
def test_importacao_invalida(como, equipe, equipamento, alterar, mensagem):
    dados = exemplo()
    alterar(dados)
    resposta = enviar_arquivo(como("eng"), dados)
    assert resposta.status_code == 200
    assert mensagem in resposta.get_data(as_text=True)
    assert db.session.scalar(select(Estudo)) is None


def test_importacao_de_arquivo_que_nao_e_json(como, equipe, equipamento):
    resposta = enviar_arquivo(como("eng"), b"isto nao e json")
    assert "não é um JSON válido" in resposta.get_data(as_text=True)
    resposta = como("eng").post(
        "/estudos/importar",
        data={"arquivo": (io.BytesIO(b"{}"), "estudo.txt")},
        content_type="multipart/form-data",
    )
    assert "Envie o arquivo .json" in resposta.get_data(as_text=True)


def test_arquivo_grande_demais(app):
    with pytest.raises(intercambio.ErroImportacao, match="2 MB"):
        intercambio.ler_arquivo_estudo(b" " * (intercambio.TAMANHO_MAXIMO_JSON + 1))


def test_somente_engenheiro_importa(como, equipe):
    assert como("leitor").get("/estudos/importar").status_code == 403
    assert como("ver").get("/estudos/importar").status_code == 403
    pagina = como("eng").get("/estudos/importar").get_data(as_text=True)
    assert "O mesmo do arquivo" in pagina


# --------------------------------------------------------------------------- visibilidade


def test_leitor_exporta_so_revisoes_emitidas(app, como, equipe, equipamento):
    estudo = importar(como("eng"))
    rev0 = estudo.revisao_atual
    fluxo.enviar(equipe["eng"], rev0, "Emissão inicial")
    fluxo.verificar(equipe["ver"], rev0)
    fluxo.emitir(equipe["apr"], rev0)
    fluxo.nova_revisao(equipe["eng"], estudo)
    db.session.commit()
    assert [r["rev"] for r in exportar(como("eng"), estudo)["revisoes"]] == [0, 1]
    dados = exportar(como("leitor"), estudo)
    assert [r["rev"] for r in dados["revisoes"]] == [0]
    assert dados["revisoes"][0]["hash_entradas"] == rev0.hash_entradas
    assert dados["revisoes"][0]["aprovado_por"] == equipe["apr"].nome
    rev1 = estudo.revisao_atual
    assert como("leitor").get(f"/revisoes/{rev1.id}/excel").status_code == 404


def test_estudo_so_com_rascunho_invisivel_ao_leitor(como, equipe, equipamento):
    estudo = importar(como("eng"))
    assert como("leitor").get(f"/estudos/{estudo.id}/exportar.json").status_code == 404


# --------------------------------------------------------------------------- Excel


def test_excel_tem_as_5_abas(como, equipe, equipamento):
    cliente = como("eng")
    estudo = importar(cliente)
    resposta = cliente.get(f"/revisoes/{estudo.revisao_atual.id}/excel")
    assert resposta.status_code == 200
    assert resposta.mimetype.endswith("spreadsheetml.sheet")
    assert (
        f"{estudo.numero} Rev 0 - TQ-001 - ECO JOR.xlsx" in resposta.headers["Content-Disposition"]
    )
    livro = load_workbook(io.BytesIO(resposta.data))
    assert livro.sheetnames == ["Entradas", "Resultados", "Passos", "Dispositivos", "Verificações"]
    for aba in livro.worksheets:
        assert aba.freeze_panes == "A2"
        assert all(c.font.bold for c in aba[1])

    cab = lambda aba: [c.value for c in livro[aba][1]]  # noqa: E731
    assert cab("Entradas") == ["Campo", "Valor", "Unidade", "Origem"]
    assert cab("Resultados") == ["Grandeza", "Valor", "Unidade", "Referência"]
    assert cab("Passos") == [
        "Título",
        "Equação",
        "Substituição",
        "Resultado",
        "Unidade",
        "Referência",
    ]
    assert cab("Verificações") == ["Item", "Critério", "Status", "Percentual (%)"]
    assert cab("Dispositivos")[0] == "Tag" and cab("Dispositivos")[-1] == "Status"

    entradas = {r[0]: r[1:] for r in livro["Entradas"].iter_rows(min_row=2, values_only=True)}
    assert entradas["Geometria – Altura do costado"] == (9600, "mm", "padrão (a confirmar)")
    assert entradas["Fluido – Pressão de vapor verdadeira"][0] == "não informada (→ volátil)"
    resultados = {r[0]: r[1] for r in livro["Resultados"].iter_rows(min_row=2, values_only=True)}
    assert resultados["Inspiração de projeto"] == pytest.approx(848.61, rel=0.005)
    assert resultados["Vazão de emergência (projeto)"] == pytest.approx(20464.5, rel=0.005)
    verificacoes = list(livro["Verificações"].iter_rows(min_row=2, values_only=True))
    assert verificacoes[0][2:] == ("ATENDE", 233.5)
    dispositivos = list(livro["Dispositivos"].iter_rows(min_row=2, values_only=True))
    assert [d[0] for d in dispositivos] == ["PV-1", "EV-1"] and dispositivos[0][-1] == "OK"
    assert livro["Passos"].max_row > 20

    downloads = db.session.scalars(
        select(Auditoria.acao).where(Auditoria.acao.like("download_%"))
    ).all()
    assert "download_excel" in downloads
    historico = cliente.get(f"/estudos/{estudo.id}").get_data(as_text=True)
    assert "Excel exportado" not in historico and "Estudo importado" in historico


def test_excel_generico_para_ferramenta_sem_planilha(como, equipe, equipamento):
    cliente = como("eng")
    estudo = fluxo.criar_estudo(equipe["eng"], "exemplo", equipamento, "Conversão")
    db.session.commit()
    resposta = cliente.get(f"/revisoes/{estudo.revisao_atual.id}/excel")
    livro = load_workbook(io.BytesIO(resposta.data))
    entradas = {r[0]: r[1] for r in livro["Entradas"].iter_rows(min_row=2, values_only=True)}
    assert "valor" in entradas and "grandeza" in entradas
    assert livro["Dispositivos"].max_row == 1
    dados = exportar(cliente, estudo)
    assert "dispositivos_por_revisao" not in dados and "premissas" not in dados


def test_botoes_de_exportacao_no_estudo(como, equipe, equipamento):
    cliente = como("eng")
    estudo = importar(cliente)
    pagina = cliente.get(f"/estudos/{estudo.id}").get_data(as_text=True)
    assert f"/estudos/{estudo.id}/exportar.json" in pagina
    assert f"/revisoes/{estudo.revisao_atual.id}/excel" in pagina
    assert "/estudos/importar" in cliente.get("/estudos").get_data(as_text=True)
