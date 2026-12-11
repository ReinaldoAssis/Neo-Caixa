"""Orquestra importação, análise e persistência do Relatório de resultados."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from app.core.logger import logger
from app.modules.conciliador.relatorio import metrics, parsers
from app.modules.conciliador.relatorio.formatting import money

TABLE = "relatorios"

DEFAULT_AJUSTES = {
    "consumption": 0.0,
    "consumptionOverride": False,
    "uninvoiced": 0.0,
    "uninvoicedOverride": False,
    "deductHealth": True,
}


def chave_periodo(data_ini: date, data_fim: date) -> str:
    if (data_ini.year, data_ini.month) == (data_fim.year, data_fim.month):
        return data_ini.strftime("%Y-%m")
    return f"{data_ini.isoformat()}_{data_fim.isoformat()}"


def _iso(valor: date | None) -> str | None:
    return valor.isoformat() if valor else None


def _doc_id(doc: dict[str, Any]) -> str:
    bruto = getattr(doc, "doc_id", None)
    if bruto is None:
        bruto = doc.get("doc_id") or doc.get("id")
    return str(bruto) if bruto is not None else ""


def montar_documento(
    relatorios: dict[str, Any],
    data_ini: date,
    data_fim: date,
) -> dict[str, Any]:
    """Converte as fontes baixadas no documento persistido (leve)."""
    financeiro = parsers.extract_financial(relatorios["financial"])
    dre = parsers.extract_dre(relatorios["dre"])

    vendas = None
    vendas_linhas = 0
    if relatorios.get("sales") is not None:
        vendas = metrics.sales_metrics(relatorios["sales"].records, dre["revenue"])
        vendas_linhas = len(relatorios["sales"].records)

    notas = (
        metrics.build_invoices(relatorios["invoices"].records)
        if relatorios.get("invoices") is not None
        else []
    )
    transacoes = (
        relatorios["transactions"].records
        if relatorios.get("transactions") is not None
        else []
    )
    compras = metrics.purchase_matching(transacoes, notas) if notas or transacoes else []
    clientes = (
        relatorios["clients"].records if relatorios.get("clients") is not None else []
    )
    tem_fontes_compra = bool(
        relatorios.get("transactions") is not None and relatorios.get("invoices") is not None
    )

    return {
        "key": chave_periodo(data_ini, data_fim),
        "data_ini": data_ini.isoformat(),
        "data_fim": data_fim.isoformat(),
        "period": relatorios["financial"].period or chave_periodo(data_ini, data_fim),
        "financial": financeiro,
        "dre": dre,
        "sales": vendas,
        "salesRecords": vendas_linhas,
        "purchases": compras,
        "invoices": notas,
        "clients": clientes,
        "hasConsumptionSources": relatorios.get("clients") is not None,
        "hasPurchaseSources": tem_fontes_compra,
        "supplierExtractTotal": metrics.supplier_extract_total(compras) if compras else 0.0,
        "ajustes": dict(DEFAULT_AJUSTES),
        "criado_em": datetime.now().isoformat(timespec="seconds"),
        "fontes": {
            kind: {
                "fileName": relatorios[kind].file_name,
                "linhas": len(relatorios[kind].records or relatorios[kind].rows),
            }
            for kind in ("financial", "dre", "sales", "transactions", "invoices", "clients")
            if relatorios.get(kind) is not None
        },
        "erros": dict(relatorios.get("erros") or {}),
    }


def analisar(doc: dict[str, Any], socios: list[dict[str, str]] | None = None) -> dict[str, Any]:
    ajustes = dict(DEFAULT_AJUSTES, **(doc.get("ajustes") or {}))
    compras = [dict(compra) for compra in (doc.get("purchases") or [])]
    notas = doc.get("invoices") or []
    for compra in compras:
        indice = compra.get("suggestion")
        compra["suggestionNote"] = (
            dict(notas[indice])
            if isinstance(indice, int) and 0 <= indice < len(notas)
            else None
        )
    auto_uninvoiced = metrics.auto_uninvoiced_total(compras)
    sugeridas_sem_nota = metrics.suggested_without_total(compras)
    auto_consumo = metrics.partner_consumption(doc.get("clients") or [], socios)

    calculos = metrics.calculations(
        doc["financial"],
        doc["dre"],
        consumption=ajustes["consumption"],
        consumption_override=bool(ajustes["consumptionOverride"]),
        auto_consumption=auto_consumo,
        has_consumption_sources=bool(doc.get("hasConsumptionSources")) and bool(socios),
        uninvoiced=ajustes["uninvoiced"],
        uninvoiced_override=bool(ajustes["uninvoicedOverride"]),
        deduct_health=bool(ajustes["deductHealth"]),
        auto_uninvoiced=auto_uninvoiced,
        has_purchase_sources=bool(doc.get("hasPurchaseSources")),
    )
    calculos["suggestedWithout"] = sugeridas_sem_nota
    pilula, tom = metrics.reconciliation_status(calculos["globalResidual"])

    analise = {
        "key": doc["key"],
        "period": doc.get("period") or doc["key"],
        "dataIni": doc.get("data_ini"),
        "dataFim": doc.get("data_fim"),
        "financial": doc["financial"],
        "dre": doc["dre"],
        "calculations": calculos,
        "revenueBase": calculos["revenueBase"],
        "margin": calculos["margin"],
        "residuals": {
            "revenue": calculos["revenueResidual"],
            "supplier": calculos["supplierResidual"],
            "global": calculos["globalResidual"],
        },
        "status": {"label": pilula, "tone": tom},
        "sales": doc.get("sales"),
        "salesRecords": doc.get("salesRecords", 0),
        "purchases": compras,
        "clients": doc.get("clients") or [],
        "partnerConsumption": auto_consumo,
        "hasConsumptionSources": bool(doc.get("hasConsumptionSources")),
        "hasPurchaseSources": bool(doc.get("hasPurchaseSources")),
        "suggestedWithoutTotal": sugeridas_sem_nota,
        "purchaseSummary": metrics.purchase_summary(compras) if compras else {},
        "supplierExtractTotal": doc.get("supplierExtractTotal", 0.0),
        "adjustments": ajustes,
        "fontes": doc.get("fontes") or {},
        "erros": doc.get("erros") or {},
        "sourceText": (
            "valor revisado no extrato"
            if doc.get("hasPurchaseSources") and not ajustes["uninvoicedOverride"]
            else "valor manual"
        ),
        "criadoEm": doc.get("criado_em"),
    }
    analise["quality"] = metrics.quality_alerts(analise)
    return analise


# ─── Persistência ────────────────────────────────────────────────

def salvar(database, doc: dict[str, Any]) -> dict[str, Any]:
    existentes = database.search(TABLE, {"key": doc["key"]})
    if existentes:
        doc_id = _doc_id(existentes[0])
        database.update(TABLE, doc_id, doc)
        return doc
    database.insert(TABLE, doc)
    return doc


def carregar(database, key: str | None = None) -> dict[str, Any] | None:
    if key:
        achados = database.search(TABLE, {"key": key})
        return achados[0] if achados else None
    docs = database.all(TABLE)
    if not docs:
        return None
    docs.sort(key=lambda item: str(item.get("criado_em", "")), reverse=True)
    return docs[0]


def atualizar_ajustes(database, key: str, patch: dict[str, Any]) -> dict[str, Any]:
    doc = carregar(database, key)
    if not doc:
        raise KeyError("Periodo nao importado.")
    ajustes = dict(DEFAULT_AJUSTES, **(doc.get("ajustes") or {}))
    if "consumption" in patch:
        ajustes["consumption"] = max(0.0, float(patch.get("consumption") or 0))
        ajustes["consumptionOverride"] = True
    if "consumptionOverride" in patch and not patch["consumptionOverride"]:
        ajustes["consumptionOverride"] = False
    if "uninvoiced" in patch:
        ajustes["uninvoiced"] = max(0.0, float(patch.get("uninvoiced") or 0))
        ajustes["uninvoicedOverride"] = True
    if "uninvoicedOverride" in patch and not patch["uninvoicedOverride"]:
        ajustes["uninvoicedOverride"] = False
    if "deductHealth" in patch:
        ajustes["deductHealth"] = bool(patch["deductHealth"])
    doc["ajustes"] = ajustes
    salvar(database, doc)
    return analisar(doc)


def acao_compra(database, key: str, purchase_id: int, acao: str) -> dict[str, Any]:
    doc = carregar(database, key)
    if not doc:
        raise KeyError("Periodo nao importado.")
    compras = doc.get("purchases") or []
    alvo = next((item for item in compras if int(item["id"]) == int(purchase_id)), None)
    if alvo is None:
        raise KeyError("Lancamento nao encontrado.")

    if acao == "without":
        alvo["status"] = "without"
    elif acao == "ignored":
        alvo["status"] = "ignored"
    elif acao == "link":
        if alvo.get("suggestion") is None:
            raise ValueError("Lancamento sem sugestao de nota.")
        alvo["status"] = "matched"
        alvo["invoiceIndex"] = alvo["suggestion"]
    elif acao == "restore":
        if alvo.get("suggestion") is not None:
            alvo["status"] = "suggested"
        elif alvo.get("candidates") or alvo.get("docAmbiguous"):
            alvo["status"] = "pending"
        else:
            alvo["status"] = "suggested_without"
        alvo["invoiceIndex"] = None
    else:
        raise ValueError("Acao invalida.")

    doc["purchases"] = compras
    salvar(database, doc)
    return analisar(doc)


def listar_periodos(database) -> list[dict[str, Any]]:
    docs = database.all(TABLE)
    docs.sort(key=lambda item: str(item.get("criado_em", "")), reverse=True)
    return [
        {
            "key": doc.get("key"),
            "period": doc.get("period"),
            "dataIni": doc.get("data_ini"),
            "dataFim": doc.get("data_fim"),
            "criadoEm": doc.get("criado_em"),
        }
        for doc in docs
    ]


def resumo_importacao(analise: dict[str, Any]) -> str:
    return (
        f"{analise['period']}: resultado ajustado de "
        f"{money(analise['calculations']['companyResult'])}"
    )
