# engProcess

Plataforma web de ferramentas de cálculo de engenharia para instalações de produção de petróleo
onshore: estudos com revisões, fluxo de emissão (rascunho → verificado → emitido) e memórias de
cálculo em PDF. A primeira ferramenta será o dimensionamento de válvulas PV pela API Std 2000.

> **Status:** Fases 1 a 3 (esqueleto, núcleo de estudos e serviço de PDF) concluídas. Ver [Fases](#fases-de-desenvolvimento).

## Requisitos

- Python 3.12 ou superior
- Bibliotecas de sistema do WeasyPrint (geração de PDF). No Ubuntu/Debian:

  ```bash
  sudo apt install libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0
  ```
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
│   ├── models.py        # Usuario, Estacao, Equipamento, Estudo, Revisao, Auditoria
│   ├── fluxo.py         # regras de negócio: numeração, edição e transições de status
│   ├── estudos.py       # lista, novo estudo, detalhe e ações do fluxo
│   ├── api.py           # POST /ferramentas/<slug>/calcular e gravação de entradas (JSON)
│   ├── admin.py         # usuários, estações e equipamentos
│   ├── validacao.py     # erros do Pydantic → mensagens em português
│   ├── auth.py          # login, logout, troca de senha, @perfil_requerido
│   ├── views.py         # painel, /saude
│   ├── registry.py      # contrato Ferramenta + descoberta automática
│   ├── units.py         # números e datas pt-BR
│   ├── errors.py        # páginas de erro e envelopes JSON
│   ├── cli.py           # flask criar-admin
│   └── templates/core/
├── ferramentas/         # uma pasta por ferramenta (ver abaixo)
│   └── exemplo/         # ferramenta mínima de demonstração: conversor de unidades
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

## Estudos e fluxo de revisão

Cada estudo recebe um número `MC-<FERRAMENTA>-<ANO>-<SEQ>` (ex.: `MC-EXEMPLO-2026-0001`), com
sequência por ferramenta e ano, e começa com a revisão 0 em rascunho.

```
rascunho ──enviar──▶ em_verificacao ──verificar──▶ verificado ──aprovar/emitir──▶ emitido
   ▲                      │
   └────── devolvido ◀────┘ devolver (comentário obrigatório)
```

| Ação | De → para | Quem pode |
|---|---|---|
| Editar entradas, excluir rascunho | `rascunho` / `devolvido` | Autor da revisão (ou admin) |
| Enviar | `rascunho` / `devolvido` → `em_verificacao` | Autor (`engenheiro`) |
| Verificar / devolver | `em_verificacao` → `verificado` / `devolvido` | `verificador`, que não pode ser o autor |
| Aprovar e emitir | `verificado` → `emitido` | `aprovador` |
| Nova revisão | a partir da última `emitido` | `engenheiro` |

- **Revisão emitida é imutável:** a emissão grava o hash SHA-256 das entradas mais a versão do
  cálculo. Depois disso, qualquer alteração ou exclusão é recusada também no nível do banco (evento
  do SQLAlchemy), não só nas telas. Para mudar algo, crie uma nova revisão: ela copia as entradas.
- **Segregação de funções:** quem elaborou a revisão não pode verificá-la nem devolvê-la, mesmo
  tendo também o perfil `verificador`. Para desligar, use `EXIGIR_SEGREGACAO=0`.
- **Rascunho com versão de cálculo desatualizada:** mostra um aviso com o botão "Recalcular com a
  versão atual" e não pode ser enviado antes de recalcular.
- **Leitores** só veem estudos com revisão emitida, e só essas revisões.
- **Auditoria:** cada ação do fluxo e da administração gera um registro, exibido no histórico do
  estudo.

## Memória de cálculo em PDF

O serviço `app/core/pdf.py` gera o PDF com WeasyPrint a partir do template da ferramenta (que
estende `core/pdf_base.html`) e de `static/css/pdf.css`. Usa a fonte DejaVu Sans, servida
localmente.

- **Formato:** A4 retrato. O cabeçalho em todas as páginas traz logotipo, título, número do
  estudo, estação, tag e revisão. O rodapé traz data, status, versão do cálculo, código de
  verificação (12 primeiros caracteres do hash) e "Página X de Y".
- **Capa:** dados do estudo, quadro de revisões (as emitidas anteriores mais a atual) e assinaturas
  (nome, CREA ou matrícula e data de cada etapa).
- **Cálculo:** entradas e resultados (bloco `calculo` da ferramenta), seguidos de alertas,
  verificações e passos da memória de cálculo. O texto é pesquisável e copiável.
- **Rascunhos:** marca d'água "RASCUNHO – NÃO EMITIDO". Se a versão do cálculo for diferente da
  atual, aparece a tarja "Calculado com versão X – versão atual Y".
- **Emissão:** o PDF oficial é gerado e gravado em `instance/pdfs/<número>/` (ou em `PDF_DIR`) no
  mesmo passo da emissão. Se a geração falhar, a revisão não é emitida.
- **Download** (`/revisoes/<id>/pdf`, com `?baixar=1` para anexo): revisão emitida serve sempre o
  arquivo gravado, que nunca é regenerado; demais revisões são geradas na hora. Todo download é
  registrado na auditoria, mas não aparece no histórico do estudo.
- **Nome do arquivo:** `MC-EXEMPLO-2026-0001 Rev 0 - TQ-001 - ECO JOR.pdf`, só com letras,
  números, espaço, hífen e ponto.
- **Sem acesso à rede:** durante a geração, o PDF só lê arquivos de `static/`, da pasta `instance/`
  e do logotipo configurado.
- **Logotipo:** opcional; aponte `LOGO_PDF` para um arquivo PNG ou SVG.
- **Ferramenta sem template de PDF:** usa `core/pdf_generico.html`, que lista entradas e
  resultados.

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

Crie um pacote em `app/ferramentas/<slug>/` cujo `__init__.py` exponha `FERRAMENTA`. Ele é
descoberto e registrado automaticamente em `/ferramentas/<slug>/`, sem nenhuma alteração no núcleo.
A pasta `app/ferramentas/exemplo/` (conversor de unidades) é o modelo completo:

```
app/ferramentas/exemplo/
├── __init__.py      # blueprint + FERRAMENTA
├── schema.py        # Pydantic: Entradas (valores padrão viram as entradas iniciais do estudo)
├── calc.py          # calcular(): função pura, nunca lança exceção; VERSAO_CALCULO
├── tabelas.py       # constantes com a fonte (tabela, equação, norma) comentada
├── views.py         # telas `index` e `revisao`
├── templates/exemplo/form.html  # tela; templates/exemplo/pdf.html: bloco `calculo` do PDF
├── static/exemplo.js
└── tests/test_calc.py
```

O blueprint precisa ter dois endpoints:

| Endpoint | Rota | Uso |
|---|---|---|
| `index` | `/ferramentas/<slug>/` | Calculadora avulsa; destino da sidebar e do painel |
| `revisao` | `/ferramentas/<slug>/revisao/<revisao_id>` | Entradas e resultados de uma revisão de estudo |

O núcleo fornece o resto:

- **Cálculo ao vivo:** `POST /ferramentas/<slug>/calcular` valida as entradas com o schema e chama
  `calcular()`. Responde 200 com `resultados`/`passos`/`alertas`/`verificacoes`, ou 400 com
  `{"erro": "validacao", "detalhes": [...]}` e mensagens em português.
- **Gravação de entradas:** `POST /revisoes/<id>/entradas` valida, calcula, grava e registra na
  auditoria. Só o autor pode gravar, e só em rascunho.
- **Layout da tela:** o template `core/ferramenta/base.html` traz cabeçalho, aviso de versão
  desatualizada, botão Salvar e bloqueio de edição. A ferramenta só preenche os blocos `entradas`
  e `resultados`.
- **Recálculo no navegador:** `EP.iniciarCalculadora` (em `app.js`) é ativado por
  `<form data-calculadora>` e recalcula com *debounce* de 400 ms. Campos `data-tipo="numero"`
  aceitam `1.234,56`; erros aparecem em `[data-erro-para="campo"]`, e resultados em
  `[data-resultado="chave" data-casas="2|auto"]`.

Mudou o cálculo? Incremente `VERSAO_CALCULO` e atualize os testes: os rascunhos antigos passam a
mostrar o aviso de versão desatualizada.

## Deploy e restauração de backup

Serão documentados na Fase 6 (Oracle Cloud Free Tier: gunicorn + nginx + systemd, com backup e
restauração testados).

## Fases de desenvolvimento

| Fase | Entrega | Situação |
|---|---|---|
| 1 | Esqueleto: factory, config, banco, migrações, login, layout base, painel, `criar-admin`, logging | ✅ Concluída |
| 2 | Núcleo de estudos: estações, equipamentos, estudos, revisões, fluxo de status, auditoria | ✅ Concluída |
| 3 | Serviço de PDF base | ✅ Concluída |
| 4 | Ferramenta API 2000 | Pendente |
| 5 | Exportação JSON/Excel, importação CSV, busca, estudo de exemplo | Pendente |
| 6 | Deploy na Oracle Cloud | Pendente |
