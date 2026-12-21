"""API Std 2000, 7ª ed. — vazões de respiro e avaliação de dispositivos (Seção 14.5).

Funções puras: sem banco, sem request, sem data/hora. `calcular()` nunca lança exceção (D9).
Mudou o cálculo? Incremente VERSAO_CALCULO e atualize tests/test_calc.py.
"""

import math
from collections.abc import Sequence

from app.core.units import formatar_numero
from app.ferramentas.api2000 import tabelas as t
from app.ferramentas.api2000.schema import DadosTanque, Dispositivo, Entradas

VERSAO_CALCULO = "1.0.0"

NIVEL_STATUS = {
    "ATENDE": "success",
    "NÃO ATENDE": "danger",
    "PENDENTE": "warning",
    "OK": "success",
    "FALTANDO": "danger",
    "NÃO EXIGIDO": "secondary",
}


# --------------------------------------------------------------------------- utilitários


def _n(valor: float, casas: int = 2) -> str:
    """Número pt-BR para substituições (`847,17`)."""
    return formatar_numero(valor, casas)


def interpolar(tabela: Sequence[tuple], x: float, coluna: int = 1) -> float:
    """Interpolação linear em `tabela` (x crescente). Abaixo do 1º ponto: proporcional à
    origem (Tabela A.3: 0,169 Nm³/h por m³). Acima do último: valor do último ponto."""
    x0, y0 = tabela[0][0], tabela[0][coluna]
    if x <= x0:
        return y0 * x / x0
    for anterior, seguinte in zip(tabela, tabela[1:], strict=False):
        xa, ya = anterior[0], anterior[coluna]
        xb, yb = seguinte[0], seguinte[coluna]
        if x <= xb:
            return ya + (yb - ya) * (x - xa) / (xb - xa)
    return tabela[-1][coluna]


def _passo(grupo, titulo, equacao, substituicao, resultado, unidade, referencia):
    return {
        "grupo": grupo,
        "titulo": titulo,
        "equacao": equacao,
        "substituicao": substituicao,
        "resultado": resultado,
        "unidade": unidade,
        "referencia": referencia,
    }


def _lista(itens: list[str]) -> str:
    """`a, b e c`."""
    if len(itens) <= 1:
        return "".join(itens)
    return ", ".join(itens[:-1]) + " e " + itens[-1]


def _alerta(nivel: str, mensagem: str, referencia: str | None = None) -> dict:
    return {"nivel": nivel, "mensagem": mensagem, "referencia": referencia}


# --------------------------------------------------------------------------- etapas do cálculo


def geometria(d: DadosTanque) -> dict:
    """§14.5.1: altura molhada, área molhada, volume e classificação do líquido."""
    H_m, D_m = d.H / 1000, d.D / 1000
    Hm = max(0.0, min(H_m, t.ALTURA_MAX_MOLHADA_M - d.elev))
    ATWS = math.pi * D_m * Hm
    Vtk = d.fv * H_m * math.pi / 4 * D_m**2
    volatil = d.TVP is None or d.TVP > t.TVP_LIMITE_VOLATIL_KPA
    fator_ench = t.FATOR_ENCHIMENTO_VOLATIL if volatil else t.FATOR_ENCHIMENTO_NAO_VOLATIL
    return {"Hm": Hm, "ATWS": ATWS, "Vtk": Vtk, "volatil": volatil, "fator_ench": fator_ench}


def fatores_y_c(d: DadosTanque) -> tuple[float, float]:
    """§14.5.2: Y (Tabela 1) e C (Tabela 2)."""
    linha = t.faixa_latitude(d.lat)
    hexano = d.hexLike == "S"
    t_alta = d.Tarm >= t.TEMP_REFERENCIA_TABELA_2_C
    return t.TABELA_1_Y[linha], t.TABELA_2_C[(hexano, t_alta)][linha]


def calor_fogo(atws: float, Pproj: float | None) -> tuple[float, str]:
    """Tabela 3: calor absorvido Q (W) e a faixa usada."""
    lim1, lim2, lim3 = t.TABELA_3_LIMITES_M2
    if atws < lim1:
        faixa = "ate_18_6"
    elif atws < lim2:
        faixa = "ate_93"
    elif atws < lim3:
        faixa = "ate_260"
    elif Pproj is not None and Pproj > t.PPROJ_LIMITE_FOGO_KPA:
        faixa = "acima_260_p_alta"
    else:
        return t.TABELA_3_Q_FIXO_W, "acima_260_p_baixa"
    a, n = t.TABELA_3[faixa]
    return a * atws**n, faixa


def vazao_tabela7(atws: float, Pproj: float | None, F: float) -> tuple[float, str]:
    """Verificação cruzada pela Tabela 7 / Eq. 16 (base hexano) × F."""
    if atws < t.ATWS_LIMITE_TABELA_7_M2:
        return interpolar(t.TABELA_7, atws) * F, "Tabela 7 (interpolada) × F"
    if Pproj is not None and Pproj > t.PPROJ_LIMITE_FOGO_KPA:
        return t.CONSTANTE_EQ16 * F * atws**t.EXPOENTE_EQ16, "Eq. 16"
    return t.Q_TABELA7_ACIMA_260 * F, "Tabela 7 (ATWS ≥ 260 m²) × F"


def estimativa_eq25(
    amin_cm2: float, k: float, p_alivio_mbar: float, patm: float, tin: float
) -> float:
    """§14.5.6, Eq. 25 para ar (k = 1,4; M = 28,96; Z = 1): q_est = 0,95 · K · q_th (Nm³/h)."""
    ka, M, Z = t.EQ25_K_AR, t.EQ25_M_AR, t.EQ25_Z
    pi = patm + p_alivio_mbar / t.MBAR_POR_KPA
    r = patm / pi
    termo = (
        1
        / (M * Z * (tin + t.KELVIN_0C))
        * (2 * ka / (ka - 1))
        * (r ** (2 / ka) - r ** ((ka + 1) / ka))
    )
    q_th = t.EQ25_CONSTANTE * pi * amin_cm2 * math.sqrt(max(termo, 0.0))
    return t.EQ25_COEF_DESCARGA * k * q_th


def status_dispositivo(disp: Dispositivo, P_lim: float, V_lim: float) -> tuple[str, str]:
    """§14.7.1: primeira condição verdadeira (pressões em mbar)."""

    def maior(a, b):
        return a is not None and b is not None and a > b

    def maior_igual(a, b):
        return a is not None and b is not None and a >= b

    if maior(disp.p_alivio, P_lim):
        return "Pressão de alívio > projeto", "danger"
    if maior(disp.v_alivio, V_lim):
        return "Vácuo de alívio > projeto", "danger"
    if maior_igual(disp.set_pressao, P_lim):
        return "Set ≥ projeto: reduzir set", "danger"
    if maior_igual(disp.set_vacuo, V_lim):
        return "Set vácuo ≥ projeto", "danger"
    if maior(disp.set_pressao, disp.p_alivio):
        return "Set > alívio: revisar", "warning"
    return "OK", "success"


def _verificacao(item, criterio, capacidade, requerido, sem_dispositivos):
    if sem_dispositivos:
        return {
            "item": item,
            "criterio": "Nenhum dispositivo cadastrado",
            "status": "PENDENTE",
            "nivel": "warning",
            "percentual": None,
            "capacidade": capacidade,
            "requerido": requerido,
        }
    percentual = capacidade / requerido * 100 if requerido > 0 else None
    atende = capacidade >= requerido
    status = "ATENDE" if atende else "NÃO ATENDE"
    return {
        "item": item,
        "criterio": criterio,
        "status": status,
        "nivel": NIVEL_STATUS[status],
        "percentual": percentual,
        "capacidade": capacidade,
        "requerido": requerido,
    }


# --------------------------------------------------------------------------- cálculo principal


def _calcular(e: Entradas) -> dict:
    d = e.entradas
    passos: list[dict] = []
    alertas: list[dict] = []
    r: dict = {}

    # ---------------------------------------------------------------- geometria (14.5.1)
    g = geometria(d)
    r.update(g)
    Hm, ATWS, Vtk = g["Hm"], g["ATWS"], g["Vtk"]
    passos += [
        _passo(
            "Geometria",
            "Altura molhada",
            "Hm = máx(0; mín(H/1000; 9,14 − elev))",
            f"Hm = máx(0; mín({_n(d.H / 1000, 2)}; 9,14 − {_n(d.elev)}))",
            Hm,
            "m",
            "Tabela 5, nota a",
        ),
        _passo(
            "Geometria",
            "Área molhada",
            "ATWS = π · D · Hm",
            f"ATWS = π × {_n(d.D / 1000, 2)} × {_n(Hm, 3)}",
            ATWS,
            "m²",
            "Tabela 5, nota a",
        ),
        _passo(
            "Geometria",
            "Volume do tanque",
            "Vtk = fv · H · π/4 · D²",
            f"Vtk = {_n(d.fv)} × {_n(d.H / 1000, 2)} × π/4 × {_n(d.D / 1000, 2)}²",
            Vtk,
            "m³",
            "§3.3.2.3.1",
        ),
        _passo(
            "Geometria",
            "Classificação do líquido",
            "volátil = (TVP desconhecida) ou (TVP > 5,0 kPa); fator = 2,0 (volátil) ou 1,0",
            "TVP não informada" if d.TVP is None else f"TVP = {_n(d.TVP)} kPa",
            "volátil (fator 2,0)" if g["volatil"] else "não volátil (fator 1,0)",
            "",
            "§3.3.2.2.1; Eq. 1 / Eq. 3",
        ),
    ]

    # ---------------------------------------------------------------- Y e C (14.5.2)
    Y, C = fatores_y_c(d)
    r.update(Y=Y, C=C)
    coluna_c = (
        f"{'hexano' if d.hexLike == 'S' else 'maior/desconhecido'}, "
        f"{'≥' if d.Tarm >= t.TEMP_REFERENCIA_TABELA_2_C else '<'} 25 °C"
    )
    passos += [
        _passo(
            "Fatores Y e C",
            "Fator Y",
            "Y = f(latitude)",
            f"latitude = {_n(d.lat)}°",
            Y,
            "",
            "Tabela 1",
        ),
        _passo(
            "Fatores Y e C",
            "Fator C",
            "C = f(latitude; pressão de vapor; Tarm)",
            f"latitude = {_n(d.lat)}°; {coluna_c}",
            C,
            "",
            "Tabela 2",
        ),
    ]

    # ---------------------------------------------------------------- método geral (14.5.3)
    VOT = Y * Vtk**t.EXPOENTE_VOT * d.Ri
    VIT = C * Vtk**t.EXPOENTE_VIT * d.Ri
    Vop = g["fator_ench"] * d.Vpf
    Vip = d.Vpe
    insp_geral = VIT + Vip
    exp_geral = VOT + Vop + d.Qflash
    r.update(VOT=VOT, VIT=VIT, Vop=Vop, Vip=Vip, insp_geral=insp_geral, exp_geral=exp_geral)
    passos += [
        _passo(
            "Respiração térmica",
            "Expiração térmica",
            "VOT = Y · Vtk^0,9 · Ri",
            f"VOT = {_n(Y)} × {_n(Vtk, 1)}^0,9 × {_n(d.Ri)}",
            VOT,
            "Nm³/h",
            "Eq. 7, §3.3.2.3.2",
        ),
        _passo(
            "Respiração térmica",
            "Inspiração térmica",
            "VIT = C · Vtk^0,7 · Ri",
            f"VIT = {_n(C, 1)} × {_n(Vtk, 1)}^0,7 × {_n(d.Ri)}",
            VIT,
            "Nm³/h",
            "Eq. 9, §3.3.2.3.3",
        ),
        _passo(
            "Movimentação de líquido",
            "Expiração por enchimento",
            "Vop = fator · Vpf",
            f"Vop = {_n(g['fator_ench'], 1)} × {_n(d.Vpf, 1)}",
            Vop,
            "Nm³/h",
            "Eq. 3" if g["volatil"] else "Eq. 1",
        ),
        _passo(
            "Movimentação de líquido",
            "Inspiração por esvaziamento",
            "Vip = Vpe",
            f"Vip = {_n(d.Vpe, 1)}",
            Vip,
            "Nm³/h",
            "Eq. 5",
        ),
        _passo(
            "Gás de flash",
            "Vazão de gás de flash",
            "Qflash (informado)",
            f"Qflash = {_n(d.Qflash, 1)}",
            d.Qflash,
            "Nm³/h",
            "§3.3.2.2.1 c",
        ),
        _passo(
            "Método geral",
            "Inspiração – método geral",
            "Insp = VIT + Vip",
            f"Insp = {_n(VIT, 1)} + {_n(Vip, 1)}",
            insp_geral,
            "Nm³/h",
            "§3.3.2",
        ),
        _passo(
            "Método geral",
            "Expiração – método geral",
            "Exp = VOT + Vop + Qflash",
            f"Exp = {_n(VOT, 1)} + {_n(Vop, 1)} + {_n(d.Qflash, 1)}",
            exp_geral,
            "Nm³/h",
            "§3.3.2",
        ),
    ]

    # ---------------------------------------------------------------- Anexo A (14.5.4)
    motivos_na = []
    if Vtk >= t.ANEXO_A_VOLUME_MAX_M3:
        motivos_na.append("volume ≥ 30.000 m³")
    if d.Tarm > t.ANEXO_A_TEMP_MAX_C:
        motivos_na.append("Tarm > 48,9 °C")
    if d.Ri != 1:
        motivos_na.append("tanque isolado (Ri ≠ 1)")
    aplicavel = not motivos_na
    fp_baixo = d.FP is None or d.FP < t.FP_LIMITE_ANEXO_A_C
    r.update(anexo_a_aplicavel=aplicavel, fp_baixo=fp_baixo)

    if aplicavel:
        col2 = interpolar(t.TABELA_A3, Vtk, 1)
        col_exp = interpolar(t.TABELA_A3, Vtk, 3 if fp_baixo else 2)
        fator_a = t.ANEXO_A_FATOR_ENCH_FP_BAIXO if fp_baixo else t.ANEXO_A_FATOR_ENCH_FP_ALTO
        insp_a = t.ANEXO_A_FATOR_DESCARGA * d.Vpe + col2
        exp_a = fator_a * d.Vpf + col_exp + d.Qflash
        nome_col = "col.4 (FP < 37,8 °C)" if fp_baixo else "col.3 (FP ≥ 37,8 °C)"
        r.update(insp_anexo_a=insp_a, exp_anexo_a=exp_a, a3_col2=col2, a3_col_exp=col_exp)
        passos += [
            _passo(
                "Anexo A",
                "Inspiração – Anexo A",
                "Insp_A = 0,94 · Vpe + A.3 col.2(Vtk)",
                f"Insp_A = 0,94 × {_n(d.Vpe, 1)} + {_n(col2, 2)}",
                insp_a,
                "Nm³/h",
                "Anexo A, Tabela A.3 col.2",
            ),
            _passo(
                "Anexo A",
                "Expiração – Anexo A",
                f"Exp_A = {_n(fator_a)} · Vpf + A.3 {nome_col}(Vtk) + Qflash",
                f"Exp_A = {_n(fator_a)} × {_n(d.Vpf, 1)} + {_n(col_exp, 2)} + {_n(d.Qflash, 1)}",
                exp_a,
                "Nm³/h",
                f"Anexo A, Tabela A.3 {nome_col}",
            ),
        ]
        insp_proj, exp_proj = max(insp_geral, insp_a), max(exp_geral, exp_a)
    else:
        r.update(insp_anexo_a=None, exp_anexo_a=None)
        passos.append(
            _passo(
                "Anexo A",
                "Anexo A não aplicável",
                "Vtk < 30.000 m³ e Tarm ≤ 48,9 °C e Ri = 1",
                "; ".join(motivos_na),
                "usado apenas o método geral",
                "",
                "§A.1",
            )
        )
        alertas.append(
            _alerta(
                "info",
                f"Anexo A não aplicável ({'; '.join(motivos_na)}): usado apenas o método geral.",
                "§A.1",
            )
        )
        insp_proj, exp_proj = insp_geral, exp_geral
    r.update(insp_projeto=insp_proj, exp_projeto=exp_proj)
    passos += [
        _passo(
            "Valores de projeto",
            "Inspiração de projeto",
            "máx(geral; Anexo A)",
            f"máx({_n(insp_geral, 1)}; {_n(r['insp_anexo_a'], 1) if aplicavel else '—'})",
            insp_proj,
            "Nm³/h",
            "Critério conservador",
        ),
        _passo(
            "Valores de projeto",
            "Expiração de projeto",
            "máx(geral; Anexo A)",
            f"máx({_n(exp_geral, 1)}; {_n(r['exp_anexo_a'], 1) if aplicavel else '—'})",
            exp_proj,
            "Nm³/h",
            "Critério conservador",
        ),
    ]

    # ---------------------------------------------------------------- fogo (14.5.5)
    F = t.TABELA_9[d.F][1]
    Q, faixa = calor_fogo(ATWS, d.Pproj)
    Tbolha = t.TBOLHA_PADRAO_C if d.Tbolha is None else d.Tbolha
    T = Tbolha + t.KELVIN_0C
    q_fogo = t.CONSTANTE_EQ14 * Q * F / d.L * math.sqrt(T / d.M)
    q_tab7, origem_tab7 = vazao_tabela7(ATWS, d.Pproj, F)
    r.update(
        F=F,
        F_rotulo=t.TABELA_9[d.F][0],
        Q=Q,
        faixa_tabela3=faixa,
        T_bolha_K=T,
        q_fogo=q_fogo,
        q_tabela7=q_tab7,
    )
    equacao_q = {
        "ate_18_6": "Q = 63.150 · ATWS",
        "ate_93": "Q = 224.200 · ATWS^0,566",
        "ate_260": "Q = 630.400 · ATWS^0,338",
        "acima_260_p_alta": "Q = 43.200 · ATWS^0,82",
        "acima_260_p_baixa": "Q = 4.129.700 (ATWS ≥ 260 m² e P ≤ 7 kPa)",
    }[faixa]
    passos += [
        _passo(
            "Emergência por fogo",
            "Calor absorvido",
            equacao_q,
            f"ATWS = {_n(ATWS)} m²; Pproj = "
            f"{'não informada' if d.Pproj is None else _n(d.Pproj) + ' kPa'}",
            Q,
            "W",
            "Tabela 3",
        ),
        _passo(
            "Emergência por fogo",
            "Temperatura de bolha",
            "T = Tbolha + 273,15",
            f"T = {_n(Tbolha, 1)} + 273,15",
            T,
            "K",
            "Eq. 14; Tabela 5",
        ),
        _passo(
            "Emergência por fogo",
            "Vazão de emergência (projeto)",
            "q = 906,6 · Q · F / L · √(T / M)",
            f"q = 906,6 × {_n(Q, 0)} × {_n(F, 4)} / {_n(d.L, 0)} × √({_n(T, 2)} / {_n(d.M, 2)})",
            q_fogo,
            "Nm³/h",
            "Eq. 14, §3.3.3",
        ),
        _passo(
            "Emergência por fogo",
            "Verificação cruzada (base hexano)",
            origem_tab7,
            f"ATWS = {_n(ATWS)} m²; F = {_n(F, 4)}",
            q_tab7,
            "Nm³/h",
            "Tabela 7 / Eq. 16",
        ),
    ]

    # ---------------------------------------------------------------- limites (14.5.6)
    P_teto = t.RHO_ACO_KG_M3 * t.G_M_S2 * (d.tTeto / 1000) / 1000
    P_lim = (d.Pproj if d.Pproj is not None else P_teto) * t.MBAR_POR_KPA
    V_lim = d.Vproj * t.MBAR_POR_KPA
    r.update(
        P_teto_kpa=P_teto, P_teto_mbar=P_teto * t.MBAR_POR_KPA, P_lim_mbar=P_lim, V_lim_mbar=V_lim
    )
    passos += [
        _passo(
            "Limites do tanque",
            "Pressão equivalente ao peso do teto",
            "P_teto = ρ_aço · g · t / 1000",
            f"P_teto = 7850 × 9,81 × {_n(d.tTeto / 1000, 5)} / 1000",
            P_teto,
            "kPa",
            "§3.6.2.5 (estimativa ρ·g·t)",
        ),
        _passo(
            "Limites do tanque",
            "Limite de pressão",
            "P_lim = (Pproj ou P_teto) · 10",
            f"P_lim = {_n(d.Pproj if d.Pproj is not None else P_teto, 4)} × 10",
            P_lim,
            "mbar",
            "Pproj informado" if d.Pproj is not None else "Peso do teto",
        ),
        _passo(
            "Limites do tanque",
            "Limite de vácuo",
            "V_lim = Vproj · 10",
            f"V_lim = {_n(d.Vproj, 3)} × 10",
            V_lim,
            "mbar",
            "Folha de dados / API 650",
        ),
    ]

    # ---------------------------------------------------------------- dispositivos (14.7)
    linhas = []
    estimados = False
    for disp in e.dispositivos:
        fator = t.BASES_CURVA[disp.base_curva][1]
        cap_p = disp.cap_pressao * fator if disp.cap_pressao is not None else None
        cap_v = disp.cap_vacuo * fator if disp.cap_vacuo is not None else None
        q_est = None
        if disp.amin is not None and disp.k is not None:
            p_est = disp.p_alivio_est if disp.p_alivio_est is not None else disp.p_alivio
            if p_est is not None:
                q_est = estimativa_eq25(disp.amin, disp.k, p_est, disp.patm, disp.tin)
                estimados = True
                passos.append(
                    _passo(
                        "Dispositivos",
                        f"Estimativa Eq. 25 – {disp.tag}",
                        "q_est = 0,95 · K · 125,15 · pi · Amin · √(1/(M·Z·T) · 2k/(k−1) · "
                        "(r^(2/k) − r^((k+1)/k)))",
                        f"Amin = {_n(disp.amin, 1)} cm²; K = {_n(disp.k, 2)}; "
                        f"alívio = {_n(p_est, 2)} mbar; Tin = {_n(disp.tin, 1)} °C",
                        q_est,
                        "Nm³/h",
                        "Eq. 25 (ar: k = 1,4; M = 28,96; Z = 1)",
                    )
                )
                if cap_p is None and disp.tipo != "vacuo":
                    cap_p = q_est
                    alertas.append(
                        _alerta(
                            "warning",
                            f"{disp.tag}: capacidade de pressão estimada pela Eq. 25 "
                            f"({_n(q_est, 0)} Nm³/h), só para triagem. "
                            "Obter a curva do fabricante.",
                            "Eq. 25",
                        )
                    )
        status, nivel = status_dispositivo(disp, P_lim, V_lim)
        linhas.append(
            {
                "tag": disp.tag,
                "tipo": disp.tipo,
                "tipo_rotulo": t.TIPOS_DISPOSITIVO[disp.tipo],
                "cap_pressao_nm3h": cap_p,
                "cap_vacuo_nm3h": cap_v,
                "q_est": q_est,
                "status": status,
                "nivel": nivel,
            }
        )
    r["dispositivos"] = linhas
    if estimados:
        alertas.append(_alerta("info", t.AVISO_EQ25, "Eq. 25"))

    def soma(campo, excluir):
        return sum(linha[campo] or 0.0 for linha in linhas if linha["tipo"] not in excluir)

    cap_p_normal = soma("cap_pressao_nm3h", ("emergencia", "vacuo"))
    cap_v = soma("cap_vacuo_nm3h", ("emergencia", "pressao"))
    cap_p_fogo = soma("cap_pressao_nm3h", ("vacuo",))  # §3.3.3.3.5: PV normal conta no fogo
    r.update(cap_p_normal=cap_p_normal, cap_v=cap_v, cap_p_fogo=cap_p_fogo)

    sem_disp = not linhas
    verificacoes = [
        _verificacao(
            "Pressão normal",
            "Cap. pressão normal ≥ expiração de projeto",
            cap_p_normal,
            exp_proj,
            sem_disp,
        ),
        _verificacao("Vácuo", "Cap. vácuo ≥ inspiração de projeto", cap_v, insp_proj, sem_disp),
    ]
    if d.frag == "S":
        verificacoes.append(
            {
                "item": "Emergência (fogo)",
                "criterio": "Teto frágil: verificar API 650 5.10.2.6; se atendidos, emergência "
                "adicional não obrigatória (§3.3.3.2)",
                "status": "PENDENTE",
                "nivel": "warning",
                "percentual": None,
                "capacidade": cap_p_fogo,
                "requerido": q_fogo,
            }
        )
    else:
        verificacoes.append(
            _verificacao(
                "Emergência (fogo)",
                "Cap. pressão total ≥ vazão de emergência (Eq. 14)",
                cap_p_fogo,
                q_fogo,
                sem_disp,
            )
        )

    # Corta-chamas (§3.4.1.1).
    exigido = d.FP is None or d.FP < t.FP_LIMITE_CORTA_CHAMAS_C or d.Tarm >= d.FP
    r["corta_chamas_exigido"] = exigido
    normais = [x for x in e.dispositivos if x.tipo != "emergencia"]
    if not exigido:
        cc_status, cc_criterio = "NÃO EXIGIDO", "FP ≥ 60 °C e Tarm < FP"
    elif not normais:
        cc_status, cc_criterio = "PENDENTE", "Exigido; nenhum dispositivo de respiro normal"
    else:
        faltando = [x.tag for x in normais if x.corta_chamas != "S"]
        cc_status = "FALTANDO" if faltando else "OK"
        cc_criterio = (
            f"Exigido; sem corta-chamas: {', '.join(faltando)}"
            if faltando
            else "Exigido; todos os dispositivos de respiro normal têm corta-chamas"
        )
    verificacoes.append(
        {
            "item": "Corta-chamas",
            "criterio": cc_criterio,
            "status": cc_status,
            "nivel": NIVEL_STATUS[cc_status],
            "percentual": None,
        }
    )

    # ---------------------------------------------------------------- alertas (14.6)
    if d.flashSN == "S" and d.Qflash == 0:
        alertas.append(
            _alerta(
                "warning",
                "Tanque recebe óleo com gás, mas a vazão de flash está zerada: expiração "
                "possivelmente subestimada.",
                "§3.3.2.2.1 c",
            )
        )
    if d.frag == "S" and d.D / 1000 < t.D_LIMITE_TETO_FRAGIL_M:
        alertas.append(
            _alerta(
                "warning",
                "Teto frágil com D < 15 m: verificar critérios da API 650 5.10.2.6 antes "
                "de dispensar a emergência. Se atendidos, emergência adicional não é obrigatória.",
                "§3.3.3.2; API 650 5.10.2.6",
            )
        )
    if d.Tarm > t.TEMP_LIMITE_AR_EQUIVALENTE_C:
        alertas.append(
            _alerta(
                "danger",
                "Acima de 49 °C: Anexo A não aplicável; converter para ar equivalente "
                "(Anexo D.9); revisar inspiração.",
                "Anexo D.9; §3.2.5.14",
            )
        )
    if d.TVP is None:
        alertas.append(
            _alerta(
                "info", "TVP não informada: classificado como volátil (fator 2,0).", "§3.3.2.2.1"
            )
        )
    if d.FP is None:
        alertas.append(
            _alerta(
                "info",
                "Ponto de fulgor desconhecido: corta-chamas considerado obrigatório.",
                "§3.4.1.1",
            )
        )
    if d.Pproj is None:
        alertas.append(
            _alerta(
                "info",
                "Pressão de projeto não informada: usando o limite pelo peso do teto.",
                "§3.6.2.5",
            )
        )
    if d.fv < 1:
        alertas.append(
            _alerta("warning", "Fator de volume < 1 subestima a respiração térmica.", "§3.3.2.3.1")
        )
    for linha in linhas:
        if linha["nivel"] != "success":
            alertas.append(
                _alerta(linha["nivel"], f"{linha['tag']}: {linha['status']}.", "§14.7.1")
            )

    # ---------------------------------------------------------------- conclusão
    capacidade = verificacoes[:3]
    nao_atende = [v for v in capacidade if v["status"] == "NÃO ATENDE"]
    pendentes = [v for v in verificacoes if v["status"] == "PENDENTE"]
    nomes = {"Pressão normal": "pressão", "Vácuo": "vácuo", "Emergência (fogo)": "emergência"}
    if sem_disp:
        conclusao = (
            "Nenhum dispositivo cadastrado: a avaliação dos dispositivos está pendente. "
            f"Vazões requeridas: inspiração {_n(insp_proj, 0)} Nm³/h, expiração "
            f"{_n(exp_proj, 0)} Nm³/h e emergência {_n(q_fogo, 0)} Nm³/h."
        )
    elif not nao_atende:
        conclusao = (
            "Os dispositivos instalados ATENDEM aos requisitos de "
            + _lista([nomes[v["item"]] for v in capacidade if v["status"] == "ATENDE"])
            + "."
        )
    else:
        partes = [
            f"{nomes[v['item']]} ({_n(v['percentual'], 0)}% do requerido)" for v in nao_atende
        ]
        conclusao = (
            "Os dispositivos instalados NÃO ATENDEM aos requisitos de " + _lista(partes) + "."
        )
        atendem = [nomes[v["item"]] for v in capacidade if v["status"] == "ATENDE"]
        if atendem:
            conclusao += " Atendem aos requisitos de " + _lista(atendem) + "."
    if pendentes and not sem_disp:
        conclusao += " Pendências: " + "; ".join(v["item"].lower() for v in pendentes) + "."
    if cc_status == "FALTANDO":
        conclusao += " Há dispositivos de respiro normal sem corta-chamas, que é exigido."
    if any(linha["nivel"] == "danger" for linha in linhas):
        conclusao += " Há dispositivos com pressão de ajuste ou de alívio acima do projeto."
    r["conclusao"] = conclusao
    recomendacoes = list(t.RECOMENDACOES) if nao_atende else []
    if cc_status == "FALTANDO":
        recomendacoes.append(
            "Instalar corta-chamas testado em conjunto com os dispositivos de "
            "respiro normal (§3.4.1.1)."
        )
    r["recomendacoes"] = recomendacoes
    r["cenarios"] = [
        {"item": i.item, "descricao": dict(t.CHECKLIST)[i.item], "observacao": i.observacao}
        for i in e.checklist
        if i.resposta == "S"
    ]

    return {"resultados": r, "passos": passos, "alertas": alertas, "verificacoes": verificacoes}


def calcular(entradas: Entradas) -> dict:
    """Ponto de entrada do contrato da Seção 5: nunca lança exceção (D9)."""
    try:
        return _calcular(entradas)
    except Exception as erro:  # noqa: BLE001
        return {
            "resultados": {},
            "passos": [],
            "alertas": [_alerta("erro", f"Erro no cálculo: {erro}")],
            "verificacoes": [],
        }
