"""Cálculos do Relatório de resultados (port fiel do protótipo, puro/testável)."""

from __future__ import annotations

import re
from datetime import date, datetime
from typing import Any

from app.modules.conciliador.relatorio.parsers import cents, clean_group, numeric

PURCHASE_CATEGORY = "02.03.01 Fornecedores"
SUGGESTION_MAX_DAYS = 45
SUGGESTION_TOLERANCE = 0.005


# ─── Datas ───────────────────────────────────────────────────────

def parse_date_br(value: Any) -> date | None:
    texto = str(value or "").strip()
    if not texto:
        return None
    for formato in ("%d/%m/%Y", "%d/%m/%y", "%Y-%m-%d"):
        try:
            return datetime.strptime(texto, formato).date()
        except ValueError:
            continue
    return None


def _dias_entre(inicio: date | None, fim: date | None) -> int:
    if not inicio or not fim:
        return 9999
    return abs((fim - inicio).days)


# ─── Núcleo ──────────────────────────────────────────────────────

def partner_consumption(
    clients: list[dict[str, Any]], socios: list[dict[str, str]] | None
) -> float:
    """Consumo interno: soma de "Total de vendas" dos clientes sócios."""
    codigos = {str(socio.get("codigo", "")).strip() for socio in (socios or [])}
    codigos.discard("")
    total = 0.0
    for registro in clients or []:
        codigo = str(registro.get("COD") or "").strip()
        if codigo in codigos:
            total += float(numeric(registro.get("TOTAL DE VENDAS")) or 0.0)
    return cents(total)


def calculations(
    financial: dict[str, Any],
    dre: dict[str, Any],
    *,
    consumption: float = 0.0,
    consumption_override: bool = False,
    auto_consumption: float = 0.0,
    has_consumption_sources: bool = False,
    uninvoiced: float = 0.0,
    uninvoiced_override: bool = False,
    deduct_health: bool = True,
    auto_uninvoiced: float = 0.0,
    has_purchase_sources: bool = False,
) -> dict[str, Any]:
    f = financial
    d = dre

    consumption_manual = max(0.0, float(consumption or 0.0))
    if has_consumption_sources and not consumption_override:
        consumption = cents(auto_consumption)
    else:
        consumption = consumption_manual
    uninvoiced_manual = max(0.0, float(uninvoiced or 0.0))
    if has_purchase_sources and not uninvoiced_override:
        uninvoiced_atual = cents(auto_uninvoiced)
    else:
        uninvoiced_atual = cents(uninvoiced_manual)

    health_deduction = cents(f["health"] if deduct_health else 0.0)
    company_result = cents(f["adjustedOperatingResult"] - health_deduction)
    nonoperational_net = cents(
        f["nonoperationalIncome"]
        - f["loans"]
        - f["otherNonoperational"]
        - (0.0 if deduct_health else f["health"])
    )
    net_movement = cents(
        company_result + nonoperational_net - f["investments"] - f["dividends"]
    )

    revenue_difference = cents(d["revenue"] - f["sales"] - f["otherIncome"])
    supplier_difference = cents(f["suppliers"] - d["cv"])
    final_difference = cents(d["finalResult"] - f["reportedNet"])

    revenue_residual = cents(revenue_difference - consumption - d["fees"])
    supplier_residual = cents(supplier_difference - uninvoiced_atual)
    global_residual = cents(final_difference - consumption - uninvoiced_atual)

    revenue_base = cents(f["sales"] + f["otherIncome"])
    margin = (company_result / revenue_base * 100) if revenue_base else 0.0

    return {
        "consumption": consumption,
        "consumptionManual": consumption_manual,
        "autoConsumption": cents(auto_consumption),
        "uninvoiced": uninvoiced_atual,
        "uninvoicedManual": uninvoiced_manual,
        "autoUninvoiced": cents(auto_uninvoiced),
        "deductHealth": bool(deduct_health),
        "healthDeduction": health_deduction,
        "companyResult": company_result,
        "nonoperationalNet": nonoperational_net,
        "netMovement": net_movement,
        "revenueDifference": revenue_difference,
        "supplierDifference": supplier_difference,
        "finalDifference": final_difference,
        "revenueResidual": revenue_residual,
        "supplierResidual": supplier_residual,
        "globalResidual": global_residual,
        "revenueBase": revenue_base,
        "margin": margin,
        "closingBalance": cents(f["openingBalance"] + net_movement),
    }


def reconciliation_status(residual: float) -> tuple[str, str]:
    """(rótulo da pill, chave de cor) — mesmas tolerâncias do protótipo."""
    absoluto = abs(float(residual or 0.0))
    if absoluto < 0.01:
        return "Conciliado", "ok"
    if absoluto < 500:
        return "Quase conciliado", "warning"
    return "Em revisão", "danger"


# ─── Vendas ──────────────────────────────────────────────────────

def sales_metrics(records: list[dict[str, Any]], dre_revenue: float | None = None) -> dict[str, Any]:
    total = 0.0
    quantity = 0.0
    dias: set[str] = set()
    grupos: dict[str, dict[str, Any]] = {}
    produtos: dict[str, dict[str, Any]] = {}

    for registro in records:
        valor = numeric(registro.get("TOTAL")) or 0.0
        qtde = numeric(registro.get("QTDE. TOTAL")) or 0.0
        total += float(valor)
        quantity += float(qtde)

        data_registro = str(registro.get("DATA") or "").strip()
        if data_registro:
            dias.add(data_registro)

        grupo = clean_group(registro.get("GRUPOS DE PRODUTO"))
        atual = grupos.setdefault(grupo, {"group": grupo, "total": 0.0, "quantity": 0.0})
        atual["total"] += float(valor)
        atual["quantity"] += float(qtde)

        produto = str(registro.get("PRODUTO") or "Produto não informado").strip()
        chave = f"{registro.get('COD.') or ''}|{produto}"
        item = produtos.setdefault(
            chave, {"key": chave, "product": produto, "total": 0.0, "quantity": 0.0}
        )
        item["total"] += float(valor)
        item["quantity"] += float(qtde)

    total = cents(total)
    day_count = len(dias) or 1
    lista_grupos = []
    for grupo in grupos.values():
        grupo["total"] = cents(grupo["total"])
        grupo["quantity"] = cents(grupo["quantity"])
        grupo["share"] = (grupo["total"] / total * 100) if total else 0.0
        grupo["dailyAverage"] = cents(grupo["total"] / day_count)
        lista_grupos.append(grupo)
    lista_grupos.sort(key=lambda item: item["total"], reverse=True)

    lista_produtos = []
    for produto in produtos.values():
        produto["total"] = cents(produto["total"])
        produto["quantity"] = cents(produto["quantity"])
        lista_produtos.append(produto)
    lista_produtos.sort(key=lambda item: item["total"], reverse=True)

    dre_difference = (
        cents(total - float(dre_revenue)) if dre_revenue is not None else None
    )
    return {
        "total": total,
        "quantity": cents(quantity),
        "dayCount": day_count,
        "dailyAverage": cents(total / day_count),
        "itemsPerDay": quantity / day_count,
        "groups": lista_grupos,
        "products": lista_produtos,
        "groupCount": len(lista_grupos),
        "productCount": len(lista_produtos),
        "dreDifference": dre_difference,
    }


# ─── Compras sem nota ────────────────────────────────────────────

def _normalizar_documento(value: Any) -> str:
    """Documento comparável: sem espaço, maiúsculo e sem sufixo ``-N``."""
    texto = re.sub(r"\s+", "", str(value or "").upper())
    return re.sub(r"-\d+$", "", texto).strip()


def build_invoices(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    notas: list[dict[str, Any]] = []
    for indice, registro in enumerate(records):
        valor = numeric(registro.get("VALOR TOTAL")) or 0.0
        notas.append(
            {
                "index": indice,
                "date": str(registro.get("DATA DA COMPRA") or "").strip(),
                "supplier": " ".join(str(registro.get("FORNECEDOR") or "").split()),
                "amount": cents(abs(float(valor))),
                "document": str(registro.get("DOCUMENTO") or "").strip(),
                "doc": _normalizar_documento(registro.get("DOCUMENTO")),
                "used": False,
            }
        )
    return notas


def purchase_matching(
    transactions: list[dict[str, Any]],
    invoices: list[dict[str, Any]],
    estados: dict[str, str] | None = None,
) -> list[dict[str, Any]]:
    """Cruza lançamentos de fornecedores com notas de entrada.

    Classificação (híbrida, nesta ordem):

    1. ``matched`` — documento normalizado encontra uma única nota livre.
    2. ``suggested`` — uma única nota livre com o mesmo valor (±R$ 0,005) a até
       45 dias; a nota é reservada para não ser sugerida a dois lançamentos.
    3. ``pending`` — documento ambíguo ou mais de uma nota candidata.
    4. ``suggested_without`` — nenhuma nota com o mesmo valor (contando só as
       notas ainda não vinculadas): candidato automático a "sem nota".

    ``estados`` permite preservar decisões humanas: ``{"<id>": "without"}``.
    """
    estados = estados or {}
    compras: list[dict[str, Any]] = []
    for indice, registro in enumerate(transactions):
        categoria = str(registro.get("CATEGORIA") or "").strip()
        valor = numeric(registro.get("VALOR"))
        if categoria != PURCHASE_CATEGORY or valor is None or float(valor) >= 0:
            continue
        compras.append(
            {
                "id": indice,
                "date": str(registro.get("DATA") or "").strip(),
                "description": " ".join(str(registro.get("DESCRICAO") or "").split()),
                "document": str(registro.get("NR. DOC.") or "").strip(),
                "doc": _normalizar_documento(registro.get("NR. DOC.")),
                "amount": cents(abs(float(valor))),
                "account": str(registro.get("CONTA BANCARIA") or "").strip(),
                "status": "pending",
                "invoiceIndex": None,
                "suggestion": None,
                "candidates": [],
                "docAmbiguous": False,
            }
        )

    # 1) casamento exato por documento
    por_documento: dict[str, list[dict[str, Any]]] = {}
    for nota in invoices:
        if nota["doc"]:
            por_documento.setdefault(nota["doc"], []).append(nota)
    for compra in compras:
        candidatos = [nota for nota in por_documento.get(compra["doc"], []) if not nota["used"]]
        if len(candidatos) == 1:
            nota = candidatos[0]
            nota["used"] = True
            compra["status"] = "matched"
            compra["invoiceIndex"] = nota["index"]
        elif len(candidatos) > 1:
            compra["docAmbiguous"] = True

    # 2) sugestão por valor + janela de 45 dias (notas já vinculadas ficam fora)
    for compra in compras:
        if compra["status"] != "pending":
            continue
        data_compra = parse_date_br(compra["date"])
        candidatos = [
            nota
            for nota in invoices
            if not nota["used"]
            and abs(nota["amount"] - compra["amount"]) < SUGGESTION_TOLERANCE
            and _dias_entre(parse_date_br(nota["date"]), data_compra) <= SUGGESTION_MAX_DAYS
        ]
        compra["candidates"] = [nota["index"] for nota in candidatos]
        if len(candidatos) == 1:
            nota = candidatos[0]
            nota["used"] = True  # reserva 1:1: não sugerir a mesma nota duas vezes
            compra["status"] = "suggested"
            compra["suggestion"] = nota["index"]
        elif candidatos:
            compra["status"] = "pending"
        elif compra["docAmbiguous"]:
            compra["status"] = "pending"
        else:
            compra["status"] = "suggested_without"

    # 3) decisões humanas por cima
    for compra in compras:
        decisao = estados.get(str(compra["id"]))
        if decisao == "without":
            compra["status"] = "without"
            compra["invoiceIndex"] = None
        elif decisao == "ignored":
            compra["status"] = "ignored"
            compra["invoiceIndex"] = None
        elif decisao == "link" and compra["suggestion"] is not None:
            compra["status"] = "matched"
            compra["invoiceIndex"] = compra["suggestion"]
        elif decisao == "restore":
            if compra["suggestion"] is not None:
                compra["status"] = "suggested"
            elif compra["candidates"] or compra["docAmbiguous"]:
                compra["status"] = "pending"
            else:
                compra["status"] = "suggested_without"
            compra["invoiceIndex"] = None

    return compras


def auto_uninvoiced_total(compras: list[dict[str, Any]]) -> float:
    """Só o que o usuário confirmou como sem nota."""
    return cents(sum(compra["amount"] for compra in compras if compra["status"] == "without"))


def suggested_without_total(compras: list[dict[str, Any]]) -> float:
    """Valor dos lançamentos que o cruzamento sugere como sem nota (não soma)."""
    return cents(
        sum(compra["amount"] for compra in compras if compra["status"] == "suggested_without")
    )


def supplier_extract_total(compras: list[dict[str, Any]]) -> float:
    return cents(sum(compra["amount"] for compra in compras))


def purchase_summary(compras: list[dict[str, Any]]) -> dict[str, int]:
    resumo = {
        "pending": 0,
        "suggested": 0,
        "suggested_without": 0,
        "matched": 0,
        "without": 0,
        "ignored": 0,
    }
    for compra in compras:
        resumo[compra["status"]] = resumo.get(compra["status"], 0) + 1
    return resumo


# ─── Alertas de qualidade ────────────────────────────────────────

def quality_alerts(analysis: dict[str, Any]) -> list[dict[str, Any]]:
    from app.modules.conciliador.relatorio.formatting import money

    financeiro = analysis["financial"]
    vendas = analysis.get("sales")
    compras = analysis.get("purchases") or []
    resumo = analysis.get("purchaseSummary") or {}
    calculos = analysis["calculations"]
    alertas: list[dict[str, Any]] = []

    if vendas and vendas.get("dreDifference") is not None and abs(vendas["dreDifference"]) >= 0.01:
        alertas.append(
            {
                "level": "warning",
                "title": "Vendas × receita bruta da DRE",
                "text": f"{money(vendas['total'])} no relatório de vendas contra "
                f"{money(analysis['dre']['revenue'])} na DRE.",
                "value": abs(vendas["dreDifference"]),
            }
        )

    extrato_total = analysis.get("supplierExtractTotal")
    if extrato_total:
        if abs(extrato_total - financeiro["suppliers"]) >= 0.01:
            alertas.append(
                {
                    "level": "warning",
                    "title": "Fornecedores no extrato × demonstrativo",
                    "text": f"{money(extrato_total)} no extrato contra "
                    f"{money(financeiro['suppliers'])} no demonstrativo. "
                    "Revise a competência antes de concluir.",
                    "value": abs(extrato_total - financeiro["suppliers"]),
                }
            )

    pendentes = int(resumo.get("pending", 0)) + int(resumo.get("suggested", 0))
    sugeridas_sem_nota = int(resumo.get("suggested_without", 0))
    if compras and (pendentes or sugeridas_sem_nota):
        partes = []
        if pendentes:
            partes.append(f"{pendentes} pendentes ou sugeridos para vínculo")
        if sugeridas_sem_nota:
            partes.append(
                f"{sugeridas_sem_nota} sugeridos sem nota "
                f"({money(calculos.get('suggestedWithout', 0.0))})"
            )
        alertas.append(
            {
                "level": "warning",
                "title": "Revisão de compras sem nota",
                "text": "; ".join(partes)
                + f"; {money(calculos['autoUninvoiced'])} confirmados como sem nota.",
                "value": calculos["autoUninvoiced"],
            }
        )

    if not compras and not vendas:
        alertas.append(
            {
                "level": "info",
                "title": "Sem fontes complementares",
                "text": "Importe vendas, extrato e notas para ampliar os alertas de qualidade.",
                "value": None,
            }
        )
    return alertas
