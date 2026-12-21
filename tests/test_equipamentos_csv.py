"""Importação de equipamentos por CSV (Seção 16.3)."""

import io

from sqlalchemy import func, select

from app.core.models import Auditoria, Equipamento, Estacao
from app.extensions import db


def enviar(cliente, texto: str | bytes, nome="equipamentos.csv"):
    conteudo = texto.encode("utf-8") if isinstance(texto, str) else texto
    return cliente.post(
        "/admin/equipamentos/importar",
        data={"arquivo": (io.BytesIO(conteudo), nome)},
        content_type="multipart/form-data",
    )


def total():
    return db.session.scalar(select(func.count(Equipamento.id)))


def test_importa_cria_e_atualiza(como, equipe, equipamento):
    db.session.add(Estacao(sigla="ECO CAR", nome="Estação Carmópolis"))
    db.session.commit()
    csv = (
        "estacao_sigla;tag;tipo;descricao\n"
        "eco jor;tq-001;Tanque;Tanque de óleo – revisado\n"  # já existe: atualiza
        "ECO JOR;B-101A;bomba;\n"
        "ECO CAR;V-01;Vaso de pressão;Separador\n"
        "\n"
    )
    resposta = enviar(como("admin"), csv)
    assert resposta.status_code == 302
    assert total() == 3
    db.session.refresh(equipamento)
    assert equipamento.descricao == "Tanque de óleo – revisado"
    vaso = db.session.scalar(select(Equipamento).where(Equipamento.tag == "V-01"))
    assert vaso.tipo == "vaso" and vaso.estacao.sigla == "ECO CAR"
    bomba = db.session.scalar(select(Equipamento).where(Equipamento.tag == "B-101A"))
    assert bomba.descricao is None
    registro = db.session.scalar(select(Auditoria).where(Auditoria.acao == "importar_equipamentos"))
    assert registro.detalhes == {"criados": 2, "atualizados": 1}


def test_virgula_bom_e_windows_1252(como, equipe, equipamento):
    enviar(como("admin"), "\ufeffestacao_sigla,tag,tipo\nECO JOR,P-1,tubulacao\n")
    assert total() == 2
    conteudo = "estacao_sigla;tag;tipo;descricao\nECO JOR;T-9;outro;Trocador açúcar\n"
    enviar(como("admin"), conteudo.encode("cp1252"))
    t9 = db.session.scalar(select(Equipamento).where(Equipamento.tag == "T-9"))
    assert t9.descricao == "Trocador açúcar"


def test_linhas_invalidas_nao_gravam_nada(como, equipe, equipamento):
    csv = (
        "estacao_sigla;tag;tipo;descricao\n"
        "ECO JOR;OK-1;tanque;\n"
        "ECO XYZ;TQ-9;tanque;\n"
        "ECO JOR;;tanque;\n"
        "ECO JOR;TQ-8;foguete;\n"
        "ECO JOR;OK-1;tanque;\n"
    )
    resposta = enviar(como("admin"), csv)
    texto = resposta.get_data(as_text=True)
    assert resposta.status_code == 200
    assert "Nenhum equipamento foi importado" in texto
    assert "estação ECO XYZ não cadastrada" in texto
    assert "tag: Texto muito curto." in texto
    assert "Tipo desconhecido" in texto
    assert "repetida (já na linha 2)" in texto
    for linha in ("<td>3</td>", "<td>4</td>", "<td>5</td>", "<td>6</td>"):
        assert linha in texto
    assert total() == 1


def test_cabecalho_e_arquivo_vazio(como, equipe, equipamento):
    assert "Cabeçalho sem a(s) coluna(s): tipo" in enviar(
        como("admin"), "estacao_sigla;tag\nECO JOR;X\n"
    ).get_data(as_text=True)
    assert "Arquivo vazio" in enviar(como("admin"), "").get_data(as_text=True)
    assert "Nenhum equipamento no arquivo" in enviar(
        como("admin"), "estacao_sigla;tag;tipo\n"
    ).get_data(as_text=True)
    assert "Envie um arquivo .csv" in enviar(como("admin"), "x", nome="a.pdf").get_data(
        as_text=True
    )


def test_modelo_e_permissao(como, equipe):
    resposta = como("admin").get("/admin/equipamentos/modelo.csv")
    assert resposta.mimetype == "text/csv"
    assert resposta.get_data(as_text=True).startswith("\ufeffestacao_sigla;tag;tipo;descricao")
    assert "Importar CSV" in como("admin").get("/admin/equipamentos").get_data(as_text=True)
    assert como("eng").get("/admin/equipamentos/importar").status_code == 403
