"""Fatores de conversão para a unidade de referência de cada grandeza.

Fonte: NIST SP 811 (2008), Apêndice B — "Guide for the Use of the International System of Units".
Referências: pressão em Pa; vazão volumétrica em m³/h.
Temperatura: conversão afim (ver calc.py).
"""

G_N = 9.80665  # aceleração da gravidade padrão, m/s² (NIST SP 811, B.8)
BARRIL_M3 = 0.158987294928  # 1 barril de petróleo (42 US gal) em m³ (NIST SP 811, B.8)
GALAO_US_M3 = 0.003785411784  # 1 US gallon em m³ (NIST SP 811, B.8)

FATORES: dict[str, dict[str, float]] = {
    # Unidade → quantos Pa vale 1 unidade.
    "pressao": {
        "Pa": 1.0,
        "kPa": 1.0e3,
        "MPa": 1.0e6,
        "bar": 1.0e5,  # 1 bar = 10⁵ Pa (definição)
        "psi": 6894.757293168,  # 1 lbf/in² (NIST SP 811, B.8)
        "kgf/cm²": G_N * 1.0e4,  # 1 kgf/cm² = 98 066,5 Pa
        "mmH₂O": G_N,  # 1 mmH₂O (convencional, 4 °C) = 9,806 65 Pa
        "mmHg": 133.322387415,  # 1 mmHg (convencional) (NIST SP 811, B.8)
        "atm": 101325.0,  # atmosfera padrão (definição)
    },
    # Unidade → quantos m³/h vale 1 unidade.
    "vazao": {
        "m³/h": 1.0,
        "m³/d": 1.0 / 24.0,
        "L/s": 3.6,  # 1 L/s = 10⁻³ m³ × 3600 s/h
        "bbl/d": BARRIL_M3 / 24.0,
        "gpm": GALAO_US_M3 * 60.0,  # US gal/min
    },
    # Temperatura: os fatores não se aplicam (conversão afim); listadas para validação.
    "temperatura": {"°C": 1.0, "K": 1.0, "°F": 1.0},
}

ROTULOS_GRANDEZA = {
    "pressao": "Pressão",
    "temperatura": "Temperatura",
    "vazao": "Vazão volumétrica",
}

ZERO_ABSOLUTO_K = 0.0
KELVIN_0C = 273.15  # 0 °C em K (definição do SI)
