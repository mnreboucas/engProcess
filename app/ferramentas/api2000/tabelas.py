"""Tabelas e constantes da API Std 2000, 7ª ed. (2014, reafirmada 2020).

Cada valor traz a tabela, equação ou seção de origem. Nada de número mágico em calc.py.
"""

# --------------------------------------------------------------------------- constantes gerais

ALTURA_MAX_MOLHADA_M = 9.14  # Tabela 5, nota a: área molhada limitada a 9,14 m (30 ft)
TVP_LIMITE_VOLATIL_KPA = 5.0  # §3.3.2.2.1: TVP > 5,0 kPa → líquido volátil
FATOR_ENCHIMENTO_VOLATIL = 2.0  # Eq. 3 (líquido volátil)
FATOR_ENCHIMENTO_NAO_VOLATIL = 1.0  # Eq. 1
EXPOENTE_VOT = 0.9  # Eq. 7
EXPOENTE_VIT = 0.7  # Eq. 9
TEMP_REFERENCIA_TABELA_2_C = 25.0  # Tabela 2: colunas "< 25 °C" e "≥ 25 °C"

# Anexo A (§A.1): aplicável só a tanques < 30.000 m³, T ≤ 48,9 °C e sem isolamento.
ANEXO_A_VOLUME_MAX_M3 = 30000.0
ANEXO_A_TEMP_MAX_C = 48.9
FP_LIMITE_ANEXO_A_C = 37.8  # Tabela A.3: colunas 3 (FP ≥ 37,8 °C) e 4 (FP < 37,8 °C)
ANEXO_A_FATOR_DESCARGA = 0.94  # Eq. A.1: inspiração por esvaziamento = 0,94 · Vpe
ANEXO_A_FATOR_ENCH_FP_BAIXO = 2.02  # Eq. A.3 (FP < 37,8 °C)
ANEXO_A_FATOR_ENCH_FP_ALTO = 1.01  # Eq. A.2 (FP ≥ 37,8 °C)

# Fogo (§3.3.3).
TBOLHA_PADRAO_C = 15.6  # Tabela 5: base hexano
CONSTANTE_EQ14 = 906.6  # Eq. 14 (SI): q = 906,6 · Q · F / L · √(T/M)
KELVIN_0C = 273.15  # 0 °C em K (definição do SI)
PPROJ_LIMITE_FOGO_KPA = 7.0  # Tabela 3: ATWS ≥ 260 m² e P > 7 kPa(g) muda a correlação
ATWS_LIMITE_TABELA_7_M2 = 260.0  # Tabela 7: limite superior
Q_TABELA7_ACIMA_260 = 19910.0  # Tabela 7: ATWS ≥ 260 m² e P ≤ 7 kPa(g)
CONSTANTE_EQ16 = 208.2  # Eq. 16: q = 208,2 · F · ATWS^0,82 (ATWS ≥ 260 m², P > 7 kPa(g))
EXPOENTE_EQ16 = 0.82

# Limites do tanque (§3.6.2.5, estimativa do peso do teto ρ·g·t).
RHO_ACO_KG_M3 = 7850.0  # massa específica do aço carbono
G_M_S2 = 9.81  # aceleração da gravidade
MBAR_POR_KPA = 10.0  # 1 kPa = 10 mbar (Seção 14.2)
MMH2O_POR_MBAR = 10.197  # 1 mbar ≈ 10,197 mmH₂O (Seção 14.2)

# Corta-chamas (§3.4.1.1): exigido se FP desconhecido, FP < 60 °C ou Tarm ≥ FP.
FP_LIMITE_CORTA_CHAMAS_C = 60.0

# Eq. 25 (ar): k = 1,4; M = 28,96 kg/kmol; Z = 1.
EQ25_CONSTANTE = 125.15  # Eq. 25 (SI): q em Nm³/h, p em kPa, A em cm², T em K
EQ25_K_AR = 1.4
EQ25_M_AR = 28.96
EQ25_Z = 1.0
EQ25_COEF_DESCARGA = 0.95  # q_est = 0,95 · K · q_th (Seção 14.5.6)
PATM_PADRAO_KPA = 101.325  # atmosfera padrão
TIN_PADRAO_C = 30.0  # temperatura de entrada do ar (Seção 14.4.3)

# Alertas (Seção 14.6).
D_LIMITE_TETO_FRAGIL_M = 15.0  # API 650 5.10.2.6: critérios de teto frágil (D ≥ 15 m)
TEMP_LIMITE_AR_EQUIVALENTE_C = 48.9  # Anexo D.9 / §3.2.5.14

# --------------------------------------------------------------------------- Tabelas 1 e 2


def faixa_latitude(lat: float) -> int:
    """Linha das Tabelas 1 e 2: 0 = < 42°, 1 = 42–58°, 2 = > 58°."""
    if lat < 42:
        return 0
    if lat <= 58:
        return 1
    return 2


TABELA_1_Y = (0.32, 0.25, 0.20)  # Tabela 1: fator Y por faixa de latitude

# Tabela 2: fator C por faixa de latitude × (hexano?, T ≥ 25 °C?).
TABELA_2_C = {
    # (hexano, t_alta): (< 42°, 42–58°, > 58°)
    (True, False): (4.0, 3.0, 2.5),
    (True, True): (6.5, 5.0, 4.0),
    (False, False): (6.5, 5.0, 4.0),
    (False, True): (6.5, 5.0, 4.0),
}

# --------------------------------------------------------------------------- Tabela A.3

# (capacidade m³, col.2 inspiração, col.3 expiração FP ≥ 37,8, col.4 expiração FP < 37,8)
TABELA_A3 = (
    (10, 1.69, 1.01, 1.69),
    (20, 3.38, 2.02, 3.38),
    (100, 16.9, 10.1, 16.9),
    (200, 33.8, 20.3, 33.8),
    (300, 50.4, 30.4, 50.4),
    (500, 84.5, 50.7, 84.5),
    (700, 118, 71.0, 118),
    (1000, 169, 101, 169),
    (1500, 254, 152, 254),
    (2000, 338, 203, 338),
    (3000, 507, 304, 507),
    (3180, 537, 322, 537),
    (4000, 647, 388, 647),
    (5000, 787, 472, 787),
    (6000, 896, 538, 896),
    (7000, 1003, 602, 1003),
    (8000, 1077, 646, 1077),
    (9000, 1136, 682, 1136),
    (10000, 1210, 726, 1210),
    (12000, 1345, 807, 1345),
    (14000, 1480, 888, 1480),
    (16000, 1615, 969, 1615),
    (18000, 1750, 1047, 1750),
    (20000, 1877, 1126, 1877),
    (25000, 2179, 1307, 2179),
    (30000, 2495, 1497, 2495),
)

# --------------------------------------------------------------------------- Tabela 3 (fogo)

# Q (W) = a · ATWS^n, por faixa de ATWS (m²).
TABELA_3 = {
    "ate_18_6": (63150.0, 1.0),  # ATWS < 18,6
    "ate_93": (224200.0, 0.566),  # 18,6 ≤ ATWS < 93
    "ate_260": (630400.0, 0.338),  # 93 ≤ ATWS < 260
    "acima_260_p_alta": (43200.0, 0.82),  # ATWS ≥ 260 e P > 7 kPa(g)
}
TABELA_3_Q_FIXO_W = 4129700.0  # ATWS ≥ 260 e P ≤ 7 kPa(g)
TABELA_3_LIMITES_M2 = (18.6, 93.0, 260.0)

# --------------------------------------------------------------------------- Tabela 7

# ATWS (m²) → vazão de emergência base hexano (Nm³/h), F = 1.
TABELA_7 = (
    (2, 608),
    (3, 913),
    (4, 1217),
    (5, 1521),
    (6, 1825),
    (7, 2130),
    (8, 2434),
    (9, 2738),
    (11, 3347),
    (13, 3955),
    (15, 4563),
    (17, 5172),
    (19, 5780),
    (22, 6217),
    (25, 6684),
    (30, 7411),
    (35, 8086),
    (40, 8721),
    (45, 9322),
    (50, 9895),
    (60, 10971),
    (70, 11971),
    (80, 12911),
    (90, 13801),
    (110, 15461),
    (130, 15751),
    (150, 16532),
    (175, 17416),
    (200, 18220),
    (230, 19102),
    (260, 19910),
)

# --------------------------------------------------------------------------- Tabela 9 (fator F)

# Só um fator pode ser creditado (Tabela 9, nota).
TABELA_9 = {
    "sem_isolamento": ("Tanque metálico sem isolamento", 1.0),
    "isolado_2_5": ("Isolado 2,5 cm", 0.3),
    "isolado_5_1": ("Isolado 5,1 cm", 0.15),
    "isolado_10_2": ("Isolado 10,2 cm", 0.075),
    "isolado_15_2": ("Isolado 15,2 cm", 0.05),
    "isolado_20_3": ("Isolado 20,3 cm", 0.0375),
    "isolado_25_4": ("Isolado 25,4 cm", 0.03),
    "isolado_30_5": ("Isolado 30,5 cm", 0.025),
    "aplicacao_agua": ("Aplicação de água (sem crédito)", 1.0),
    "despressurizacao": ("Despressurização/esvaziamento (sem crédito)", 1.0),
    "enterrado": ("Enterrado", 0.0),
    "coberto_terra": ("Coberto com terra acima do solo", 0.03),
    "contencao_remota": ("Contenção remota (nota f)", 0.5),
}

# --------------------------------------------------------------------------- dispositivos

TIPOS_DISPOSITIVO = {
    "pv": "PV (pressão/vácuo)",
    "pressao": "Só pressão",
    "vacuo": "Só vácuo",
    "emergencia": "Emergência (escotilha)",
    "respiro_aberto": "Respiro aberto",
}

# Conversão da capacidade para Nm³/h conforme a base da curva (Seção 14.4.2).
BASES_CURVA = {
    "nm3h": ("Nm³/h (0 °C)", 1.0),
    "protego": ("m³/h a 20 °C/1 bar (Protego)", 0.92),
    "scfh": ("SCFH (60 °F)", 0.0268),  # Eq. D.1 dá 0,02679 Nm³/h por SCFH
}

MAX_DISPOSITIVOS = 10

# --------------------------------------------------------------------------- checklist (§3.2.5)

CHECKLIST = (
    ("3.2.5.2", "Passagem de gás no fim da transferência (vapor breakthrough)"),
    ("3.2.5.3", "Falha de gás de blanketing/purga"),
    ("3.2.5.4", "Transferência anormal de calor"),
    ("3.2.5.6", "Falha da URV/tocha"),
    ("3.2.5.7", "Falha de utilidades"),
    ("3.2.5.8", "Mudança de temperatura da corrente de entrada"),
    ("3.2.5.10", "Transbordamento (PV não protege; ver API 2350)"),
    ("3.2.5.12", "Falha de válvula de controle (LV do separador falhando aberta)"),
    ("3.2.5.13", "Condensação de vapor (steam-out)"),
    ("3.2.5.14", "Tanque quente sem isolamento + chuva"),
    ("3.2.5.15", "Deflagração interna"),
    ("3.2.5.16", "Mistura de produtos mais voláteis"),
    ("3.2.2", "Líquido com gás em solução (flash)"),
)

# --------------------------------------------------------------------------- textos

PREMISSAS_PADRAO = """\
1. Grau API: 18–22 °API (ANP, Plano de Desenvolvimento de Carmópolis); 23,9 °API para a \
corrente "Sergipano Terra" (ANP 2026). Não entra nas equações de respiro.
2. Pressão de vapor e ponto de fulgor: sem dado público. Premissa conservadora: volátil e \
FP < 37,8 °C. Confirmar por ASTM D6377/D323 e D93/D56.
3. Óleo parafínico: provável aquecimento no tratamento; a temperatura real deve ser conferida \
no PI. Parafina e borra reduzem a capacidade do PV e do corta-chamas.
4. Gás de flash: triagem de 1–5 Nm³ por m³ de óleo vindo de separador a 2–3 bar (estimativa). \
Medir ou simular.
5. Fogo: base hexano (L = 334.900 J/kg; M = 86,17), conforme a Tabela 5 da API 2000. Tbolha \
não informado → 15,6 °C (base hexano, Tabela 5).
6. Limites do tanque API 650 sem Anexo F: pressão ≈ peso do teto (≈ 0,35–0,37 kPa para \
4,76 mm); vácuo usual de 0,25 kPa; a folha de dados do tanque prevalece.
7. Base das vazões: térmicas e de fogo em Nm³/h de ar (0 °C; 101,325 kPa); movimentação de \
líquido em m³/h reais, aceitos como Nm³/h de ar para T ≤ 49 °C (Tabela D.1)."""

OBJETIVO = (
    "Determinar as vazões requeridas de respiro normal (inspiração e expiração) e de "
    "emergência por fogo de um tanque atmosférico de petróleo, de teto fixo, conforme a "
    "API Std 2000, 7ª ed. (2014, reafirmada 2020), e avaliar os dispositivos de alívio de "
    "pressão e vácuo instalados frente a essas vazões e aos limites de projeto do tanque. "
    "Métodos: respiro normal pelo método geral (§3.3.2) verificado pelo Anexo A, adotando o "
    "maior valor; emergência pela Eq. 14 (§3.3.3) com verificação pela Tabela 7."
)

REFERENCIAS = (
    "API Std 2000, 7ª ed. (2014, reafirmada 2020) – Venting Atmospheric and Low-pressure "
    "Storage Tanks",
    "API Std 650 – Welded Tanks for Oil Storage",
    "ABNT NBR ISO 28300 – Indústrias do petróleo, petroquímica e de gás natural – Ventilação "
    "de tanques de armazenamento atmosféricos e de baixa pressão",
    "ABNT NBR 17505-2 – Armazenamento de líquidos inflamáveis e combustíveis",
    "Folha de dados do tanque",
    "Catálogos e curvas dos fabricantes dos dispositivos",
)

RECOMENDACOES = (
    "Reduzir o set dos dispositivos, respeitando os limites de projeto do tanque.",
    "Trocar por válvula com tecnologia de 10% de sobrepressão ou por válvula piloto.",
    "Acrescentar dispositivos de alívio.",
    "Verificar a limpeza da sede e do corta-chamas (parafina/borra).",
)

AVISO_CURVA = (
    "A capacidade deve ser lida na curva do fabricante na pressão de alívio informada, e essa "
    "pressão não pode passar da pressão de projeto. Não use a capacidade nominal de catálogo, "
    "que costuma ser dada a 100% de sobrepressão (≈ 2 kPa)."
)

AVISO_EQ25 = (
    "A Eq. 25 supõe disco totalmente aberto e superestima válvulas de contrapeso com pouca "
    "sobrepressão."
)
