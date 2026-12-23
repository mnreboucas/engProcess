# engProcess

Plataforma web de ferramentas de cálculo de engenharia para instalações de produção de petróleo
onshore: estudos com revisões, fluxo de emissão (rascunho → verificado → emitido) e memórias de
cálculo em PDF. A primeira ferramenta é o dimensionamento de válvulas PV pela API Std 2000.

> **Status:** Fases 1 a 6 concluídas no código: esqueleto, núcleo de estudos, serviço de PDF,
> ferramenta API 2000, exportação/importação/busca e scripts de deploy na Oracle Cloud (versão
> 1.0.0). Ver [Fases](#fases-de-desenvolvimento) e [Deploy](#deploy-na-oracle-cloud-free-tier).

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
| `GET /saude` | Verificação de saúde (pública), retorna `{"status": "ok", "banco": "ok", "versao": "1.0.0"}` |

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
│   ├── api2000/         # respiro de tanques e avaliação de válvulas PV (API Std 2000)
│   └── exemplo/         # ferramenta mínima de demonstração: conversor de unidades
└── static/              # vendor/ (Bootstrap), css/app.css, js/app.js
deploy/                  # Oracle Cloud: instalar, systemd, nginx, backup, restaurar, atualizar
examples/                # estudo-exemplo-api2000.json (casos da Seção 17.2)
migrations/              # Alembic (Flask-Migrate)
tests/                   # testes do núcleo, das ferramentas e dos scripts de deploy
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

## Ferramenta API 2000

`app/ferramentas/api2000/` dimensiona o respiro de tanques atmosféricos de teto fixo (API Std 2000,
7ª ed.) e avalia os dispositivos instalados.

- **Cálculo** (`calc.py`, Seção 14.5 da especificação):
  - geometria;
  - fatores Y e C (Tabelas 1 e 2);
  - respiro normal pelo método geral e pelo Anexo A (vale o maior dos dois);
  - emergência por fogo (Tabela 3 e Eq. 14, com verificação cruzada pela Tabela 7 / Eq. 16);
  - limites do tanque pelo peso do teto;
  - estimativa de capacidade pela Eq. 25.
- **Avaliação:**
  - status de cada dispositivo (pressão e vácuo de ajuste e de alívio contra os limites do tanque);
  - verificações de pressão, vácuo, fogo e corta-chamas, com percentual do requerido;
  - conclusão e recomendações geradas automaticamente.
- **Tela** em abas: Identificação, Tanque e processo, Resultados, Dispositivos (até 10), Avaliação,
  Outros cenários (§3.2.5) e Premissas. Cada campo tem ajuda com a referência da norma.
- **Capacidades:** são convertidas para Nm³/h conforme a base da curva do fabricante (Protego × 0,92;
  SCFH × 0,0268). Sem curva, a Eq. 25 (Amin e K) dá uma estimativa de triagem, com alerta.
- **PDF** com as seções da 14.10:
  - objetivo;
  - referências;
  - dados de entrada com a origem (informado, padrão "a confirmar" ou calculado);
  - premissas;
  - cálculos com equação, substituição e referência;
  - resumo das vazões;
  - dispositivos;
  - avaliação;
  - cenários;
  - alertas;
  - conclusão;
  - assinaturas.
- **Testes:** `app/ferramentas/api2000/tests/test_calc.py` reproduz os casos da Seção 17.2 com
  tolerância de ±0,5%. `tests/test_api2000.py` cobre a tela, a gravação, o banner de versão e o PDF.

## Exportação, importação e busca

- **Exportar JSON** (botão "JSON" na página do estudo, `GET /estudos/<id>/exportar.json`):
  - o estudo completo, com as revisões que o usuário pode ver (o leitor recebe só as emitidas);
  - chaves da Seção 16.1: `identificacao`, `estudo`, `revisoes` (entradas, resultados, versão do
    cálculo, hash e assinaturas), `dispositivos_por_revisao`, `checklist_por_revisao`,
    `premissas`, `versao_calculo` e `exportado_em`.
- **Importar JSON** (Estudos → "Importar JSON", só engenheiro):
  - cria um estudo novo, com número próprio; a última revisão do arquivo vira a Rev 0 em rascunho;
  - o equipamento é o de mesma estação e tag do arquivo, ou outro escolhido no formulário;
  - as entradas são validadas com o schema da ferramenta;
  - mesma versão do cálculo: recalcula e reproduz os resultados exportados;
  - outra versão: mantém os resultados do arquivo e o rascunho abre com o aviso "Recalcular"
    (Seção 5.4).
- **Excel** (botão "Excel", `GET /revisoes/<id>/excel`): abas Entradas, Resultados, Passos,
  Dispositivos e Verificações (Seção 16.2). Cabeçalho em negrito, primeira linha congelada e
  larguras ajustadas. A ferramenta preenche Entradas, Resultados e Dispositivos pelo campo
  opcional `Ferramenta.planilha`. Sem ele, o núcleo lista as entradas e os resultados como estão.
- **Equipamentos por CSV** (Administração → Equipamentos → "Importar CSV"):
  - colunas `estacao_sigla`, `tag`, `tipo` e `descricao` (opcional);
  - separador vírgula ou ponto e vírgula; UTF-8 ou Windows-1252;
  - o tipo pode ser a chave (`tanque`) ou o rótulo (`Tanque`);
  - tag já cadastrada na estação: tipo e descrição são atualizados;
  - qualquer linha inválida cancela a importação inteira, e os erros são listados com o número da
    linha;
  - há um modelo para baixar na própria tela.
- **Busca:**
  - o campo da barra superior (no celular, no menu lateral) procura por número ou título do
    estudo, tag ou descrição do equipamento e sigla ou nome da estação;
  - um número de estudo exato abre o estudo direto;
  - a lista de estudos combina a busca com os filtros.
- **Auditoria:** exportações e importações são registradas. Os downloads (PDF, JSON e Excel) não
  aparecem no histórico do estudo.
- **Estudo de exemplo:** `examples/estudo-exemplo-api2000.json` tem as entradas, dispositivos,
  checklist e premissas dos casos da Seção 17.2. `tests/test_intercambio.py` importa o arquivo,
  reexporta e confere que os resultados são os mesmos.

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
  e `resultados`. Para um layout próprio (abas, por exemplo), sobrescreva o bloco `corpo` e envolva
  os campos em `{% call form_calculadora() %}` (de `core/ferramenta/_form.html`), como faz a
  `api2000`.
- **Recálculo no navegador:** `EP.iniciarCalculadora` (em `app.js`) é ativado por
  `<form data-calculadora>` e recalcula com *debounce* de 400 ms. Campos `data-tipo="numero"`
  aceitam `1.234,56`; erros aparecem em `[data-erro-para="campo"]`, e resultados em
  `[data-resultado="chave" data-casas="2|auto"]`. Nomes com ponto montam JSON aninhado
  (`entradas.H`, `dispositivos.0.tag`), e campo numérico vazio vai como `null`. Depois de cada
  cálculo, o formulário dispara o evento `calculado` (com a resposta em `detail`), para a
  ferramenta fazer renderizações próprias; quando a validação falha, dispara `invalido`.
- **PDF:** o template da ferramenta estende `core/pdf_base.html`. Os campos opcionais
  `titulo_pdf` e `contexto_pdf` de `Ferramenta` trocam o título e acrescentam variáveis ao
  template. Sobrescrever o bloco `apos_calculo` muda a ordem das seções finais.

Mudou o cálculo? Incremente `VERSAO_CALCULO` e atualize os testes: os rascunhos antigos passam a
mostrar o aviso de versão desatualizada.

## Deploy na Oracle Cloud Free Tier

Arquivos em [`deploy/`](deploy/) (Seção 18 da especificação):

| Arquivo | Para quê |
|---|---|
| `instalar.sh` | Instala tudo num servidor Ubuntu 24.04 ou 22.04: pacotes, firewall (`ufw` se estiver ativo; senão `iptables`), usuário, código, venv, banco, systemd, nginx, cron e OCI CLI. Pode rodar de novo (idempotente). |
| `gunicorn.service` | Unidade systemd `plataforma`: 3 workers, socket Unix `/run/plataforma/gunicorn.sock`, proteção do systemd (`ProtectSystem=strict` etc.). |
| `caddy.conf` | Alternativa ao nginx para servidores que já usam o **Caddy**: mesmo proxy, estáticos, limite de 10 MB e cabeçalhos; HTTPS automático. |
| `nginx.conf` | Proxy para o socket, `/static` servido direto, `client_max_body_size 10M`, cabeçalhos de segurança (CSP estrita, HSTS, `X-Frame-Options`…), `X-Request-ID`. |
| `plataforma.env.exemplo` | Modelo de `/etc/plataforma/plataforma.env` (segredos e caminhos; o `instalar.sh` gera a `SECRET_KEY`). |
| `flask.sh` | Roda `flask …` como o usuário `plataforma`, com o `.env` de produção (`criar-admin`, `db upgrade`, `shell`). |
| `backup.sh`, `backup.cron`, `backup.env.exemplo` | Backup diário às 02:17 para o OCI Object Storage, 30 dias de retenção. |
| `restaurar.sh` | Restauração com conferências (ver [Como restaurar o backup](#como-restaurar-o-backup)). |
| `atualizar.sh` | Backup, `git pull`, dependências, migrações, restart e conferência do `/saude`. |

Layout na VM:

```
/opt/plataforma            código (checkout git) e venv/ — dono: plataforma
/var/lib/plataforma        engprocess.db e pdfs/ (INSTANCE_PATH) — modo 700
/etc/plataforma            plataforma.env (640 root:plataforma) e backup.env (600 root)
/var/backups/plataforma    cópias locais dos backups (700 root)
/run/plataforma            socket do gunicorn (grupo plataforma; o www-data do nginx é membro)
```

### Sistema operacional

**Ubuntu 24.04 LTS** (recomendado) ou **22.04 LTS**. No 22.04 o Python 3.12 não está nos
repositórios oficiais: o `instalar.sh` adiciona o PPA [deadsnakes](https://launchpad.net/~deadsnakes/+archive/ubuntu/ppa)
e instala o `python3.12` de lá (testado num Ubuntu 22.04.5 limpo). O suporte padrão do 22.04
termina em abril de 2027; planeje a migração para o 24.04 (`do-release-upgrade`).

### Servidor que já hospeda outros sites

- **Caddy já rodando** (detectado pelo processo `caddy` e por `/etc/caddy/Caddyfile`): o
  `instalar.sh` não instala nginx nem certbot. Grava o site em `/etc/caddy/plataforma.caddy`,
  acrescenta `import /etc/caddy/plataforma.caddy` ao fim do `Caddyfile` (com cópia
  `Caddyfile.antes-plataforma-<data>`), valida (se não validar, restaura a cópia e para sem
  recarregar nada), põe o usuário `caddy` no grupo `plataforma` (acesso ao socket) e reinicia o
  Caddy uma vez (o grupo novo só vale num processo novo; os outros sites ficam fora do ar por
  cerca de um segundo). O HTTPS é emitido e renovado pelo Caddy assim que o DNS apontar para o
  servidor: pule o passo 3. Para forçar a escolha: `SERVIDOR_WEB=caddy` ou `SERVIDOR_WEB=nginx`.
- **nginx com outros sites:** o `instalar.sh` só acrescenta o site da plataforma, mas
  **desativa o site `default`** (o arquivo fica em `sites-available` e pode ser reativado com
  `ln -s`).
- **Apache nas portas 80/443:** resolva antes; o instalador não configura o Apache.

### 1. Criar a VM e abrir a rede

1. Console da Oracle → *Compute* → *Instances* → *Create instance*: imagem **Ubuntu 24.04**,
   shape **VM.Standard.A1.Flex** (Ampere, Arm) com **2 OCPU e 12 GB** (dentro do gratuito). As
   VMs AMD de 1 GB funcionam, mas ficam no limite com o WeasyPrint. Guarde a chave SSH.
2. *Networking* → *Virtual cloud networks* → a VCN da VM → *Security Lists* → *Default Security
   List* → *Add Ingress Rules*: origem `0.0.0.0/0`, TCP, portas de destino **80** e **443**.
   (O firewall *dentro* da VM é liberado pelo `instalar.sh`: as imagens Ubuntu da Oracle trazem
   `iptables` bloqueando tudo menos a 22.)
3. Aponte o domínio para o IP público da VM. Sem domínio próprio, crie um subdomínio gratuito no
   [DuckDNS](https://www.duckdns.org) (ex.: `minhaplataforma.duckdns.org`) e informe o IP.

### 2. Instalar

```bash
ssh ubuntu@IP-DA-VM
```

```bash
git clone https://github.com/mnreboucas/engProcess.git /tmp/engProcess
```

```bash
sudo DOMINIO=minhaplataforma.duckdns.org /tmp/engProcess/deploy/instalar.sh
```

O script clona o repositório em `/opt/plataforma` (branch `main`; use `BRANCH=…` para outra),
termina conferindo o `/saude` pelo socket e lista os próximos passos. Repositório privado:
passe `REPO_URL` com um token de leitura ou clone antes em `/opt/plataforma`.

### 3. HTTPS (Let's Encrypt)

Com o Caddy, nada a fazer: ele emite o certificado sozinho. Acompanhe com
`journalctl -u caddy -f` (procure por `certificate obtained successfully`). Com o nginx:

```bash
sudo certbot --nginx -d minhaplataforma.duckdns.org --redirect -m voce@exemplo.com --agree-tos -n
```

O certbot acrescenta o `listen 443 ssl` e o redirecionamento 80 → 443 no site do nginx, e o
pacote instala o timer `certbot.timer`, que renova sozinho. Para conferir a renovação:

```bash
sudo certbot renew --dry-run
```

O cookie de sessão é `Secure` em produção: o login só funciona em HTTPS.

### 4. Primeiro administrador

```bash
sudo /opt/plataforma/deploy/flask.sh criar-admin
```

Depois cadastre estações, equipamentos (ou importe o CSV) e usuários pela tela de administração.

### 5. Backup no OCI Object Storage

1. Console → *Storage* → *Buckets* → *Create bucket* (ex.: `plataforma-backups`, *Standard*,
   privado).
2. Autenticação do OCI CLI na VM, uma das duas:
   - **Instance principal** (sem chave na VM, recomendado): crie um *Dynamic Group* com a regra
     `instance.id = '<OCID da VM>'` e uma *Policy*
     `Allow dynamic-group <grupo> to manage objects in compartment <compartimento> where target.bucket.name='plataforma-backups'`
     (mais `read buckets` no compartimento). Em `backup.env`: `OCI_ARGS=--auth instance_principal`.
   - **Chave de API**: `sudo oci setup config` (cria `/root/.oci/config`) e cadastre a chave
     pública no seu usuário (console → *My profile* → *API keys*).
3. Ajuste `/etc/plataforma/backup.env` (`OCI_BUCKET`, `OCI_ARGS`) e rode uma vez à mão:

```bash
sudo /opt/plataforma/deploy/backup.sh
```

A saída deve terminar com `enviado para oci://…` e `concluído`. O cron
(`/etc/cron.d/plataforma-backup`) roda todo dia às 02:17; o log vai para o journal:

```bash
journalctl -t plataforma-backup --since today
```

Cada backup é um `plataforma-AAAAMMDD-HHMMSS.tar.gz` (banco copiado com a API de backup online
do SQLite, sem parar a aplicação, mais a pasta de PDFs emitidos e um `MANIFESTO.txt` com o SHA-256
do banco e a revisão do código) acompanhado de um `.sha256`. O script mantém `RETENCAO_DIAS` (30)
dias localmente e no bucket. Guarde também uma cópia de `/etc/plataforma/plataforma.env` fora da
VM: sem a `SECRET_KEY` as sessões caem (os dados não dependem dela).

### 6. Monitoramento

`GET /saude` é público e responde `{"status": "ok", "banco": "ok", "versao": "1.0.0"}` (503 se o
banco não responder). Cadastre um monitor HTTP(S) gratuito (ex.: [UptimeRobot](https://uptimerobot.com))
para `https://minhaplataforma.duckdns.org/saude` a cada 5 min; o tráfego também evita que a
Oracle considere a VM ociosa.

Logs e serviço:

```bash
journalctl -u plataforma -f
```

```bash
sudo systemctl status plataforma nginx
```

### 7. Atualizar a aplicação

```bash
sudo /opt/plataforma/deploy/atualizar.sh
```

Faz backup, `git pull --ff-only`, instala dependências, aplica migrações, reinicia e confere o
`/saude`. Se algo falhar depois do pull, volte o código com
`sudo -u plataforma git -C /opt/plataforma checkout <revisão anterior>` (o script mostra qual) e,
se a migração já tiver rodado, restaure o backup que ele acabou de fazer.

## Como restaurar o backup

`deploy/restaurar.sh` (como root) aceita três origens:

```bash
sudo /opt/plataforma/deploy/restaurar.sh --ultimo
```

```bash
sudo /opt/plataforma/deploy/restaurar.sh oci:plataforma-20261221-021700.tar.gz
```

```bash
sudo /opt/plataforma/deploy/restaurar.sh /var/backups/plataforma/plataforma-20261221-021700.tar.gz
```

O que ele faz, nesta ordem:

1. Baixa o arquivo e o `.sha256` do bucket (ou usa o local).
2. **Confere antes de tocar em qualquer coisa:** SHA-256 do arquivo, SHA-256 do banco contra o
   manifesto e `PRAGMA integrity_check`. Qualquer falha interrompe sem mexer nos dados atuais.
3. Para o serviço e guarda os dados atuais em `/var/lib/plataforma.antes-<data>`.
4. Copia banco e PDFs, acerta dono e permissões.
5. Roda `flask db upgrade` (o backup pode ser de uma versão anterior do código).
6. Sobe o serviço e confere o `/saude`.

### Restaurar numa VM nova (recuperação de desastre)

1. Crie a VM e a rede (passos 1 e 2 do deploy) e rode o `instalar.sh` — ele cria um banco vazio.
2. Configure o OCI CLI e o `/etc/plataforma/backup.env` (passo 5) e, se tiver a cópia, recoloque
   a `SECRET_KEY` antiga em `/etc/plataforma/plataforma.env`.
3. `sudo /opt/plataforma/deploy/restaurar.sh --ultimo`
4. HTTPS (passo 3) e aponte o DNS para o novo IP. **Não** rode `criar-admin`: os usuários vêm do
   backup.

### Como foi testado

- `tests/test_deploy.py` roda os scripts de verdade (bash, sqlite3, tar, sha256sum) contra um
  simulador do OCI CLI: backup com manifesto e envio ao bucket; retenção local e no bucket;
  restauração `--ultimo`, `oci:` e local numa pasta de dados vazia, com PDFs idênticos e banco de
  mesmo conteúdo; guarda dos dados anteriores; recusa de arquivo corrompido e de banco que não
  confere com o manifesto, sem tocar nos dados atuais.
- Ensaio de ponta a ponta na Fase 6: o stack de produção (gunicorn pelo `gunicorn.service`,
  nginx com o `deploy/nginx.conf`, CSP sem erros no navegador) com um estudo API 2000 e um PDF;
  backup; restauração `--ultimo` num clone limpo do repositório, com venv nova e pasta de dados
  vazia; `flask db upgrade`, aplicação no ar, `/saude` ok, estudo e PDF de volta.
- **Na Oracle**, depois do deploy, repita o ensaio numa VM descartável (critério de aceite da
  Fase 6): crie uma segunda VM, faça "Restaurar numa VM nova" com `--ultimo`, confira login,
  estudos e PDFs, e apague a VM.

## Fases de desenvolvimento

| Fase | Entrega | Situação |
|---|---|---|
| 1 | Esqueleto: factory, config, banco, migrações, login, layout base, painel, `criar-admin`, logging | ✅ Concluída |
| 2 | Núcleo de estudos: estações, equipamentos, estudos, revisões, fluxo de status, auditoria | ✅ Concluída |
| 3 | Serviço de PDF base | ✅ Concluída |
| 4 | Ferramenta API 2000 (cálculo, tela com recálculo ao vivo, dispositivos, checklist, PDF) | ✅ Concluída |
| 5 | Exportação JSON/Excel, importação CSV, busca, estudo de exemplo | ✅ Concluída |
| 6 | Deploy na Oracle Cloud: `deploy/` (instalação, systemd, nginx, HTTPS, backup, restauração, atualização), `/saude` com versão | ✅ Scripts prontos e testados; execução na VM pelo responsável |
