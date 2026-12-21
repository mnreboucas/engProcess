"""Ferramenta API 2000 integrada ao núcleo: tela, cálculo ao vivo, gravação e PDF (Fase 4)."""

import io
import re

import pytest
from pypdf import PdfReader

from app.core import fluxo
from app.core.models import Revisao
from app.extensions import db
from app.ferramentas.api2000.tests.test_calc import EV_1, PV_1

TITULO = (
    "Memória de Cálculo – Dimensionamento e Avaliação de Dispositivos de Alívio de Pressão e Vácuo"
)


@pytest.fixture
def estudo(app, equipe, equipamento):
    estudo = fluxo.criar_estudo(equipe["eng"], "api2000", equipamento, "Válvulas PV do TQ-001")
    db.session.commit()
    return estudo


def html(resposta):
    assert resposta.status_code == 200, resposta.status_code
    return resposta.get_data(as_text=True)


def texto_pdf(conteudo: bytes) -> str:
    leitor = PdfReader(io.BytesIO(conteudo))
    return re.sub(r"\s+", " ", " ".join(p.extract_text() for p in leitor.pages))


def entradas_17_2():
    return {
        "identificacao": {"tag": "TQ-001", "estacao": "ECO JOR", "observacoes": "Obs. do usuário"},
        "entradas": {"Tarm": 35, "Vproj": 0.25},
        "dispositivos": [PV_1, EV_1],
        "checklist": [{"item": "3.2.5.12", "resposta": "S", "observacao": "LV do separador"}],
    }


def test_registrada_no_menu(client, logar, equipe):
    logar()
    pagina = html(client.get("/"))
    assert "Respiro de tanques (API 2000)" in pagina and "Alívio e segurança" in pagina


def test_tela_avulsa_tem_as_abas(client, logar, equipe):
    logar()
    pagina = html(client.get("/ferramentas/api2000/"))
    for aba in (
        "Identificação",
        "Tanque e processo",
        "Resultados",
        "Dispositivos",
        "Avaliação",
        "Outros cenários",
        "Premissas",
    ):
        assert aba in pagina
    assert 'name="entradas.H"' in pagina and 'value="9600"' in pagina
    assert 'name="checklist.12.resposta"' in pagina
    assert "data-modelo-dispositivo" in pagina
    assert "api2000.js" in pagina
    assert 'aria-describedby="ajuda-entradas-H' in pagina


def test_calcular_endpoint(client, logar, equipe):
    logar()
    resposta = client.post("/ferramentas/api2000/calcular", json=entradas_17_2())
    assert resposta.status_code == 200
    dados = resposta.get_json()
    assert dados["resultados"]["insp_projeto"] == pytest.approx(848.61, rel=0.005)
    assert [v["status"] for v in dados["verificacoes"]] == ["ATENDE", "ATENDE", "ATENDE", "OK"]


def test_calcular_valida_campos_aninhados(client, logar, equipe):
    logar()
    corpo = {"entradas": {"H": 0, "lat": 95}, "dispositivos": [{"tag": "", "k": 2}]}
    resposta = client.post("/ferramentas/api2000/calcular", json=corpo)
    assert resposta.status_code == 400
    campos = {d["campo"] for d in resposta.get_json()["detalhes"]}
    assert {"entradas.H", "entradas.lat", "dispositivos.0.tag", "dispositivos.0.k"} <= campos


def test_salvar_e_reabrir(client, logar, equipe, estudo):
    logar()
    revisao = estudo.revisao_atual
    resposta = client.post(f"/revisoes/{revisao.id}/entradas", json=entradas_17_2())
    assert resposta.status_code == 200 and resposta.get_json()["salvo"]
    gravada = db.session.get(Revisao, revisao.id)
    assert gravada.entradas["dispositivos"][0]["tag"] == "PV-1"
    assert gravada.resultados["resultados"]["exp_projeto"] == pytest.approx(385.42, rel=0.005)
    pagina = html(client.get(f"/ferramentas/api2000/revisao/{revisao.id}"))
    assert 'value="PV-1"' in pagina and 'name="dispositivos.1.cap_pressao"' in pagina
    assert 'value="21000"' in pagina


def test_revisao_de_outra_ferramenta_da_404(client, logar, equipe, equipamento):
    logar()
    outro = fluxo.criar_estudo(equipe["eng"], "exemplo", equipamento, "Conversão")
    db.session.commit()
    assert client.get(f"/ferramentas/api2000/revisao/{outro.revisao_atual.id}").status_code == 404


def test_leitor_ve_somente_leitura(app, como, equipe, estudo):
    revisao = estudo.revisao_atual
    fluxo.salvar_entradas(equipe["eng"], revisao, entradas_17_2())
    fluxo.enviar(equipe["eng"], revisao, "Emissão inicial")
    db.session.commit()
    pagina = html(como("ver").get(f"/ferramentas/api2000/revisao/{revisao.id}"))
    assert "data-somente-leitura" in pagina and "<fieldset disabled" in pagina


def test_banner_versao_desatualizada(app, como, equipe, estudo, monkeypatch):
    monkeypatch.setattr(app.extensions["ferramentas"]["api2000"], "versao_calculo", "9.9.9")
    revisao = estudo.revisao_atual
    pagina = html(como("eng").get(f"/ferramentas/api2000/revisao/{revisao.id}"))
    assert "criado com a versão 1.0.0 do cálculo; a versão atual é 9.9.9" in pagina
    assert "Recalcular com a versão atual" in pagina
    resposta = como("eng").post(f"/revisoes/{revisao.id}/recalcular", data={"voltar": "ferramenta"})
    assert "/ferramentas/api2000/revisao/" in resposta.headers["Location"]
    assert db.session.get(Revisao, revisao.id).versao_calculo == "9.9.9"
    assert "criado com a versão" not in html(
        como("eng").get(f"/ferramentas/api2000/revisao/{revisao.id}")
    )


def test_pdf_tem_todas_as_secoes(client, logar, equipe, estudo):
    logar()
    revisao = estudo.revisao_atual
    client.post(f"/revisoes/{revisao.id}/entradas", json=entradas_17_2())
    resposta = client.get(f"/revisoes/{revisao.id}/pdf")
    assert resposta.status_code == 200 and resposta.mimetype == "application/pdf"
    texto = texto_pdf(resposta.data)
    secoes = [
        TITULO,
        "Quadro de revisões",
        "1. Objetivo e escopo",
        "2. Referências",
        "3. Dados de entrada",
        "4. Premissas",
        "5. Cálculos",
        "6. Resumo das vazões requeridas",
        "7. Dispositivos instalados",
        "8. Avaliação",
        "9. Cenários adicionais avaliados",
        "10. Alertas e pendências",
        "11. Conclusão",
        "12. Assinaturas",
    ]
    for secao in secoes:
        assert secao in texto, secao
    posicoes = [texto.index(s) for s in secoes[2:]]
    assert posicoes == sorted(posicoes)
    # Conteúdo: equação literal com substituição, origem dos dados, avaliação e cenários.
    assert "VIT = C · Vtk^0,7 · Ri" in texto and "6,5 × 847,2^0,7" in texto
    assert "(a confirmar)" in texto and "informado" in texto and "calculado" in texto
    assert "ATENDE (234%)" in texto and "ATENDE (118%)" in texto and "ATENDE (107%)" in texto
    assert "Falha de válvula de controle" in texto and "LV do separador" in texto
    assert "ATENDEM aos requisitos de pressão, vácuo e emergência" in texto
    assert "Obs. do usuário" in texto
    assert "API Std 2000" in texto and "ABNT NBR 17505-2" in texto
    assert "RASCUNHO" in texto


def test_pdf_com_versao_divergente(app, client, logar, equipe, estudo, monkeypatch):
    logar()
    monkeypatch.setattr(app.extensions["ferramentas"]["api2000"], "versao_calculo", "9.9.9")
    texto = texto_pdf(client.get(f"/revisoes/{estudo.revisao_atual.id}/pdf").data)
    assert "Calculado com versão 1.0.0 – versão atual 9.9.9" in texto


def test_pdf_emitido_sem_dispositivos(app, client, como, equipe, estudo):
    revisao = estudo.revisao_atual
    fluxo.enviar(equipe["eng"], revisao, "Emissão inicial")
    fluxo.verificar(equipe["ver"], revisao)
    fluxo.emitir(equipe["apr"], revisao)
    db.session.commit()
    texto = texto_pdf(como("leitor").get(f"/revisoes/{revisao.id}/pdf").data)
    assert "Nenhum dispositivo cadastrado" in texto and "PENDENTE" in texto
    assert "RASCUNHO" not in texto
