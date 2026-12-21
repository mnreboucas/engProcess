"""Testes dos scripts de backup e restauração (deploy/backup.sh e deploy/restaurar.sh).

O OCI CLI é substituído por um simulador que guarda os objetos numa pasta local; o resto
(sqlite3/Python, tar, sha256sum, retenção, conferências) roda de verdade.
"""

import hashlib
import os
import shutil
import sqlite3
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parent.parent
BACKUP = RAIZ / "deploy" / "backup.sh"
RESTAURAR = RAIZ / "deploy" / "restaurar.sh"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("flock") is None or sys.platform == "win32",
    reason="scripts de deploy exigem bash e util-linux",
)

OCI_FALSO = """#!{python}
import json, pathlib, shutil, sys
raiz = pathlib.Path({raiz!r})
args = sys.argv[1:]
assert args[:2] == ["os", "object"], args
acao, opcoes = args[2], args[3:]
def opcao(nome):
    return opcoes[opcoes.index(nome) + 1]
bucket = raiz / opcao("--bucket-name")
if acao == "put":
    destino = bucket / opcao("--name")
    destino.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(opcao("--file"), destino)
elif acao == "get":
    origem = bucket / opcao("--name")
    if not origem.exists():
        sys.exit("ObjectNotFound")
    shutil.copyfile(origem, opcao("--file"))
elif acao == "list":
    prefixo = opcao("--prefix")
    nomes = sorted(str(p.relative_to(bucket)) for p in bucket.rglob("*") if p.is_file())
    print(json.dumps({{"data": [{{"name": n}} for n in nomes if n.startswith(prefixo)]}}))
elif acao == "delete":
    (bucket / opcao("--object-name")).unlink()
else:
    sys.exit("acao desconhecida: " + acao)
"""


def _sha(caminho: Path) -> str:
    return hashlib.sha256(caminho.read_bytes()).hexdigest()


@pytest.fixture
def ambiente(tmp_path):
    """Pasta de dados com banco e PDFs, pasta de backups e um bucket OCI simulado."""
    dados = tmp_path / "dados"
    (dados / "pdfs" / "2026").mkdir(parents=True)
    banco = sqlite3.connect(dados / "engprocess.db")
    banco.execute("create table estudo (id integer primary key, numero text)")
    numeros = [("MC-API2000-2026-0001",), ("MC-API2000-2026-0002",)]
    banco.executemany("insert into estudo (numero) values (?)", numeros)
    banco.commit()
    banco.close()
    (dados / "pdfs" / "2026" / "MC-API2000-2026-0001-rev0.pdf").write_bytes(b"%PDF-1.7 emitido")
    (dados / "pdfs" / "2026" / "MC-API2000-2026-0002-rev1.pdf").write_bytes(b"%PDF-1.7 outro")

    oci = tmp_path / "oci"
    oci.write_text(OCI_FALSO.format(python=sys.executable, raiz=str(tmp_path / "nuvem")))
    oci.chmod(0o755)
    (tmp_path / "nuvem" / "bucket-teste").mkdir(parents=True)

    env = {
        **os.environ,
        "BACKUP_ENV": "/dev/null",
        "DADOS_DIR": str(dados),
        "BACKUP_DIR": str(tmp_path / "backups"),
        "OCI_CLI": str(oci),
        "OCI_BUCKET": "bucket-teste",
        "OCI_PREFIXO": "backups/",
        "PYTHON": sys.executable,
        "APP_DIR": str(RAIZ),
        "APP_USUARIO": "usuario-que-nao-existe",
        "SEM_SERVICO": "1",
        "FLASK_CMD": "true",
        "SAUDE_CMD": "echo ok",
    }
    return {
        "tmp": tmp_path,
        "dados": dados,
        "backups": tmp_path / "backups",
        "bucket": tmp_path / "nuvem" / "bucket-teste" / "backups",
        "env": env,
    }


def _rodar(script, *args, env, deve_falhar=False):
    resultado = subprocess.run(
        ["bash", str(script), *args], env=env, capture_output=True, text=True, timeout=60
    )
    saida = resultado.stdout + resultado.stderr
    if deve_falhar:
        assert resultado.returncode != 0, saida
    else:
        assert resultado.returncode == 0, saida
    return saida


def _pdfs(dados: Path):
    return {p.relative_to(dados): _sha(p) for p in (dados / "pdfs").rglob("*") if p.is_file()}


def _dump(banco: Path):
    conexao = sqlite3.connect(banco)
    try:
        return list(conexao.iterdump())
    finally:
        conexao.close()


def _ler_estudos(banco: Path):
    conexao = sqlite3.connect(banco)
    try:
        return conexao.execute("select numero from estudo order by id").fetchall()
    finally:
        conexao.close()


def test_backup_gera_arquivo_manifesto_e_envia_ao_bucket(ambiente):
    saida = _rodar(BACKUP, env=ambiente["env"])
    assert "enviado para oci://bucket-teste/backups/plataforma-" in saida

    arquivos = sorted(ambiente["backups"].glob("plataforma-*.tar.gz"))
    assert len(arquivos) == 1
    arquivo = arquivos[0]
    assert (ambiente["bucket"] / arquivo.name).read_bytes() == arquivo.read_bytes()
    assert (ambiente["bucket"] / (arquivo.name + ".sha256")).exists()

    with tarfile.open(arquivo) as tar:
        nomes = set(tar.getnames())
        manifesto = tar.extractfile("plataforma/MANIFESTO.txt").read().decode()
    assert {
        "plataforma/engprocess.db",
        "plataforma/MANIFESTO.txt",
        "plataforma/pdfs/2026/MC-API2000-2026-0001-rev0.pdf",
    } <= nomes
    assert "pdfs=2" in manifesto
    assert f"backup={arquivo.name}" in manifesto
    assert "banco_sha256=" in manifesto
    assert "codigo=" in manifesto  # revisão do git do APP_DIR


def test_backup_sem_banco_falha(ambiente):
    (ambiente["dados"] / "engprocess.db").unlink()
    saida = _rodar(BACKUP, env=ambiente["env"], deve_falhar=True)
    assert "banco não encontrado" in saida


def test_backup_aplica_retencao_local_e_no_bucket(ambiente):
    antigo = "plataforma-20200101-021700.tar.gz"
    recente_local = ambiente["backups"]
    recente_local.mkdir()
    ambiente["bucket"].mkdir(parents=True)
    for pasta in (recente_local, ambiente["bucket"]):
        (pasta / antigo).write_bytes(b"velho")
        (pasta / (antigo + ".sha256")).write_text("x")

    saida = _rodar(BACKUP, env={**ambiente["env"], "RETENCAO_DIAS": "30"})

    assert f"removido (local) {antigo}" in saida
    assert f"removido (bucket) backups/{antigo}" in saida
    for pasta in (recente_local, ambiente["bucket"]):
        assert not (pasta / antigo).exists()
        assert not (pasta / (antigo + ".sha256")).exists()
        assert len(list(pasta.glob("plataforma-*.tar.gz"))) == 1


@pytest.mark.parametrize("origem", ["--ultimo", "oci", "local"])
def test_restaura_em_maquina_limpa(ambiente, origem):
    _rodar(BACKUP, env=ambiente["env"])
    arquivo = next(ambiente["backups"].glob("plataforma-*.tar.gz"))
    pdfs_originais = _pdfs(ambiente["dados"])

    # "VM nova": pasta de dados vazia e, para o bucket, nenhuma cópia local.
    destino = ambiente["tmp"] / "vm-nova" / "dados"
    env = {**ambiente["env"], "DADOS_DIR": str(destino)}
    if origem != "local":
        shutil.rmtree(ambiente["backups"])
    argumentos = {"--ultimo": "--ultimo", "oci": f"oci:{arquivo.name}", "local": str(arquivo)}
    argumento = argumentos[origem]

    saida = _rodar(RESTAURAR, argumento, env=env)

    assert "SHA-256 do arquivo conferido" in saida
    assert "restauração concluída" in saida
    assert "/saude: ok" in saida
    assert _pdfs(destino) == pdfs_originais
    assert len(pdfs_originais) == 2
    # A cópia online do SQLite não é idêntica byte a byte; o conteúdo, sim.
    assert _dump(destino / "engprocess.db") == _dump(ambiente["dados"] / "engprocess.db")


def test_restaurar_guarda_dados_atuais_antes_de_sobrescrever(ambiente):
    _rodar(BACKUP, env=ambiente["env"])
    arquivo = next(ambiente["backups"].glob("plataforma-*.tar.gz"))
    conexao = sqlite3.connect(ambiente["dados"] / "engprocess.db")
    conexao.execute("insert into estudo (numero) values ('DEPOIS-DO-BACKUP')")
    conexao.commit()
    conexao.close()

    _rodar(RESTAURAR, str(arquivo), env=ambiente["env"])

    assert len(_ler_estudos(ambiente["dados"] / "engprocess.db")) == 2
    guardados = list(ambiente["tmp"].glob("dados.antes-*"))
    assert len(guardados) == 1
    assert ("DEPOIS-DO-BACKUP",) in _ler_estudos(guardados[0] / "engprocess.db")


def test_restaurar_recusa_arquivo_corrompido_sem_tocar_nos_dados(ambiente):
    _rodar(BACKUP, env=ambiente["env"])
    arquivo = next(ambiente["backups"].glob("plataforma-*.tar.gz"))
    antes = _sha(ambiente["dados"] / "engprocess.db")
    with arquivo.open("r+b") as f:
        f.seek(40)
        f.write(b"corrompido")

    saida = _rodar(RESTAURAR, str(arquivo), env=ambiente["env"], deve_falhar=True)

    assert "SHA-256 do arquivo não confere" in saida
    assert _sha(ambiente["dados"] / "engprocess.db") == antes
    assert not list(ambiente["tmp"].glob("dados.antes-*"))


def test_restaurar_recusa_banco_que_nao_confere_com_o_manifesto(ambiente):
    _rodar(BACKUP, env=ambiente["env"])
    arquivo = next(ambiente["backups"].glob("plataforma-*.tar.gz"))
    # Remonta o .tar.gz com o banco trocado (e sem o .sha256, que denunciaria a troca).
    extraido = ambiente["tmp"] / "x"
    with tarfile.open(arquivo) as tar:
        tar.extractall(extraido, filter="data")
    conexao = sqlite3.connect(extraido / "plataforma" / "engprocess.db")
    conexao.execute("delete from estudo")
    conexao.commit()
    conexao.close()
    adulterado = ambiente["tmp"] / "adulterado.tar.gz"
    with tarfile.open(adulterado, "w:gz") as tar:
        tar.add(extraido / "plataforma", arcname="plataforma")

    saida = _rodar(RESTAURAR, str(adulterado), env=ambiente["env"], deve_falhar=True)

    assert "SHA-256 do banco não confere com o manifesto" in saida
    assert len(_ler_estudos(ambiente["dados"] / "engprocess.db")) == 2


def test_restaurar_ultimo_sem_backups_no_bucket_falha(ambiente):
    saida = _rodar(RESTAURAR, "--ultimo", env=ambiente["env"], deve_falhar=True)
    assert "nenhum backup no bucket" in saida


@pytest.mark.parametrize("exemplo", ["plataforma.env.exemplo", "backup.env.exemplo"])
def test_env_de_exemplo_e_carregavel_pelo_bash(exemplo):
    """flask.sh e backup.sh fazem `source` dos .env; valores com espaço precisam de aspas."""
    resultado = subprocess.run(
        ["bash", "-c", 'set -a; . "$0"; set +a; env', str(RAIZ / "deploy" / exemplo)],
        env={"PATH": os.environ["PATH"]},
        capture_output=True,
        text=True,
    )
    assert resultado.returncode == 0
    assert resultado.stderr == ""
    if exemplo == "plataforma.env.exemplo":
        assert "LIMITE_LOGIN=5 per 15 minutes" in resultado.stdout.splitlines()
