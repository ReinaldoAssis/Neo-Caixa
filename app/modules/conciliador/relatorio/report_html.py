"""HTML do Relatório de resultados (2 páginas A4, estilo do protótipo)."""

from __future__ import annotations

import base64
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.modules.conciliador.relatorio.formatting import money, number, percent

ASSETS = Path(__file__).parent / "assets"


@lru_cache(maxsize=1)
def _assets() -> dict[str, str]:
    def b64(nome: str, mime: str) -> str:
        dados = (ASSETS / nome).read_bytes()
        return f"data:{mime};base64,{base64.b64encode(dados).decode()}"

    return {
        "carlito": b64("carlito-regular.ttf", "font/ttf"),
        "carlito_bold": b64("carlito-bold.ttf", "font/ttf"),
        "caladea": b64("caladea-bold.ttf", "font/ttf"),
        "logo": b64("logo-lagoa-cafe.png", "image/png"),
    }


def _css() -> str:
    a = _assets()
    return f"""
@font-face {{ font-family: 'Carlito'; src: url({a['carlito']}) format('truetype'); font-weight: 400; }}
@font-face {{ font-family: 'Carlito'; src: url({a['carlito_bold']}) format('truetype'); font-weight: 700; }}
@font-face {{ font-family: 'Caladea'; src: url({a['caladea']}) format('truetype'); font-weight: 700; }}
@page {{ size: A4; margin: 0; }}
* {{ box-sizing: border-box; }}
html, body {{ margin: 0; padding: 0; background: #F0ECE9; }}
body {{ font-family: 'Carlito', Arial, sans-serif; color: #16242C; font-size: 11.5px; }}
.report-page {{ width: 210mm; height: 294mm; padding: 9mm 10mm 7mm; break-inside: avoid; background: #F9F6F4;
  overflow: hidden; position: relative; margin: 0 auto; print-color-adjust: exact;
  -webkit-print-color-adjust: exact; }}
.report-page + .report-page {{ break-before: page; page-break-before: always; }}
.num {{ font-variant-numeric: tabular-nums lining-nums; }}
.report-header {{ display: grid; grid-template-columns: 1fr auto; gap: 8mm; align-items: end;
  padding-bottom: 4mm; border-bottom: 6px solid #0A2A3A; }}
.report-brand {{ display: flex; gap: 3mm; align-items: center; }}
.report-brand img {{ width: 51px; height: 51px; object-fit: contain; }}
.report-brand strong {{ font-family: 'Caladea', Georgia, serif; font-size: 22px; color: #0A2A3A; display: block; }}
.report-brand .kicker {{ text-transform: uppercase; letter-spacing: .115em; font-size: 10px; color: #EE5D27; font-weight: 700; }}
.report-brand .period {{ font-size: 10px; color: #4E5D67; }}
.report-header-result {{ text-align: right; }}
.report-header-result span {{ display: block; font-size: 9px; text-transform: uppercase; letter-spacing: .12em; color: #4E5D67; }}
.report-header-result strong {{ font-family: 'Caladea', Georgia, serif; font-size: 25px; color: #0A2A3A; }}
.report-header-result small {{ display: block; font-size: 9px; color: #4E5D67; }}
.report-summary {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 3mm; margin: 4mm 0; }}
.report-summary div {{ background: #FEFDFD; border: 1px solid rgba(10,42,58,.14); padding: 3mm; }}
.report-summary span {{ display: block; font-size: 8.5px; text-transform: uppercase; letter-spacing: .1em; color: #4E5D67; }}
.report-summary strong {{ font-size: 15px; color: #0A2A3A; }}
.report-summary small {{ display: block; font-size: 8.5px; color: #4E5D67; }}
.report-grid {{ display: grid; grid-template-columns: 1.15fr .85fr; gap: 4mm; }}
.report-section h3 {{ font-size: 10px; text-transform: uppercase; letter-spacing: .1em; color: #0A2A3A; margin: 0 0 1mm; }}
.report-section .sub {{ font-size: 8.5px; color: #4E5D67; margin: 0 0 2mm; }}
.report-line {{ display: flex; justify-content: space-between; gap: 3mm; padding: 1.1mm 0; border-bottom: 1px dashed rgba(10,42,58,.14); }}
.report-line span {{ color: #16242C; }}
.report-line b {{ font-weight: 700; }}
.report-line.sub {{ padding-left: 4mm; color: #4E5D67; }}
.report-line.sub span {{ color: #4E5D67; }}
.report-line.total {{ border-bottom: 0; border-top: 1px solid #0A2A3A; margin-top: 1mm; padding-top: 1.6mm; font-weight: 700; }}
.report-line.highlight span {{ color: #EE5D27; font-weight: 700; }}
.report-note {{ font-size: 8.5px; color: #4E5D67; margin: 1mm 0 0; }}
.report-note-box {{ background: rgba(238,93,39,.08); border-left: 3px solid #EE5D27; padding: 2.5mm; margin-bottom: 3mm; }}
.report-note-box strong {{ display: block; font-size: 15px; color: #EE5D27; }}
.report-note-box span {{ font-size: 8.5px; color: #4E5D67; }}
.report-result-box {{ background: #0A2A3A; color: #FEFDFD; padding: 3mm; margin: 3mm 0; }}
.report-result-box span {{ font-size: 8.5px; text-transform: uppercase; letter-spacing: .1em; }}
.report-result-box strong {{ display: block; font-family: 'Caladea', Georgia, serif; font-size: 20px; }}
.report-result-box small {{ font-size: 8.5px; color: rgba(254,253,253,.7); }}
.report-health-total {{ display: flex; justify-content: space-between; align-items: baseline; margin-top: 1mm; }}
.report-health-total strong {{ color: #0A2A3A; }}
.report-health-total span {{ font-size: 8.5px; color: #4E5D67; }}
.report-reconciliation {{ margin-top: 4mm; border-top: 6px solid #0A2A3A; padding-top: 3mm; }}
.report-reconciliation .grid {{ display: grid; grid-template-columns: 1.2fr 1fr; gap: 6mm; }}
.report-footer {{ position: absolute; left: 10mm; right: 10mm; bottom: 7mm; border-top: 1px solid rgba(10,42,58,.14);
  padding-top: 2mm; display: flex; justify-content: space-between; gap: 6mm; font-size: 8px; color: #4E5D67; }}
.report-footer .notes {{ max-width: 70%; }}
.sales-kpis {{ display: grid; grid-template-columns: repeat(4, 1fr); gap: 3mm; margin: 4mm 0; }}
.sales-kpis div {{ background: #FEFDFD; border: 1px solid rgba(10,42,58,.14); padding: 3mm; }}
.sales-kpis span {{ display: block; font-size: 8.5px; text-transform: uppercase; letter-spacing: .1em; color: #4E5D67; }}
.sales-kpis strong {{ font-size: 15px; color: #0A2A3A; }}
.sales-highlight {{ display: flex; justify-content: space-between; gap: 4mm; background: #0A2A3A; color: #FEFDFD; padding: 3mm 4mm; margin-bottom: 4mm; }}
.sales-highlight span {{ display: block; font-size: 8.5px; text-transform: uppercase; letter-spacing: .1em; color: rgba(254,253,253,.72); }}
.sales-highlight strong {{ font-size: 15px; }}
.sales-columns {{ display: grid; grid-template-columns: 1.05fr .95fr; gap: 4mm; }}
table {{ width: 100%; border-collapse: collapse; font-size: 9.5px; }}
th {{ text-align: left; font-size: 8px; text-transform: uppercase; letter-spacing: .08em; color: #4E5D67;
  border-bottom: 1px solid #0A2A3A; padding: 1.4mm 1mm; }}
td {{ padding: 1.2mm 1mm; border-bottom: 1px dashed rgba(10,42,58,.14); }}
td.right, th.right {{ text-align: right; }}
tfoot td {{ border-top: 1px solid #0A2A3A; border-bottom: 0; font-weight: 700; }}
.group-name {{ display: block; }}
.group-track {{ display: block; height: 2px; background: rgba(10,42,58,.12); margin-top: 1mm; }}
.group-track i {{ display: block; height: 2px; background: #EE5D27; }}
.product-rank {{ color: #EE5D27; font-weight: 700; margin-right: 1.5mm; }}
.sales-method {{ position: absolute; left: 10mm; right: 10mm; bottom: 7mm; border-top: 1px solid rgba(10,42,58,.14);
  padding-top: 2mm; font-size: 7.8px; color: #4E5D67; }}
.sales-method strong {{ color: #0A2A3A; }}
"""


def _linha(rotulo: str, valor: float, classe: str = "", sinal: str = "") -> str:
    prefixo = f"{sinal} " if sinal else ""
    return (
        f'<div class="report-line {classe}"><span>{rotulo}</span>'
        f'<b class="num">{prefixo}{money(valor)}</b></div>'
    )


def _header(periodo: str, titulo: str, subtitulo: str, destaque_label: str = "",
            destaque_valor: str = "", destaque_sub: str = "") -> str:
    a = _assets()
    destaque = ""
    if destaque_label:
        destaque = (
            f'<div class="report-header-result"><span>{destaque_label}</span>'
            f'<strong class="num">{destaque_valor}</strong><small>{destaque_sub}</small></div>'
        )
    return f"""
<header class="report-header">
  <div class="report-brand">
    <img src="{a['logo']}" alt="">
    <div><strong>Lagoa Café</strong>
      <span class="kicker">{titulo}</span>
      <span class="period">{periodo} · {subtitulo}</span></div>
  </div>
  {destaque}
</header>"""


def pagina_resultado(analise: dict[str, Any]) -> str:
    f = analise["financial"]
    d = analise["dre"]
    c = analise["calculations"]
    ajustes = analise["adjustments"]
    periodo = analise["period"]
    saude = c["deductHealth"]

    receitas = (
        _linha("Dinheiro e Pix", f["available"]) +
        _linha("Cartões de crédito e débito", f["cards"]) +
        _linha("Receita operacional de vendas", f["sales"], "total")
    )
    despesas = (
        _linha("Impostos sobre vendas · Simples Nacional", f["taxes"], sinal="−") +
        _linha(
            f'Custos com mercadorias e matéria-prima',
            f["suppliers"],
            "highlight",
            sinal="−",
        ) +
        f'<p class="report-note">Inclui consumo interno dos sócios de {money(c["consumption"])}.</p>' +
        _linha("Despesas com pessoal", f["personnel"], sinal="−") +
        _linha("Despesas com ocupação", f["occupancy"], sinal="−") +
        _linha("Despesas administrativas", f["administrative"], sinal="−") +
        _linha("Despesas financeiras", f["financial"], sinal="−") +
        _linha("Despesas operacionais", f["operational"], sinal="−") +
        _linha("Manutenções", f["maintenance"], sinal="−") +
        _linha("Reposições", f["replacements"], sinal="−") +
        _linha("Total das despesas operacionais", f["operatingExpenses"], "total", sinal="−") +
        _linha("Resultado operacional", f["operatingResult"]) +
        _linha("Outras entradas · créditos de pessoa jurídica", f["otherIncome"], sinal="+") +
        _linha("Resultado operacional ajustado", f["adjustedOperatingResult"], "total")
    )
    saude_linha = _linha(
        "Plano de saúde dos sócios", c["healthDeduction"], sinal="−" if saude else ""
    )
    nao_operacionais = (
        _linha("Outras entradas não operacionais", f["nonoperationalIncome"], sinal="+") +
        _linha("Devolução de empréstimos, mútuos ou sócios", f["loans"], sinal="−") +
        _linha("Outras saídas não operacionais", f["otherNonoperational"], sinal="−") +
        ("" if saude else _linha("Plano de saúde dos sócios", f["health"], sinal="−")) +
        _linha("Saldo líquido não operacional", c["nonoperationalNet"], "total")
    )
    investimentos = (
        _linha("Aplicações financeiras", f["investments"], sinal="−") +
        _linha("Dividendos de sócios", f["dividends"], sinal="−")
    )

    consumo_box = f"""
<div class="report-section">
  <h3>Consumo interno</h3><p class="sub">Destaque do custo</p>
  <div class="report-note-box">
    <strong class="num">{money(c["consumption"])}</strong>
    <span>Valor já incluído nos custos de {money(f["suppliers"])}. Não é somado nem deduzido novamente.</span>
    <span>Demais custos com mercadorias e matéria-prima: {money(f["suppliers"] - c["consumption"])}.</span>
  </div>
</div>"""

    reconciliacao = f"""
<div class="report-reconciliation">
  <div class="grid">
    <div class="report-section">
      <h3>Reconciliação</h3>
      {_linha("Resultado ajustado da empresa", c["companyResult"])}
      {_linha("Saldo líquido não operacional", c["nonoperationalNet"], sinal="+")}
      {_linha("Aplicações financeiras", f["investments"], sinal="−")}
      {_linha("Dividendos de sócios", f["dividends"], sinal="−")}
      {_linha("Movimentação líquida do período", c["netMovement"], "total")}
    </div>
    <div class="report-section">
      <h3>Balanço do período</h3>
      {_linha("Saldo inicial", f["openingBalance"])}
      {_linha("Movimentação líquida", c["netMovement"], sinal="+")}
      {_linha("Saldo final", c["closingBalance"], "total")}
    </div>
  </div>
</div>"""

    fonte = analise.get("sourceText") or "valor revisado no extrato"
    notas = (
        f"Diferença de fornecedores/CV de {money(abs(c['supplierDifference']))}; "
        f"compras sem nota de {money(c['uninvoiced'])} ({fonte}); "
        f"resíduo de {money(abs(c['supplierResidual']))}. "
        f"Após as explicações de receita, consumo interno e compras sem nota, "
        f"resíduo global de {money(abs(c['globalResidual']))}."
    )

    return f"""
<section class="report-page report-page-result">
  {_header(periodo, "Relatório de resultado", "Regime de competência",
           "Resultado ajustado da empresa", money(c["companyResult"]),
           "Após o plano de saúde dos sócios" if saude else "Sem dedução do plano de saúde")}
  <div class="report-summary">
    <div><span>Receita operacional</span><strong class="num">{money(f["sales"])}</strong>
      <small>Dinheiro, Pix e cartões</small></div>
    <div><span>Resultado operacional ajustado</span>
      <strong class="num">{money(f["adjustedOperatingResult"])}</strong>
      <small>Inclui outras entradas de {money(f["otherIncome"])}</small></div>
    <div><span>Margem ajustada da empresa</span><strong class="num">{percent(c["margin"])}</strong>
      <small>Resultado ajustado ÷ receitas e outras entradas</small></div>
  </div>
  <div class="report-grid">
    <div>
      <section class="report-section"><h3>Receitas operacionais</h3><p class="sub">Receitas</p>{receitas}</section>
      <section class="report-section" style="margin-top:3mm"><h3>Despesas operacionais</h3>
        <p class="sub">Despesas</p>{despesas}</section>
    </div>
    <div>
      {consumo_box}
      <section class="report-section">
        <h3>Despesa dos sócios</h3><p class="sub">Custo da empresa</p>
        {saude_linha}
        <div class="report-health-total"><span>{'Fora das despesas operacionais' if saude else 'Não deduzido do resultado'}</span>
          <strong class="num">{money(c["healthDeduction"])}</strong></div>
      </section>
      <div class="report-result-box">
        <span>Resultado ajustado da empresa</span>
        <strong class="num">{money(c["companyResult"])}</strong>
        <small>{money(f["adjustedOperatingResult"])} − {money(c["healthDeduction"])}</small>
      </div>
      <section class="report-section"><h3>Não operacionais</h3><p class="sub">Fora do resultado</p>{nao_operacionais}</section>
      <section class="report-section" style="margin-top:3mm"><h3>Investimentos e distribuição</h3>{investimentos}</section>
    </div>
  </div>
  {reconciliacao}
  <footer class="report-footer">
    <div class="notes"><strong>Notas de conciliação:</strong> {notas}</div>
    <div class="source">Base: demonstrativo financeiro<br>Lagoa Café · {periodo}</div>
  </footer>
</section>"""


def pagina_vendas(analise: dict[str, Any]) -> str:
    vendas = analise.get("sales")
    if not vendas:
        return ""
    d = analise["dre"]
    grupos = vendas["groups"]
    produtos = vendas["products"][:10]
    total = vendas["total"]

    linhas_grupo = "".join(
        f'<tr><td><span class="group-name">{g["group"]}</span>'
        f'<span class="group-track"><i style="width:{min(100, g["share"]):.1f}%"></i></span></td>'
        f'<td class="right num">{money(g["total"])}</td>'
        f'<td class="right num">{percent(g["share"])}</td>'
        f'<td class="right num">{number(g["quantity"])}</td>'
        f'<td class="right num">{money(g["dailyAverage"])}</td></tr>'
        for g in grupos
    )
    linhas_produto = "".join(
        f'<tr><td><span class="product-rank">{indice:02d}</span>{item["product"]}</td>'
        f'<td class="right num">{money(item["total"])}</td>'
        f'<td class="right num">{number(item["quantity"])}</td></tr>'
        for indice, item in enumerate(produtos, start=1)
    )

    diferenca = vendas.get("dreDifference") or 0.0
    acima = diferenca >= 0

    return f"""
<section class="report-page report-sales">
  {_header(analise["period"], "Indicadores de vendas", "Relatório por produto",
           "Venda média diária", money(vendas["dailyAverage"]),
           f'{vendas["dayCount"]} dias com movimento')}
  <div class="sales-kpis">
    <div><span>Faturamento</span><strong class="num">{money(total)}</strong></div>
    <div><span>Itens vendidos</span><strong class="num">{number(vendas["quantity"])}</strong></div>
    <div><span>Itens por dia</span><strong class="num">{number(vendas["itemsPerDay"], 1)}</strong></div>
    <div><span>Grupos ativos</span><strong class="num">{number(vendas["groupCount"])}</strong></div>
  </div>
  <div class="sales-highlight">
    <div><span>Comparativo com a DRE</span><strong class="num">{money(d["revenue"])}</strong>
      <span>Receita bruta registrada na DRE</span></div>
    <div style="text-align:right"><span>{'Vendas acima da DRE' if acima else 'Vendas abaixo da DRE'}</span>
      <strong class="num">{money(abs(diferenca))}</strong>
      <span>Diferença absoluta entre as fontes</span></div>
  </div>
  <div class="sales-columns">
    <section>
      <h3 style="font-size:10px;text-transform:uppercase;letter-spacing:.1em;color:#0A2A3A">Desempenho por grupo</h3>
      <table><thead><tr><th>Grupo</th><th class="right">Faturamento</th><th class="right">%</th>
        <th class="right">Qtde.</th><th class="right">Média/dia</th></tr></thead>
        <tbody>{linhas_grupo}</tbody>
        <tfoot><tr><td>Total</td><td class="right num">{money(total)}</td>
          <td class="right num">100,0%</td><td class="right num">{number(vendas["quantity"])}</td>
          <td class="right num">{money(vendas["dailyAverage"])}</td></tr></tfoot></table>
    </section>
    <section>
      <h3 style="font-size:10px;text-transform:uppercase;letter-spacing:.1em;color:#0A2A3A">Principais produtos</h3>
      <table><thead><tr><th>Produto</th><th class="right">Faturamento</th><th class="right">Qtde.</th></tr></thead>
        <tbody>{linhas_produto}</tbody></table>
    </section>
  </div>
  <footer class="sales-method">
    <strong>Metodologia:</strong> a venda média diária considera somente os dias com movimento.
    O ticket médio por cliente não é apresentado porque o relatório não contém identificador único de cupom;
    a coluna "Total de vendas" representa registros por produto e não vendas únicas.
    Grupos sem classificação são mantidos como "Sem grupo informado".<br>
    <strong>Fonte:</strong> Relatório de vendas Cloudfy · {number(analise.get("salesRecords", 0))} linhas processadas.
  </footer>
</section>"""


def documento(analise: dict[str, Any]) -> str:
    paginas = [pagina_resultado(analise)]
    if analise.get("sales"):
        paginas.append(pagina_vendas(analise))
    return f"""<!doctype html>
<html lang="pt-BR"><head><meta charset="utf-8">
<title>Lagoa Café · Relatório de resultado {analise["period"]}</title>
<style>{_css()}</style></head>
<body>{''.join(paginas)}</body></html>"""
