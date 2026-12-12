"""Parser do relatorio de descontos do Cloudfy (venda a prazo + >10%)."""

from __future__ import annotations

from pathlib import Path

import openpyxl
import pytest

from app.modules.conciliador import automacao as aut
from app.modules.conciliador.descontos import normalize_desconto


def _salvar(tmp_path: Path, header: list, linhas: list) -> str:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(header)
    for linha in linhas:
        ws.append(linha)
    destino = tmp_path / "descontos.xlsx"
    wb.save(destino)
    wb.close()
    return str(destino)


HEADER = [
    "Tipo", "Motivo", "Data", "Caixa", "Cupom", "Qtde. itens",
    "Valor", "Cliente", "Forma de pagamento",
]


def test_parser_le_todas_as_linhas_e_filtro_mantem_prazo_e_acima_do_limite(tmp_path):
    caminho = _salvar(tmp_path, HEADER, [
        ["DESCONTO", "DESCONTO COLABORADOR (10%)", "01/09/2026", "PDV", "1", 2, 1.99, "", "PIX"],
        ["DESCONTO", "DESCONTO BIU (15%)", "02/09/2026", "PDV", "2", 1, 10.0, "", "CARTAO DEBITO"],
        ["DESCONTO", "MOTIVO NAO INFORMADO", "03/09/2026", "PDV", "3", 1, 5.0, "", "Venda a prazo"],
        ["DESCONTO", "DESCONTO (5%)", "04/09/2026", "PDV", "4", 1, 5.0, "", "PIX"],
        ["DESCONTO", "DESCONTO 12,5%", "05/09/2026", "PDV", "5", 1, 7.0, "", "DINHEIRO"],
    ])
    linhas = aut.parse_descontos_xlsx(caminho)
    assert len(linhas) == 5

    mantidos = aut.filtrar_descontos(linhas, apenas_prazo=False, limite_percentual=10)
    assert [c["cupom"] for c in mantidos] == ["2", "3", "5"]
    assert mantidos[0]["percentual"] == 15.0
    assert mantidos[1]["percentual"] == 0.0
    assert mantidos[2]["percentual"] == 12.5

    so_prazo = aut.filtrar_descontos(linhas, apenas_prazo=True)
    assert [c["cupom"] for c in so_prazo] == ["3"]


def test_filtro_respeita_limite_configurado(tmp_path):
    caminho = _salvar(tmp_path, HEADER, [
        ["DESCONTO", "DESCONTO (12%)", "01/09/2026", "PDV", "1", 1, 10.0, "", "PIX"],
        ["DESCONTO", "DESCONTO (21%)", "02/09/2026", "PDV", "2", 1, 10.0, "", "PIX"],
    ])
    linhas = aut.parse_descontos_xlsx(caminho)
    assert [c["cupom"] for c in aut.filtrar_descontos(linhas, limite_percentual=20)] == ["2"]
    assert [c["cupom"] for c in aut.filtrar_descontos(linhas, limite_percentual=5)] == ["1", "2"]


def test_parser_usa_coluna_percentual_em_fracao(tmp_path):
    header = HEADER + ["Percentual"]
    caminho = _salvar(tmp_path, header, [
        ["DESCONTO", "OUTRO MOTIVO", "01/09/2026", "PDV", "10", 1, 20.0, "", "PIX", 0.2],
        ["DESCONTO", "OUTRO MOTIVO", "02/09/2026", "PDV", "11", 1, 30.0, "", "PIX", 5],
    ])
    mantidos = aut.filtrar_descontos(aut.parse_descontos_xlsx(caminho))
    assert [c["cupom"] for c in mantidos] == ["10"]
    assert mantidos[0]["percentual"] == 20.0


def test_parser_sem_cupom_valido_nao_quebra(tmp_path):
    caminho = _salvar(tmp_path, HEADER, [
        ["DESCONTO", "MOTIVO NAO INFORMADO", "01/09/2026", "PDV", "1", 1, 1.0, "", "PIX"],
    ])
    assert aut.filtrar_descontos(aut.parse_descontos_xlsx(caminho)) == []


# ─── Relatorio de cupons de vendas (Analitico) ──────────────────────

HEADER_VENDAS = [
    "Cód. ref.", "Filial", "Caixa", "Data", "Cupom", "Hora", "Total", "Operador",
    "Número do cliente", "Nome do cliente", "Nome fantasia", "CPF/CNPJ", "Item",
    "Produto", "Preço", "Qtde.", "Acrésc./desc.", "Total", "Nr. mesa/comanda",
    "Dt. lançamento mesa/comanda", "Nr. atendente", "Nome do atendente", "Promoção",
]


def _salvar_vendas(tmp_path: Path, linhas: list) -> str:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(HEADER_VENDAS)
    for linha in linhas:
        ws.append(linha)
    destino = tmp_path / "vendas.xlsx"
    wb.save(destino)
    wb.close()
    return str(destino)


def _linha_vendas(data, cupom, preco, qtde, ajuste, total, promo=""):
    return [
        "1", "FILIAL", "001 - PDV", data, cupom, "10:00:00", total, "OPERADOR",
        None, None, None, None, "1", "PRODUTO", preco, qtde, ajuste, total,
        None, None, "1", "OPERADOR", promo or None,
    ]


def test_analitico_agrega_bruto_liquido_e_desconto(tmp_path):
    caminho = _salvar_vendas(tmp_path, [
        _linha_vendas("01/12/2026", "41880", 25.9, 1, -16.84, 9.06, "DESC ASSIS"),
        _linha_vendas("01/12/2026", "41880", 10.0, 2, -2.0, 18.0, "DESC ASSIS"),
        _linha_vendas("01/12/2026", "41837", 12.9, 1, -1.29, 11.61),
    ])
    valores = aut.parse_vendas_analitico_xlsx(caminho)

    cupom = valores[("01/12/2026", "41880")]
    assert cupom["bruto"] == 45.9
    assert cupom["liquido"] == 27.06
    assert cupom["desconto"] == 18.84
    assert cupom["promocao"] == "DESC ASSIS"

    outro = valores[("01/12/2026", "41837")]
    assert outro["desconto"] == 1.29
    assert outro["promocao"] == ""


def test_enriquecer_calcula_percentual_real_do_cupom(tmp_path):
    desconto_path = _salvar(tmp_path, HEADER, [
        ["DESCONTO", "PROMOCAO - DESC ASSIS", "01/12/2026", "PDV", "41880", 11, 88.56, "ROGER", "Venda a prazo"],
    ])
    vendas_path = _salvar_vendas(tmp_path, [
        _linha_vendas("01/12/2026", "41880", 25.9, 1, -16.84, 9.06, "DESC ASSIS"),
        _linha_vendas("01/12/2026", "41880", 10.0, 2, -2.0, 18.0, "DESC ASSIS"),
    ])
    linhas = aut.parse_descontos_xlsx(desconto_path)
    valores = aut.parse_vendas_analitico_xlsx(vendas_path)

    enriquecidos = aut.enriquecer_descontos(linhas, valores)
    assert len(enriquecidos) == 1
    cupom = enriquecidos[0]
    assert cupom["valor_bruto"] == 45.9
    assert cupom["valor_cupom"] == 27.06
    assert cupom["valor"] == 18.84
    assert cupom["percentual"] == pytest.approx(41.05, abs=0.01)
    assert cupom["promocao"] == "DESC ASSIS"


def test_montar_descontos_usa_modo_prazo(tmp_path):
    desconto_path = _salvar(tmp_path, HEADER, [
        ["DESCONTO", "PROMOCAO", "01/12/2026", "PDV", "1", 1, 5.0, "", "Venda a prazo"],
        ["DESCONTO", "PROMOCAO", "01/12/2026", "PDV", "2", 1, 5.0, "", "PIX"],
    ])
    vendas_path = _salvar_vendas(tmp_path, [
        _linha_vendas("01/12/2026", "1", 10.0, 1, -5.0, 5.0),
        _linha_vendas("01/12/2026", "2", 10.0, 1, -5.0, 5.0),
    ])
    linhas = aut.parse_descontos_xlsx(desconto_path)
    valores = aut.parse_vendas_analitico_xlsx(vendas_path)

    todos = aut.montar_descontos(linhas, valores, apenas_prazo=False, limite_percentual=10)
    assert [c["cupom"] for c in todos] == ["1", "2"]

    prazo = aut.montar_descontos(linhas, valores, apenas_prazo=True)
    assert [c["cupom"] for c in prazo] == ["1"]


def test_normalize_desconto_guarda_percentual():
    doc = normalize_desconto({
        "data": "01/09/2026",
        "cupom": "1",
        "valor": "12,34",
        "percentual": "15%",
    })
    assert doc["percentual"] == 15.0
    assert doc["valor"] == 12.34


def test_upsert_faz_backfill_do_percentual_sem_perder_conferido(tmp_path):
    from app.drivers.tinydb_driver import TinyDBDriver
    from app.modules.conciliador.descontos import upsert_descontos

    db = TinyDBDriver(str(tmp_path / "descontos.json"))
    db.insert("descontos", {
        "chave": "01/09/2026|1",
        "data": "01/09/2026",
        "cupom": "1",
        "valor": 5.0,
        "conferido": True,
    })

    resumo = upsert_descontos(db, [{
        "data": "01/09/2026",
        "cupom": "1",
        "valor": 5.0,
        "valor_bruto": 50.0,
        "valor_cupom": 45.0,
        "percentual": 10.0,
        "promocao": "DESC ASSIS",
    }])

    assert resumo["inseridos"] == 0
    assert resumo["ignorados"] == 1
    salvo = db.all("descontos")[0]
    assert salvo["percentual"] == 10.0
    assert salvo["valor_bruto"] == 50.0
    assert salvo["valor_cupom"] == 45.0
    assert salvo["promocao"] == "DESC ASSIS"
    assert salvo["conferido"] is True


# ─── Escolha do tipo de relatorio na tela do Cloudfy ─────────────────

def test_chave_opcao_ignora_acento_caixa_e_pontuacao():
    assert aut.chave_opcao("Relatório por cupom") == aut.chave_opcao("RELATORIO POR CUPOM")
    assert aut.chave_opcao("Relatório por cupom") == aut.chave_opcao("  relatório   por cupom!  ")


def test_escolher_opcao_por_cupom_nao_confunde_com_produto():
    opcoes = [
        "Relatório por cupom e produto",
        "Relatório por motivo",
        "Relatório por cupom",
        "Relatório por cliente",
    ]
    assert aut.escolher_opcao(opcoes, aut.RELATORIO_POR_CUPOM) == 2


def test_escolher_opcao_devolve_none_quando_so_ha_variante():
    opcoes = ["Relatório por cupom e produto", "Relatório por motivo"]
    assert aut.escolher_opcao(opcoes, aut.RELATORIO_POR_CUPOM) is None
    assert aut.escolher_opcao([], aut.RELATORIO_POR_CUPOM) is None


def test_escolher_opcao_tolera_rotulo_com_espacos():
    opcoes = ["Relatório  por   cupom"]
    assert aut.escolher_opcao(opcoes, aut.RELATORIO_POR_CUPOM) == 0


def test_periodo_padrao_do_relatorio():
    from datetime import date

    assert aut.periodo_padrao_br(date(2026, 12, 10)) == ("01/12/2026", "10/12/2026")
    assert aut.periodo_padrao_br(date(2026, 1, 1)) == ("01/01/2026", "01/01/2026")
    assert aut.periodo_padrao_br(date(2026, 2, 28)) == ("01/02/2026", "28/02/2026")


# ─── Conferencia de notas dentro do caixa (mesma base do gerenciador) ───

def _db_com_notas(tmp_path):
    from app.drivers.tinydb_driver import TinyDBDriver
    from app.modules.conciliador.descontos import upsert_descontos

    db = TinyDBDriver(str(tmp_path / "descontos.json"))
    upsert_descontos(db, [
        {"data": "12/12/2026", "cupom": "10", "motivo": "DESCONTO A", "valor": "5,00"},
        {"data": "12/12/2026", "cupom": "11", "motivo": "VENDA A PRAZO", "valor": "7,50"},
        {"data": "13/12/2026", "cupom": "12", "motivo": "DESCONTO B", "valor": "9,00"},
    ])
    return db


def test_conferencia_do_caixa_filtra_pelo_dia(tmp_path):
    from app.modules.conciliador.descontos import list_descontos

    db = _db_com_notas(tmp_path)
    do_dia = list_descontos(db, "12/12/2026", "12/12/2026")
    assert [nota["cupom"] for nota in do_dia] == ["11", "10"]
    assert all(nota["data"] == "12/12/2026" for nota in do_dia)


def test_nota_conferida_no_caixa_aparece_conferida_no_gerenciador(tmp_path):
    from app.modules.conciliador.descontos import list_descontos, toggle_conferido

    db = _db_com_notas(tmp_path)
    nota = list_descontos(db, "12/12/2026", "12/12/2026")[0]
    assert nota["conferido"] is False

    atualizada = toggle_conferido(db, nota["_id"])
    assert atualizada is not None and atualizada["conferido"] is True

    # A mesma consulta que o Gerenciador de Descontos usa enxerga a marcacao.
    no_gerenciador = list_descontos(db, "12/12/2026", "12/12/2026")
    alvo = next(item for item in no_gerenciador if item["_id"] == nota["_id"])
    assert alvo["conferido"] is True

    # Desmarcar tambem propaga.
    toggle_conferido(db, nota["_id"])
    no_gerenciador = list_descontos(db, "12/12/2026", "12/12/2026")
    alvo = next(item for item in no_gerenciador if item["_id"] == nota["_id"])
    assert alvo["conferido"] is False


def test_endpoints_do_caixa_e_do_gerenciador_compartilham_conferido(tmp_path, monkeypatch):
    """A rota usada dentro do caixa e a do gerenciador batem no mesmo registro."""
    import asyncio

    from app.core import app_context
    from app.drivers.tinydb_driver import TinyDBDriver
    import app.modules.conciliador as conc

    db = TinyDBDriver(str(tmp_path / "api.json"))
    from app.modules.conciliador.descontos import upsert_descontos

    upsert_descontos(db, [
        {"data": "12/12/2026", "cupom": "77", "motivo": "DESCONTO CAIXA", "valor": "3,00"},
    ])
    monkeypatch.setattr(app_context, "database", db)

    do_dia = asyncio.run(conc.descontos_listar("12/12/2026", "12/12/2026", None, None, None))
    assert [nota["cupom"] for nota in do_dia] == ["77"]
    assert do_dia[0]["conferido"] is False

    # POST chamado pela secao D do caixa.
    atualizada = asyncio.run(conc.descontos_toggle(do_dia[0]["_id"]))
    assert atualizada["conferido"] is True

    # GET chamado pelo Gerenciador de Descontos.
    no_gerenciador = asyncio.run(
        conc.descontos_listar("12/12/2026", "12/12/2026", None, None, None)
    )
    assert no_gerenciador[0]["conferido"] is True
