"""Tradução dos erros de validação do Pydantic para o envelope da Seção 11.1."""

from pydantic import ValidationError

_MENSAGENS = {
    "missing": "Campo obrigatório.",
    "float_parsing": "Informe um número válido.",
    "float_type": "Informe um número válido.",
    "int_parsing": "Informe um número inteiro.",
    "int_type": "Informe um número inteiro.",
    "int_from_float": "Informe um número inteiro.",
    "bool_parsing": "Informe sim ou não.",
    "string_type": "Informe um texto.",
    "string_too_short": "Texto muito curto.",
    "string_too_long": "Texto muito longo (máximo de {max_length} caracteres).",
    "greater_than": "Deve ser maior que {gt}.",
    "greater_than_equal": "Deve ser maior ou igual a {ge}.",
    "less_than": "Deve ser menor que {lt}.",
    "less_than_equal": "Deve ser menor ou igual a {le}.",
    "literal_error": "Valor não permitido.",
    "enum": "Valor não permitido.",
    "too_long": "Itens demais (máximo de {max_length}).",
    "too_short": "Itens de menos (mínimo de {min_length}).",
    "list_type": "Informe uma lista.",
    "dict_type": "Formato inválido.",
    "model_type": "Formato inválido.",
    "extra_forbidden": "Campo não reconhecido.",
}


def _formatar_numero_ctx(valor):
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return str(valor).replace(".", ",")


def detalhes_validacao(erro: ValidationError) -> list[dict]:
    """`[{"campo": "dispositivos.0.pressao", "mensagem": "..."}]` em português."""
    detalhes = []
    for item in erro.errors(include_url=False):
        campo = ".".join(str(parte) for parte in item["loc"]) or "__raiz__"
        tipo = item["type"]
        ctx = {k: _formatar_numero_ctx(v) for k, v in (item.get("ctx") or {}).items()}
        if tipo in ("value_error", "assertion_error"):
            # Mensagens dos nossos validadores já estão em português.
            mensagem = str((item.get("ctx") or {}).get("error", item["msg"]))
        elif tipo in _MENSAGENS:
            try:
                mensagem = _MENSAGENS[tipo].format(**ctx)
            except KeyError:
                mensagem = _MENSAGENS[tipo]
        else:
            mensagem = item["msg"]
        detalhes.append({"campo": campo, "mensagem": mensagem})
    return detalhes


def resposta_validacao(erro: ValidationError) -> tuple[dict, int]:
    return {"erro": "validacao", "detalhes": detalhes_validacao(erro)}, 400
