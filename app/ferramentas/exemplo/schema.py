"""Entradas do conversor de unidades (Pydantic v2)."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, model_validator

from app.ferramentas.exemplo.tabelas import FATORES

Grandeza = Literal["pressao", "temperatura", "vazao"]


class Entradas(BaseModel):
    model_config = ConfigDict(extra="forbid")

    grandeza: Grandeza = "pressao"
    valor: float = 1.0
    de: str = "bar"
    para: str = "kPa"

    @model_validator(mode="after")
    def _unidades_da_grandeza(self) -> "Entradas":
        validas = FATORES[self.grandeza]
        for unidade in (self.de, self.para):
            if unidade not in validas:
                raise ValueError(
                    f"A unidade {unidade!r} não pertence à grandeza escolhida. "
                    f"Use uma de: {', '.join(validas)}."
                )
        return self
