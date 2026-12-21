# engProcess

Plataforma web de ferramentas de cálculo de engenharia para instalações de produção de petróleo
onshore: estudos com revisões, fluxo de emissão (rascunho → verificado → emitido) e memórias de
cálculo em PDF. A primeira ferramenta será o dimensionamento de válvulas PV pela API Std 2000.

> **Status:** Fase 1 (esqueleto) concluída. Ver [Fases](#fases-de-desenvolvimento).

## Requisitos

- Python 3.12 ou superior
- Nenhum acesso a CDN: Bootstrap 5.3 e Bootstrap Icons são servidos de `app/static/vendor/`

## Como rodar localmente

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
cp .env.example .env          # ajuste se necessário
flask db upgrade              # cria/atualiza o banco SQLite em instance/
flask criar-admin             # pede nome, e-mail e senha (mínimo de 10 caracteres)
flask run
```

Acesse <http://localhost:5000> e entre com o administrador criado.

O comando `flask` encontra a aplicação pelo arquivo `.flaskenv` (`FLASK_APP=wsgi`). A configuração
ativa vem de `APP_ENV` (`desenvolvimento`, `producao` ou `teste`). Em produção, `SECRET_KEY` é
obrigatória e os cookies são `Secure`.

### Comandos úteis

| Comando | O que faz |
|---|---|
| `flask criar-admin` | Cria um usuário com perfil `admin`. Aceita `--nome`, `--email`, `--matricula` e `--crea`; a senha é pedida no prompt |
| `flask db upgrade` | Aplica as migrações pendentes |
| `flask db migrate -m "descrição"` | Gera uma migração depois de alterar modelos |
| `GET /saude` | Verificação de saúde (pública), retorna `{"status": "ok", "banco": "ok"}` |

## Como testar

```bash
pytest --cov=app --cov-report=term-missing
ruff check . && ruff format --check .
```

Para rodar o ruff automaticamente a cada commit:

```bash
pre-commit install
```

## Estrutura

```
app/
├── __init__.py          # create_app(): extensões, blueprints, descoberta de ferramentas
├── config.py            # Config / DevConfig / ProdConfig / TestConfig
├── extensions.py        # db, migrate, login_manager, csrf, limiter
├── logging_config.py    # logging estruturado com request_id
├── core/                # núcleo comum (blueprint "core")
│   ├── models.py        # Usuario, Auditoria (demais entidades na Fase 2)
│   ├── auth.py          # login, logout, troca de senha, @perfil_requerido
│   ├── views.py         # painel, /saude
│   ├── registry.py      # contrato Ferramenta + descoberta automática
│   ├── units.py         # números e datas pt-BR
│   ├── errors.py        # páginas de erro e envelopes JSON
│   ├── cli.py           # flask criar-admin
│   └── templates/core/
├── ferramentas/         # uma pasta por ferramenta (ver abaixo)
└── static/              # vendor/ (Bootstrap), css/app.css, js/app.js
migrations/              # Alembic (Flask-Migrate)
tests/                   # testes do núcleo
```

## Segurança e autenticação

- Toda rota exige login, exceto `/login`, `/saude` e os arquivos estáticos. Isso vale também para
  as rotas de ferramentas futuras e para URLs inexistentes.
- Senhas com hash scrypt (werkzeug), com mínimo de 10 caracteres.
- Após 5 tentativas de login com falha, o IP fica bloqueado por 15 minutos (Flask-Limiter). Com
  vários workers do gunicorn, configure `RATELIMIT_STORAGE_URI` com um armazenamento compartilhado
  (ex.: Redis), senão cada worker conta as tentativas separadamente.
- A sessão expira após 8 horas de inatividade. Cookies são `HttpOnly` e `SameSite=Lax`, e também
  `Secure` em produção.
- CSRF em todos os formulários. Chamadas `fetch` enviam o header `X-CSRFToken`, lido da meta tag
  `csrf-token` (ver `EP.postJSON` em `app/static/js/app.js`).
- Perfis múltiplos por usuário (`perfis` é uma lista JSON), e `admin` tem todos. Para restringir
  uma view: `@perfil_requerido("aprovador")`.
- Login, falha de login, logout, troca de senha e criação de admin geram registro em `auditoria`.

## Logging

Cada linha segue o formato `timestamp | nível | logger | mensagem | request_id=… | extras`, por
exemplo:

```
2026-12-21T15:44:16+0000 | INFO | engprocess.http | requisição | request_id=9d9ade16… | caminho=/saude | duracao_ms=2 | metodo=GET | status=200
```

A saída vai para o stdout (o `journald` captura quando a app roda via systemd) e, se `LOG_FILE`
estiver definido, também para um arquivo com rotação. O `request_id` reaproveita o header
`X-Request-ID` do nginx, quando presente, e é devolvido na resposta. Chaves sensíveis passadas em
`extra=` (senha, token, csrf_token) são mascaradas.

## Como criar uma nova ferramenta

Crie um pacote em `app/ferramentas/<slug>/` cujo `__init__.py` exponha `FERRAMENTA`. A ferramenta é
descoberta e registrada automaticamente em `/ferramentas/<slug>/`, sem nenhuma alteração no núcleo:

```python
from flask import Blueprint, render_template
from pydantic import BaseModel

from app.core.registry import Ferramenta

bp = Blueprint("minha", __name__, template_folder="templates")


@bp.get("/")
def index():  # a sidebar e o painel apontam para "<blueprint>.index"
    return render_template("minha/form.html")


class Entradas(BaseModel):
    x: float


def calcular(entradas: Entradas) -> dict:
    """Função pura: sem banco, sem request, sem data/hora. Nunca lança exceção."""
    return {"resultados": {"y": 2 * entradas.x}, "passos": [], "alertas": [], "verificacoes": []}


FERRAMENTA = Ferramenta(
    slug="minha",
    nome="Minha ferramenta",
    categoria="Tanques",
    icone="calculator",
    descricao="O que ela calcula.",
    norma="Norma de referência",
    versao_calculo="1.0.0",
    blueprint=bp,
    schema_entradas=Entradas,
    calcular=calcular,
    template_pdf="minha/pdf.html",
)
```

O endpoint `POST /ferramentas/<slug>/calcular`, o serviço de PDF e a ferramenta de exemplo
(conversor de unidades) entram nas próximas fases.

## Deploy e restauração de backup

Serão documentados na Fase 6 (Oracle Cloud Free Tier: gunicorn + nginx + systemd, com backup e
restauração testados).

## Fases de desenvolvimento

| Fase | Entrega | Situação |
|---|---|---|
| 1 | Esqueleto: factory, config, banco, migrações, login, layout base, painel, `criar-admin`, logging | ✅ Concluída |
| 2 | Núcleo de estudos: estações, equipamentos, estudos, revisões, fluxo de status, auditoria | Pendente |
| 3 | Serviço de PDF base | Pendente |
| 4 | Ferramenta API 2000 | Pendente |
| 5 | Exportação JSON/Excel, importação CSV, busca, estudo de exemplo | Pendente |
| 6 | Deploy na Oracle Cloud | Pendente |
