"""Casos de teste da Seção 17.2 (tolerância ±0,5%) e regras das Seções 14.5–14.7."""

import pytest
from pydantic import ValidationError

from app.ferramentas.api2000 import calc
from app.ferramentas.api2000 import tabelas as t
from app.ferramentas.api2000.schema import CAMPOS, PADROES, Entradas

TOL = 0.005

PV_1 = {
    "tag": "PV-1",
    "tipo": "pv",
    "set_pressao": 2.5,
    "p_alivio": 3.5,
    "cap_pressao": 900,
    "set_vacuo": 2.0,
    "v_alivio": 2.5,
    "cap_vacuo": 1000,
    "corta_chamas": "S",
}
EV_1 = {
    "tag": "EV-1",
    "tipo": "emergencia",
    "set_pressao": 3.0,
    "p_alivio": 3.4,
    "cap_pressao": 21000,
}


def rodar(entradas=None, dispositivos=None, **extra):
    dados = {"entradas": entradas or {}, "dispositivos": dispositivos or [], **extra}
    return calc.calcular(Entradas.model_validate(dados))


def verificacao(saida, item):
    return next(v for v in saida["verificacoes"] if v["item"] == item)


def mensagens(saida):
    return " | ".join(a["mensagem"] for a in saida["alertas"])


# --------------------------------------------------------------------------- Seção 17.2


@pytest.mark.parametrize(
    ("chave", "esperado"),
    [
        ("ATWS", 304.37),
        ("Vtk", 847.17),
        ("Y", 0.32),
        ("C", 6.5),
        ("VOT", 138.14),
        ("VIT", 728.61),
        ("insp_geral", 848.61),
        ("exp_geral", 378.14),
        ("insp_anexo_a", 255.82),
        ("exp_anexo_a", 385.42),
        ("insp_projeto", 848.61),
        ("exp_projeto", 385.42),
        ("Q", 4129700),
        ("q_fogo", 20464.5),
        ("q_tabela7", 19910),
        ("P_teto_kpa", 0.3666),
        ("P_teto_mbar", 3.67),
    ],
)
def test_caso_17_2_vazoes(chave, esperado):
    resultados = rodar()["resultados"]
    assert resultados[chave] == pytest.approx(esperado, rel=TOL)


def test_caso_17_2_padroes_sao_os_da_especificacao():
    assert PADROES["H"] == 9600 and PADROES["D"] == 10600 and PADROES["lat"] == 10.65
    assert PADROES["TVP"] is None and PADROES["FP"] is None and PADROES["Pproj"] is None
    assert PADROES["F"] == "sem_isolamento" and t.TABELA_9["sem_isolamento"][1] == 1.0
    assert {c.id for c in CAMPOS} == set(PADROES)


def test_caso_17_2_avaliacao():
    saida = rodar(dispositivos=[PV_1, EV_1])
    pressao = verificacao(saida, "Pressão normal")
    vacuo = verificacao(saida, "Vácuo")
    fogo = verificacao(saida, "Emergência (fogo)")
    assert pressao["status"] == "ATENDE" and round(pressao["percentual"]) == 234
    assert vacuo["status"] == "ATENDE" and round(vacuo["percentual"]) == 118
    assert fogo["status"] == "ATENDE" and round(fogo["percentual"]) == 107
    assert verificacao(saida, "Corta-chamas")["status"] == "OK"
    assert [d["status"] for d in saida["resultados"]["dispositivos"]] == ["OK", "OK"]
    assert (
        "ATENDEM aos requisitos de pressão, vácuo e emergência"
        in (saida["resultados"]["conclusao"])
    )
    assert saida["resultados"]["recomendacoes"] == []


def test_caso_17_2_eq25():
    assert calc.estimativa_eq25(324, 0.5, 3.5, 101.325, 30) == pytest.approx(1731, rel=TOL)


# --------------------------------------------------------------------------- geometria e fatores


def test_altura_molhada_limitada_e_elevacao():
    r = rodar({"elev": 5})["resultados"]
    assert r["Hm"] == pytest.approx(4.14)
    r = rodar({"elev": 12})["resultados"]
    assert r["Hm"] == 0 and r["ATWS"] == 0
    r = rodar({"H": 6000})["resultados"]
    assert r["Hm"] == pytest.approx(6.0)


def test_classificacao_volatil():
    assert rodar({"TVP": 3})["resultados"]["Vop"] == pytest.approx(120)
    assert rodar({"TVP": 8})["resultados"]["Vop"] == pytest.approx(240)
    assert rodar({"TVP": 5.0})["resultados"]["Vop"] == pytest.approx(120)  # > 5,0 é volátil


@pytest.mark.parametrize(
    ("lat", "hexano", "tarm", "y", "c"),
    [
        (10.65, "N", 35, 0.32, 6.5),
        (10.65, "S", 20, 0.32, 4.0),
        (10.65, "S", 25, 0.32, 6.5),
        (42, "S", 20, 0.25, 3.0),
        (58, "N", 20, 0.25, 5.0),
        (60, "S", 20, 0.20, 2.5),
        (60, "S", 30, 0.20, 4.0),
    ],
)
def test_fatores_y_c(lat, hexano, tarm, y, c):
    r = rodar({"lat": lat, "hexLike": hexano, "Tarm": tarm})["resultados"]
    assert (r["Y"], r["C"]) == (y, c)


def test_flash_e_isolamento_entram_nas_vazoes():
    base = rodar()["resultados"]
    r = rodar({"Qflash": 50, "Ri": 0.5})["resultados"]
    assert r["VOT"] == pytest.approx(base["VOT"] / 2)
    assert r["exp_geral"] == pytest.approx(base["VOT"] / 2 + 240 + 50)


# --------------------------------------------------------------------------- Anexo A


def test_interpolacao_tabela_a3():
    assert calc.interpolar(t.TABELA_A3, 847.17, 1) == pytest.approx(143.02, abs=0.01)
    assert calc.interpolar(t.TABELA_A3, 5, 1) == pytest.approx(0.845)  # 0,169 por m³
    assert calc.interpolar(t.TABELA_A3, 40000, 1) == 2495


def test_anexo_a_fp_alto_usa_col3():
    r = rodar({"FP": 40})["resultados"]
    esperado = 1.01 * 120 + calc.interpolar(t.TABELA_A3, r["Vtk"], 2)
    assert r["exp_anexo_a"] == pytest.approx(esperado)
    assert not r["fp_baixo"]


@pytest.mark.parametrize(
    ("entradas", "motivo"),
    [({"Tarm": 50}, "Tarm > 48,9"), ({"Ri": 0.8}, "Ri ≠ 1"), ({"H": 20000, "D": 50000}, "30.000")],
)
def test_anexo_a_nao_aplicavel(entradas, motivo):
    saida = rodar(entradas)
    r = saida["resultados"]
    assert not r["anexo_a_aplicavel"] and r["insp_anexo_a"] is None
    assert r["insp_projeto"] == r["insp_geral"] and r["exp_projeto"] == r["exp_geral"]
    assert motivo in mensagens(saida) and "apenas o método geral" in mensagens(saida)


# --------------------------------------------------------------------------- fogo


@pytest.mark.parametrize(
    ("atws", "pproj", "faixa", "q"),
    [
        (10, None, "ate_18_6", 631500),
        (50, None, "ate_93", 224200 * 50**0.566),
        (200, None, "ate_260", 630400 * 200**0.338),
        (300, 10, "acima_260_p_alta", 43200 * 300**0.82),
        (300, 7, "acima_260_p_baixa", 4129700),
    ],
)
def test_tabela_3(atws, pproj, faixa, q):
    assert calc.calor_fogo(atws, pproj) == (pytest.approx(q), faixa)


def test_tabela_7_e_eq16():
    assert calc.vazao_tabela7(1, None, 1)[0] == pytest.approx(304)  # proporcional abaixo de 2
    assert calc.vazao_tabela7(100, None, 1)[0] == pytest.approx((13801 + 15461) / 2)
    assert calc.vazao_tabela7(100, None, 0.5)[0] == pytest.approx((13801 + 15461) / 4)
    assert calc.vazao_tabela7(300, 10, 1)[0] == pytest.approx(208.2 * 300**0.82)
    assert calc.vazao_tabela7(300, None, 0.3)[0] == pytest.approx(19910 * 0.3)


def test_fator_f_e_tbolha():
    base = rodar()["resultados"]["q_fogo"]
    assert rodar({"F": "isolado_2_5"})["resultados"]["q_fogo"] == pytest.approx(base * 0.3)
    assert rodar({"F": "enterrado"})["resultados"]["q_fogo"] == 0
    r = rodar({"Tbolha": 50})["resultados"]
    assert r["T_bolha_K"] == pytest.approx(323.15)


# --------------------------------------------------------------------------- limites e status


def test_limites_com_pproj():
    r = rodar({"Pproj": 0.6, "Vproj": 0.3})["resultados"]
    assert r["P_lim_mbar"] == pytest.approx(6) and r["V_lim_mbar"] == pytest.approx(3)


@pytest.mark.parametrize(
    ("dados", "status", "nivel"),
    [
        ({"p_alivio": 4.0}, "Pressão de alívio > projeto", "danger"),
        ({"v_alivio": 3.0}, "Vácuo de alívio > projeto", "danger"),
        ({"set_pressao": 3.67, "p_alivio": 3.6}, "Set ≥ projeto: reduzir set", "danger"),
        ({"set_vacuo": 2.5}, "Set vácuo ≥ projeto", "danger"),
        ({"set_pressao": 3.0, "p_alivio": 2.8}, "Set > alívio: revisar", "warning"),
        ({}, "OK", "success"),
        ({"p_alivio": 4.0, "v_alivio": 3.0}, "Pressão de alívio > projeto", "danger"),
    ],
)
def test_status_por_linha(dados, status, nivel):
    saida = rodar(dispositivos=[{"tag": "X", **dados}])
    linha = saida["resultados"]["dispositivos"][0]
    assert (linha["status"], linha["nivel"]) == (status, nivel)
    if nivel != "success":
        assert f"X: {status}" in mensagens(saida)


def test_conversao_base_da_curva():
    saida = rodar(
        dispositivos=[
            {"tag": "A", "cap_pressao": 1000, "cap_vacuo": 1000, "base_curva": "protego"},
            {"tag": "B", "cap_pressao": 10000, "base_curva": "scfh"},
        ]
    )
    a, b = saida["resultados"]["dispositivos"]
    assert a["cap_pressao_nm3h"] == pytest.approx(920) and a["cap_vacuo_nm3h"] == pytest.approx(920)
    assert b["cap_pressao_nm3h"] == pytest.approx(268)


def test_somas_por_tipo():
    saida = rodar(
        dispositivos=[
            {"tag": "P", "tipo": "pressao", "cap_pressao": 100, "cap_vacuo": 999},
            {"tag": "V", "tipo": "vacuo", "cap_pressao": 999, "cap_vacuo": 200},
            {"tag": "E", "tipo": "emergencia", "cap_pressao": 1000, "cap_vacuo": 999},
            {"tag": "R", "tipo": "respiro_aberto", "cap_pressao": 10, "cap_vacuo": 20},
        ]
    )
    r = saida["resultados"]
    assert r["cap_p_normal"] == 110
    assert r["cap_v"] == 220
    assert r["cap_p_fogo"] == 1110


def test_nao_atende_gera_recomendacoes_e_conclusao():
    saida = rodar(dispositivos=[{**PV_1, "cap_pressao": 300}])
    pressao = verificacao(saida, "Pressão normal")
    assert pressao["status"] == "NÃO ATENDE" and pressao["nivel"] == "danger"
    assert verificacao(saida, "Emergência (fogo)")["status"] == "NÃO ATENDE"
    r = saida["resultados"]
    assert "NÃO ATENDEM aos requisitos de pressão (78% do requerido) e emergência" in r["conclusao"]
    assert "Atendem aos requisitos de vácuo" in r["conclusao"]
    assert r["recomendacoes"][: len(t.RECOMENDACOES)] == list(t.RECOMENDACOES)


def test_sem_dispositivos_fica_pendente():
    saida = rodar()
    for item in ("Pressão normal", "Vácuo", "Emergência (fogo)", "Corta-chamas"):
        assert verificacao(saida, item)["status"] == "PENDENTE"
    assert "Nenhum dispositivo cadastrado" in saida["resultados"]["conclusao"]


def test_teto_fragil():
    saida = rodar({"frag": "S"}, dispositivos=[PV_1, EV_1])
    fogo = verificacao(saida, "Emergência (fogo)")
    assert fogo["status"] == "PENDENTE" and "API 650 5.10.2.6" in fogo["criterio"]
    assert "Teto frágil com D < 15 m" in mensagens(saida)
    assert "Pendências: emergência (fogo)" in saida["resultados"]["conclusao"]
    assert "Teto frágil" not in mensagens(rodar({"frag": "S", "D": 20000}))


# --------------------------------------------------------------------------- corta-chamas


@pytest.mark.parametrize(
    ("entradas", "corta_chamas", "status"),
    [
        ({}, "S", "OK"),
        ({}, "N", "FALTANDO"),
        ({"FP": 70, "Tarm": 35}, "N", "NÃO EXIGIDO"),
        ({"FP": 70, "Tarm": 70}, "N", "FALTANDO"),  # Tarm ≥ FP
        ({"FP": 50}, "N", "FALTANDO"),  # FP < 60
    ],
)
def test_corta_chamas(entradas, corta_chamas, status):
    saida = rodar(entradas, dispositivos=[{**PV_1, "corta_chamas": corta_chamas}, EV_1])
    assert verificacao(saida, "Corta-chamas")["status"] == status
    if status == "FALTANDO":
        assert "sem corta-chamas" in saida["resultados"]["conclusao"]
        assert any("corta-chamas" in rec for rec in saida["resultados"]["recomendacoes"])


def test_corta_chamas_so_com_emergencia_fica_pendente():
    saida = rodar(dispositivos=[EV_1])
    assert verificacao(saida, "Corta-chamas")["status"] == "PENDENTE"


# --------------------------------------------------------------------------- Eq. 25


def test_eq25_vira_capacidade_quando_sem_curva():
    disp = {"tag": "PV-2", "p_alivio": 3.5, "amin": 324, "k": 0.5}
    saida = rodar(dispositivos=[disp])
    linha = saida["resultados"]["dispositivos"][0]
    assert linha["q_est"] == pytest.approx(1731, rel=TOL)
    assert linha["cap_pressao_nm3h"] == linha["q_est"]
    assert "estimada pela Eq. 25" in mensagens(saida)
    assert t.AVISO_EQ25 in mensagens(saida)
    assert any(p["titulo"] == "Estimativa Eq. 25 – PV-2" for p in saida["passos"])


def test_eq25_nao_substitui_curva_informada():
    disp = {**PV_1, "amin": 324, "k": 0.5, "p_alivio_est": 3.5}
    linha = rodar(dispositivos=[disp])["resultados"]["dispositivos"][0]
    assert linha["cap_pressao_nm3h"] == 900 and linha["q_est"] == pytest.approx(1731, rel=TOL)


# --------------------------------------------------------------------------- alertas e contrato


def test_alertas_padrao():
    texto = mensagens(rodar())
    assert "vazão de flash está zerada" in texto
    assert "TVP não informada" in texto
    assert "Ponto de fulgor desconhecido" in texto
    assert "Pressão de projeto não informada" in texto
    texto = mensagens(rodar({"flashSN": "N", "TVP": 10, "FP": 70, "Pproj": 0.5, "fv": 0.8}))
    assert "flash" not in texto and "TVP" not in texto and "fulgor" not in texto
    assert "Fator de volume < 1" in texto


def test_alerta_temperatura_alta():
    saida = rodar({"Tarm": 55})
    assert any(a["nivel"] == "danger" and "Anexo D.9" in a["mensagem"] for a in saida["alertas"])


def test_passos_tem_referencia_e_substituicao_pt_br():
    passos = rodar()["passos"]
    vit = next(p for p in passos if p["titulo"] == "Inspiração térmica")
    assert vit["substituicao"] == "VIT = 6,5 × 847,2^0,7 × 1,00"
    assert vit["referencia"] == "Eq. 9, §3.3.2.3.3"
    assert all(p["grupo"] and p["referencia"] for p in passos)


def test_cenarios_marcados():
    checklist = [{"item": "3.2.5.3", "resposta": "S", "observacao": "Sem blanketing"}]
    r = rodar(checklist=checklist)["resultados"]
    assert r["cenarios"] == [
        {
            "item": "3.2.5.3",
            "descricao": "Falha de gás de blanketing/purga",
            "observacao": "Sem blanketing",
        }
    ]


def test_checklist_completado_e_ordenado():
    e = Entradas.model_validate({"checklist": [{"item": "3.2.2", "resposta": "N"}]})
    assert [i.item for i in e.checklist] == [c for c, _ in t.CHECKLIST]
    assert e.checklist[-1].resposta == "N"
    with pytest.raises(ValidationError):
        Entradas.model_validate({"checklist": [{"item": "9.9.9"}]})


@pytest.mark.parametrize(
    "entradas",
    [{"H": 0}, {"D": -1}, {"lat": 91}, {"Vpf": -5}, {"fv": 1.5}, {"F": "inexistente"}],
)
def test_validacao_rejeita(entradas):
    with pytest.raises(ValidationError):
        Entradas.model_validate({"entradas": entradas})


def test_limite_de_dispositivos():
    with pytest.raises(ValidationError):
        Entradas.model_validate({"dispositivos": [{"tag": f"D{i}"} for i in range(11)]})


def test_calcular_nunca_lanca(monkeypatch):
    def quebrar(*_):
        raise ZeroDivisionError("divisão por zero")

    monkeypatch.setattr(calc, "geometria", quebrar)
    saida = calc.calcular(Entradas())
    assert saida["resultados"] == {} and saida["alertas"][0]["nivel"] == "erro"
