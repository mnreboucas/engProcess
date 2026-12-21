"""Entradas da ferramenta API 2000 (Pydantic v2).

Estrutura gravada em `Revisao.entradas` (Seção 14.11):
`{identificacao, entradas, dispositivos, checklist, premissas}`. A versão do cálculo fica na
coluna `Revisao.versao_calculo` (D12).
"""

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.ferramentas.api2000.tabelas import (
    BASES_CURVA,
    CHECKLIST,
    MAX_DISPOSITIVOS,
    PATM_PADRAO_KPA,
    PREMISSAS_PADRAO,
    TABELA_9,
    TIN_PADRAO_C,
    TIPOS_DISPOSITIVO,
)

SimNao = Literal["S", "N"]
OpcaoF = Literal[tuple(TABELA_9)]  # type: ignore[valid-type]
TipoDispositivo = Literal[tuple(TIPOS_DISPOSITIVO)]  # type: ignore[valid-type]
BaseCurva = Literal[tuple(BASES_CURVA)]  # type: ignore[valid-type]
CODIGOS_CHECKLIST = tuple(codigo for codigo, _ in CHECKLIST)


class Modelo(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


# --------------------------------------------------------------------------- identificação


class Identificacao(Modelo):
    estacao: str = Field("", max_length=60)
    tag: str = Field("", max_length=40)
    descricao: str = Field("", max_length=200)
    responsavel: str = Field("", max_length=120)
    data: str = Field("", max_length=20)
    observacoes: str = Field("", max_length=4000)


# --------------------------------------------------------------------------- tanque e processo


class DadosTanque(Modelo):
    H: float = Field(9600, gt=0)
    D: float = Field(10600, gt=0)
    fv: float = Field(1.0, gt=0, le=1)
    lat: float = Field(10.65, ge=0, le=90)
    Ri: float = Field(1.0, gt=0, le=1)
    elev: float = Field(0, ge=0)
    Vpf: float = Field(120, ge=0)
    Vpe: float = Field(120, ge=0)
    TVP: float | None = Field(None, ge=0)
    Tarm: float = Field(35, gt=-273.15)
    hexLike: SimNao = "N"
    FP: float | None = None
    Pproj: float | None = Field(None, gt=0)
    Vproj: float = Field(0.25, ge=0)
    tTeto: float = Field(4.76, gt=0)
    frag: SimNao = "N"
    flashSN: SimNao = "S"
    Qflash: float = Field(0, ge=0)
    F: OpcaoF = "sem_isolamento"
    Tbolha: float | None = Field(None, gt=-273.15)
    L: float = Field(334900, gt=0)
    M: float = Field(86.17, gt=0)


# --------------------------------------------------------------------------- dispositivos


class Dispositivo(Modelo):
    tag: str = Field(..., min_length=1, max_length=40)
    tipo: TipoDispositivo = "pv"
    fabricante: str = Field("", max_length=120)
    dn: float | None = Field(None, gt=0)
    set_pressao: float | None = Field(None, ge=0)
    p_alivio: float | None = Field(None, ge=0)
    cap_pressao: float | None = Field(None, ge=0)
    set_vacuo: float | None = Field(None, ge=0)
    v_alivio: float | None = Field(None, ge=0)
    cap_vacuo: float | None = Field(None, ge=0)
    corta_chamas: SimNao = "N"
    base_curva: BaseCurva = "nm3h"
    # Estimativa sem curva do fabricante (Seção 14.4.3, Eq. 25) — opcional.
    amin: float | None = Field(None, gt=0)
    k: float | None = Field(None, gt=0, le=1)
    p_alivio_est: float | None = Field(None, gt=0)
    patm: float = Field(PATM_PADRAO_KPA, gt=0)
    tin: float = Field(TIN_PADRAO_C, gt=-273.15)

    @field_validator("patm", "tin", mode="before")
    @classmethod
    def _vazio_usa_padrao(cls, valor, info):
        """Campo apagado na tela volta ao padrão (101,325 kPa; 30 °C)."""
        if valor is None or valor == "":
            return PATM_PADRAO_KPA if info.field_name == "patm" else TIN_PADRAO_C
        return valor


def dispositivo_padrao() -> dict:
    """Valores de uma linha nova de dispositivo (modelo da tela)."""
    return Dispositivo.model_construct(tag="").model_dump()


# --------------------------------------------------------------------------- checklist


class ItemChecklist(Modelo):
    item: str
    resposta: SimNao | None = None
    observacao: str = Field("", max_length=1000)

    @field_validator("item")
    @classmethod
    def _item_conhecido(cls, valor: str) -> str:
        if valor not in CODIGOS_CHECKLIST:
            raise ValueError(f"Item de checklist desconhecido: {valor}.")
        return valor


def checklist_padrao() -> list[ItemChecklist]:
    return [ItemChecklist(item=codigo) for codigo in CODIGOS_CHECKLIST]


# --------------------------------------------------------------------------- raiz


class Entradas(Modelo):
    identificacao: Identificacao = Field(default_factory=Identificacao)
    entradas: DadosTanque = Field(default_factory=DadosTanque)
    dispositivos: list[Dispositivo] = Field(default_factory=list, max_length=MAX_DISPOSITIVOS)
    checklist: list[ItemChecklist] = Field(default_factory=checklist_padrao)
    premissas: str = Field(PREMISSAS_PADRAO, max_length=20000)

    @field_validator("checklist")
    @classmethod
    def _checklist_completo(cls, itens: list[ItemChecklist]) -> list[ItemChecklist]:
        """Completa itens ausentes e mantém a ordem fixa da Seção 14.8."""
        por_codigo = {i.item: i for i in itens}
        return [por_codigo.get(c) or ItemChecklist(item=c) for c in CODIGOS_CHECKLIST]


# --------------------------------------------------------------------------- metadados dos campos


@dataclass(frozen=True)
class Campo:
    id: str
    rotulo: str
    unidade: str
    grupo: str
    ajuda: str
    referencia: str = ""
    tipo: str = "numero"  # numero | sn | select_f
    a_confirmar: bool = False  # padrão que precisa ser confirmado (Seção 14.10, item 4)


CAMPOS: tuple[Campo, ...] = (
    Campo(
        "H", "Altura do costado", "mm", "Geometria", "Altura total do costado.", "", "numero", True
    ),
    Campo("D", "Diâmetro", "mm", "Geometria", "Diâmetro nominal do tanque.", "", "numero", True),
    Campo(
        "fv",
        "Fator de volume",
        "–",
        "Geometria",
        "1,0 = tanque vazio (§3.3.2.3.1). Valor menor que 1 exige justificativa.",
        "§3.3.2.3.1",
    ),
    Campo(
        "elev",
        "Elevação do fundo acima do solo",
        "m",
        "Geometria",
        "Reduz a altura molhada: Hm = min(H; 9,14 − elev).",
        "Tabela 5, nota a",
    ),
    Campo(
        "Vpf",
        "Vazão máxima de enchimento",
        "m³/h",
        "Operação",
        "Soma simultânea de todas as fontes de enchimento. Entra na EXPIRAÇÃO.",
        "Eq. 1 / Eq. 3",
        "numero",
        True,
    ),
    Campo(
        "Vpe",
        "Vazão máxima de descarga",
        "m³/h",
        "Operação",
        "Vazão máxima de esvaziamento. Entra na INSPIRAÇÃO.",
        "Eq. 5",
        "numero",
        True,
    ),
    Campo(
        "Tarm",
        "Temperatura média de armazenamento",
        "°C",
        "Operação",
        "Confirmar no PI. Define a coluna da Tabela 2 (≥ 25 °C) e a aplicabilidade do Anexo A.",
        "Tabela 2; §A.1",
        "numero",
        True,
    ),
    Campo(
        "lat",
        "Latitude (módulo)",
        "°",
        "Operação",
        "Carmópolis: 10°38′52″ S → 10,65. Define Y (Tabela 1) e C (Tabela 2).",
        "Tabelas 1 e 2",
    ),
    Campo(
        "Ri",
        "Fator de redução por isolamento",
        "–",
        "Operação",
        "Campo manual (D11). Isolamento total, Eq. 11: Rin = 1 / (1 + h·lin/λin), com h = 4 W/m²K. "
        "Parcial, Eq. 12: Rinp = (Ainp/ATTS)·Rin + (1 − Ainp/ATTS). Eq. 13 (várias camadas) "
        "fica para versão futura.",
        "Eq. 11 e 12",
    ),
    Campo(
        "Pproj",
        "Pressão de projeto do tanque",
        "kPa(g)",
        "Projeto do tanque",
        "Vazio → usa o limite pelo peso do teto.",
        "§3.6.2.5",
    ),
    Campo(
        "Vproj",
        "Vácuo de projeto (positivo)",
        "kPa",
        "Projeto do tanque",
        "0,25 kPa é o usual da API 650 sem Anexo F – confirmar na folha de dados.",
        "API 650",
        "numero",
        True,
    ),
    Campo(
        "tTeto",
        "Espessura do teto (corroída)",
        "mm",
        "Projeto do tanque",
        "Usada na estimativa do limite de pressão pelo peso do teto (ρ·g·t).",
        "§3.6.2.5",
        "numero",
        True,
    ),
    Campo(
        "frag",
        "Junta teto-costado frágil?",
        "S/N",
        "Projeto do tanque",
        "Se sim, verificar os critérios da API 650 5.10.2.6.",
        "§3.3.3.2",
        "sn",
    ),
    Campo(
        "TVP",
        "Pressão de vapor verdadeira",
        "kPa",
        "Fluido",
        "Na temperatura de armazenamento. Vazio = desconhecida → volátil (fator 2,0).",
        "§3.3.2.2.1",
    ),
    Campo(
        "hexLike",
        "Pressão de vapor semelhante à do hexano?",
        "S/N",
        "Fluido",
        "Define a coluna da Tabela 2.",
        "Tabela 2",
        "sn",
    ),
    Campo(
        "FP",
        "Ponto de fulgor",
        "°C",
        "Fluido",
        "Vazio = desconhecido → < 37,8 °C (Anexo A col. 4) e corta-chamas obrigatório.",
        "Tabela A.3; §3.4.1.1",
    ),
    Campo(
        "flashSN",
        "Recebe óleo com gás em solução?",
        "S/N",
        "Fluido",
        "Se sim, informe a vazão de gás de flash.",
        "§3.3.2.2.1 c",
        "sn",
    ),
    Campo(
        "Qflash",
        "Vazão de gás de flash",
        "Nm³/h",
        "Fluido",
        "Estimativa de triagem: 1–5 Nm³ por m³ de óleo vindo de separador a 2–3 bar.",
        "§3.3.2.2.1 c",
    ),
    Campo(
        "F",
        "Fator ambiental",
        "–",
        "Fogo",
        "Tabela 9. Só um fator pode ser creditado.",
        "Tabela 9",
        "select_f",
    ),
    Campo(
        "Tbolha",
        "Ponto de bolha na pressão de alívio",
        "°C",
        "Fogo",
        "Vazio → 15,6 °C (base hexano, Tabela 5).",
        "Eq. 14; Tabela 5",
    ),
    Campo("L", "Calor latente", "J/kg", "Fogo", "Padrão: hexano.", "Tabela 5"),
    Campo("M", "Massa molecular do vapor", "kg/kmol", "Fogo", "Padrão: hexano.", "Tabela 5"),
)

GRUPOS = ("Geometria", "Operação", "Projeto do tanque", "Fluido", "Fogo")
PADROES = DadosTanque().model_dump()
