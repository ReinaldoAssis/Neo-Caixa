"""Relatório de resultados: parsers, métricas e documento A4."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from app.modules.conciliador.relatorio import cloudfy, formatting, metrics, parsers, report_html, service

FIXTURES = Path(__file__).parent / "fixtures" / "relatorio"


def _carregar() -> dict:
    return {
        "financial": parsers.load_report(str(FIXTURES / "financial-nov.xlsx"), "financial-nov.xlsx", "financial"),
        "dre": parsers.load_report(str(FIXTURES / "dre-nov.xlsx"), "DRE-nov.xlsx", "dre"),
        "sales": parsers.load_report(str(FIXTURES / "sales-nov.xlsx"), "vendas.xlsx", "sales"),
        "transactions": parsers.load_report(str(FIXTURES / "transactions-nov.xlsx"), "extrato.xlsx", "transactions"),
        "invoices": parsers.load_report(str(FIXTURES / "invoices-nov.xlsx"), "notas.xlsx", "invoices"),
        "clients": parsers.load_report(str(FIXTURES / "clients-nov.xlsx"), "clientes.xlsx", "clients"),
    }


# ─── Parsers ─────────────────────────────────────────────────────

def test_financeiro_extrai_golden_numbers():
    dados = _carregar()
    f = parsers.extract_financial(dados["financial"])
    assert f["sales"] == 298104.17
    assert f["operatingExpenses"] == 245462.18
    assert f["operatingResult"] == 52641.99
    assert f["adjustedOperatingResult"] == 52728.29
    assert f["health"] == 10059.79
    assert f["reportedNet"] == 95062.29
    assert f["reportedClosing"] == 152079.91


def test_dre_extrai_golden_numbers():
    dados = _carregar()
    d = parsers.extract_dre(dados["dre"])
    assert d["revenue"] == 305924.77
    assert d["cv"] == 148088.79
    assert d["fees"] == 2635.27
    assert d["operatingResult"] == 61649.48  # LUCRO OU PREJUIZO LIQUIDO
    assert d["finalResult"] == 103983.48     # RESULTADO OPERACIONAL


def test_arquivo_invertido_quebra_com_mensagem():
    with pytest.raises(parsers.LayoutError, match="Arquivo invertido"):
        parsers.load_report(str(FIXTURES / "dre-nov.xlsx"), "dre.xlsx", "financial")


def test_rotulo_ausente_quebra_na_importacao(tmp_path):
    import openpyxl

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.append(["Categoria financeira", "Novembro/2026", "Percentual(%)"])
    ws.append(["01 RECEITAS", 100])
    destino = tmp_path / "incompleto.xlsx"
    wb.save(destino)
    wb.close()
    with pytest.raises(parsers.LayoutError, match="Conta não encontrada"):
        parsers.load_report(str(destino), "incompleto.xlsx", "financial")


# ─── Métricas ────────────────────────────────────────────────────

def test_calculos_golden_numbers_com_ajustes_do_prototipo():
    dados = _carregar()
    f = parsers.extract_financial(dados["financial"])
    d = parsers.extract_dre(dados["dre"])
    c = metrics.calculations(f, d, consumption=5412, uninvoiced=3772.89)
    assert c["companyResult"] == 42668.50
    assert c["netMovement"] == 95062.29
    assert c["closingBalance"] == 152079.91
    assert c["revenueDifference"] == 7734.30
    assert c["supplierDifference"] == 3822.16
    assert c["finalDifference"] == 8921.19
    assert c["revenueResidual"] == -312.97
    assert c["supplierResidual"] == 49.27
    assert c["globalResidual"] == -263.70
    assert round(c["margin"], 1) == 14.3
    assert metrics.reconciliation_status(c["globalResidual"]) == ("Quase conciliado", "warning")


def test_vendas_metricas():
    dados = _carregar()
    d = parsers.extract_dre(dados["dre"])
    sv = metrics.sales_metrics(dados["sales"].records, d["revenue"])
    assert sv["total"] == 305950.75
    assert sv["quantity"] == 28577
    assert sv["dayCount"] == 30
    assert sv["groupCount"] == 20
    assert sv["productCount"] == 729
    assert sv["dreDifference"] == 25.98
    assert sv["groups"][0]["group"] == "SALGADOS"


SOCIOS = [
    {"codigo": "73", "nome": "RONY ASSIS"},
    {"codigo": "75", "nome": "REINALDO ASSIS"},
    {"codigo": "76", "nome": "ROGER ASSIS"},
    {"codigo": "77", "nome": "RAQUEL ASSIS"},
    {"codigo": "81", "nome": "DRIELLY ASSIS"},
]


def test_consumo_interno_dos_socios():
    dados = _carregar()
    assert metrics.partner_consumption(dados["clients"].records, SOCIOS) == pytest.approx(5412.48)
    assert metrics.partner_consumption(dados["clients"].records, []) == 0.0
    assert metrics.partner_consumption(dados["clients"].records, [{"codigo": "999", "nome": "x"}]) == 0.0


def test_consumo_automatico_entra_nos_calculos():
    dados = _carregar()
    f = parsers.extract_financial(dados["financial"])
    d = parsers.extract_dre(dados["dre"])
    auto = metrics.partner_consumption(dados["clients"].records, SOCIOS)
    c = metrics.calculations(
        f, d, auto_consumption=auto, has_consumption_sources=True, uninvoiced=3772.89
    )
    assert c["consumption"] == pytest.approx(5412.48)
    assert c["revenueResidual"] == pytest.approx(-313.45, abs=0.01)
    manual = metrics.calculations(f, d, consumption=100, consumption_override=True,
                                  auto_consumption=auto, has_consumption_sources=True,
                                  uninvoiced=3772.89)
    assert manual["consumption"] == 100.0


def test_compras_sem_nota_golden_numbers():
    dados = _carregar()
    notas = metrics.build_invoices(dados["invoices"].records)
    compras = metrics.purchase_matching(dados["transactions"].records, notas)
    resumo = metrics.purchase_summary(compras)
    assert resumo["matched"] == 72
    assert resumo["suggested"] == 2
    assert resumo["pending"] == 0
    assert resumo["suggested_without"] == 99
    assert metrics.supplier_extract_total(compras) == 170718.86
    assert metrics.auto_uninvoiced_total(compras) == 0.0
    assert metrics.suggested_without_total(compras) == pytest.approx(101813.12)


def _transacao(data: str, valor: float, documento: str = "") -> dict:
    return {
        "DATA": data,
        "DESCRICAO": "PAGAMENTO FORNECEDOR",
        "NR. DOC.": documento,
        "CATEGORIA": metrics.PURCHASE_CATEGORY,
        "CONTA BANCARIA": "CAIXA ADM",
        "VALOR": -valor,
    }


def _nota(data: str, valor: float, documento: str = "") -> dict:
    return {
        "DATA DA COMPRA": data,
        "FORNECEDOR": "FORNECEDOR TESTE",
        "VALOR TOTAL": valor,
        "DOCUMENTO": documento,
    }


def test_sugestao_reserva_nota_uma_unica_vez():
    transacoes = [_transacao("10/11/2026", 100.0), _transacao("11/11/2026", 100.0)]
    notas = metrics.build_invoices([_nota("09/11/2026", 100.0)])
    compras = metrics.purchase_matching(transacoes, notas)
    assert compras[0]["status"] == "suggested"
    assert compras[1]["status"] == "suggested_without"


def test_nota_ja_vinculada_nao_entra_na_comparacao():
    # A nota do documento 555 fica vinculada ao primeiro lançamento; o segundo,
    # com o mesmo valor, não pode usá-la como candidata.
    transacoes = [_transacao("10/11/2026", 250.0, "555"), _transacao("12/11/2026", 250.0)]
    notas = metrics.build_invoices([_nota("09/11/2026", 250.0, "555")])
    compras = metrics.purchase_matching(transacoes, notas)
    assert compras[0]["status"] == "matched"
    assert compras[1]["status"] == "suggested_without"


def test_sugerida_sem_nota_quando_valor_nao_bate():
    transacoes = [_transacao("10/11/2026", 80.0)]
    notas = metrics.build_invoices([_nota("09/11/2026", 81.0)])
    compras = metrics.purchase_matching(transacoes, notas)
    assert compras[0]["status"] == "suggested_without"
    assert compras[0]["suggestion"] is None


def test_sugestao_valor_respeita_janela_de_45_dias():
    transacoes = [_transacao("30/11/2026", 90.0)]
    notas = metrics.build_invoices([_nota("01/09/2026", 90.0)])
    compras = metrics.purchase_matching(transacoes, notas)
    assert compras[0]["status"] == "suggested_without"


def test_analise_expoe_nota_candidata_e_valor_sugerido():
    doc = service.montar_documento(_carregar(), date(2026, 11, 1), date(2026, 11, 30))
    analise = service.analisar(doc)
    sugeridas = [c for c in analise["purchases"] if c["status"] == "suggested"]
    assert sugeridas
    nota = sugeridas[0]["suggestionNote"]
    assert nota is not None
    assert nota["supplier"]
    assert nota["amount"] == pytest.approx(sugeridas[0]["amount"])
    assert analise["suggestedWithoutTotal"] == pytest.approx(101813.12)
    assert analise["hasPurchaseSources"] is True


def test_socios_persistem_nas_configuracoes(tmp_path):
    from app.drivers.tinydb_driver import TinyDBDriver
    from app.modules.conciliador import config_posto

    database = TinyDBDriver(str(tmp_path / "teste.json"))
    config_posto.save_settings(database, {"cloudfy_login": "loja"})
    config_posto.save_settings(database, {"relatorio_socios": SOCIOS})

    settings = config_posto.load_settings(database)
    assert settings["relatorio_socios"] == SOCIOS
    assert settings["cloudfy_login"] == "loja"

    config_posto.save_settings(
        database, {"relatorio_socios": [{"codigo": "73", "nome": ""}]}
    )
    assert config_posto.load_settings(database)["relatorio_socios"] == [
        {"codigo": "73", "nome": "Cliente 73"}
    ]


def test_acao_manual_marca_sem_nota():
    dados = _carregar()
    notas = metrics.build_invoices(dados["invoices"].records)
    compras = metrics.purchase_matching(dados["transactions"].records, notas)
    alvo = compras[0]
    compras = metrics.purchase_matching(
        dados["transactions"].records, notas, {str(alvo["id"]): "without"}
    )
    assert compras[0]["status"] == "without"
    assert metrics.auto_uninvoiced_total(compras) == pytest.approx(alvo["amount"])


# ─── Formatação ──────────────────────────────────────────────────

def test_formatacao_pt_br_com_nbsp():
    assert formatting.money(42668.5) == "R$\u00a042.668,50"
    assert formatting.percent(14.3) == "14,3%"
    assert formatting.number(28577) == "28.577"
    assert formatting.number(952.64, 1) == "952,6"


# ─── Cloudfy helpers ─────────────────────────────────────────────

def test_periodo_e_rotulo_cloudfy():
    assert cloudfy.periodo_cloudfy(date(2026, 11, 1)) == 20261101
    assert cloudfy.periodo_cloudfy(date(2026, 11, 30)) == 20261130
    assert cloudfy.rotulo_periodo(date(2026, 11, 1), date(2026, 11, 30)) == "Novembro/2026"
    assert cloudfy.rotulo_periodo(date(2026, 11, 15), date(2026, 12, 14)) == "15/11/2026 a 14/12/2026"


def test_relatorio_contabil_usa_colunas_sequenciais():
    linhas = [
        {"fi011_vc_cat": "(+) RECEITA BRUTA", "fi030_vl_m01": "100.00", "fi030_vl_m02": "50.00"},
        {"fi011_vc_cat": "(-) CV", "fi030_vl_m01": "10.00", "fi030_vl_m02": "5.00"},
    ]
    um_mes = cloudfy._relatorio_contabil(linhas, "x", "dre", date(2026, 11, 1), date(2026, 11, 30))
    assert um_mes.get("(+) RECEITA BRUTA") == 100.0
    dois_meses = cloudfy._relatorio_contabil(linhas, "x", "dre", date(2026, 11, 1), date(2026, 12, 31))
    assert dois_meses.get("(+) RECEITA BRUTA") == 150.0


# ─── Documento / serviço ─────────────────────────────────────────

def test_documento_tem_duas_paginas_com_vendas():
    doc = service.montar_documento(_carregar(), date(2026, 11, 1), date(2026, 11, 30))
    analise = service.analisar(doc)
    assert analise["period"] == "Novembro/2026"
    assert analise["partnerConsumption"] == 0.0  # sem sócios configurados
    assert analise["sales"]["total"] == 305950.75
    html = report_html.documento(analise)
    assert html.count('class="report-page') == 2
    assert "Lagoa Café" in html
    assert "Relatório de resultado" in html
    assert "Indicadores de vendas" in html
    # fonte embutida em base64 (PDF sem depender do sistema)
    assert "data:font/ttf;base64" in html


def test_analise_com_socios_usa_consumo_automatico():
    doc = service.montar_documento(_carregar(), date(2026, 11, 1), date(2026, 11, 30))
    analise = service.analisar(doc, SOCIOS)
    assert analise["partnerConsumption"] == pytest.approx(5412.48)
    assert analise["calculations"]["consumption"] == pytest.approx(5412.48)


def test_documento_sem_vendas_tem_uma_pagina():
    fontes = _carregar()
    fontes.pop("sales")
    doc = service.montar_documento(fontes, date(2026, 11, 1), date(2026, 11, 30))
    analise = service.analisar(doc)
    assert analise["sales"] is None
    html = report_html.documento(analise)
    assert html.count('class="report-page') == 1
