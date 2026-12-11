"""Parsers puros dos XLSX do Relatório de resultados.

Port fiel de ``app-relatorio/app.js`` (protótipo Lagoa Café): mesma limpeza de
rótulo, mesmo leitor de número e mesma detecção de layout. Sem I/O de rede.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

KIND_LABELS = {
    "financial": "Financeiro",
    "dre": "DRE",
    "sales": "Vendas",
    "transactions": "Extrato",
    "invoices": "Notas de entrada",
}

_FÓRMULA_RE = re.compile(r'^=+\s*"')
_PARENTESES_RE = re.compile(r"[()]")
_NUMERO_RE = re.compile(r"[^\d,.()-]")

DRE_LABELS = {
    "revenue": "(+) RECEITA BRUTA",
    "cv": "(-) CV",
    "fees": "(-) DESPESAS OPERACIONAIS - VENDAS",
    "operatingResult": "(=) LUCRO OU PREJUIZO LIQUIDO",
    "finalResult": "(=) RESULTADO OPERACIONAL",
}

FINANCIAL_LABELS = {
    "available": "01.01 DISPONIVEIS",
    "cards": "01.02 CARTOES",
    "otherIncome": "01.98 OUTRAS ENTRADAS",
    "nonoperationalIncome": "01.99 ENOP - ENTRADAS NAO OPERACIONAIS",
    "openingBalance": "Saldo inicial",
    "reportedNet": "Lucro/prejuízo",
    "reportedClosing": "Saldo final",
    "health": "02.99.07 Plano de Saude",
    "investments": "02.99.03 Aplicacoes Financeiras",
    "loans": "02.99.05 Devolucao Emprestimos Mutuo / Socios",
    "dividends": "02.99.06 Dividendos de Socios",
    "otherNonoperational": "02.99.99 Outras Saidas Nao Operacionais",
    "taxes": "02.02 IMPOSTOS S/ VENDAS",
    "suppliers": "02.03 CUSTOS C/ MERCADORIAS",
    "personnel": "02.04 DESPESAS C/ PESSOAL",
    "occupancy": "02.05 DESPESAS C/ OCUPACAO",
    "administrative": "02.06 DESPESAS ADMINISTRATIVAS",
    "financial": "02.07 DESPESAS FINANCEIRAS",
    "operational": "02.08 DESPESAS OPERACIONAIS",
    "maintenance": "02.11 DESPESAS C/ MANUTENCOES",
    "replacements": "02.12 REPOSICOES",
}

EXPENSE_KEYS = (
    "taxes",
    "suppliers",
    "personnel",
    "occupancy",
    "administrative",
    "financial",
    "operational",
    "maintenance",
    "replacements",
)

# Contas com sinal preservado (não passam por absolute()).
SIGNED_KEYS = ("openingBalance", "reportedNet", "reportedClosing")


class LayoutError(ValueError):
    """Layout divergente do esperado; a mensagem vai para a tela."""


@dataclass
class TabularReport:
    kind: str
    file_name: str
    period: str = ""
    headers: list[str] = field(default_factory=list)
    rows: list[dict[str, Any]] = field(default_factory=list)
    records: list[dict[str, Any]] = field(default_factory=list)

    def has(self, label: str) -> bool:
        alvo = normalize(label)
        return any(row["norm"] == alvo and row["value"] is not None for row in self.rows)

    def get(self, label: str, ocorrencia: int = 0) -> float | None:
        alvo = normalize(label)
        achados = [row for row in self.rows if row["norm"] == alvo and row["value"] is not None]
        if len(achados) <= ocorrencia:
            return None
        return achados[ocorrencia]["value"]

    def required(self, label: str) -> float:
        valor = self.get(label)
        if valor is None:
            raise LayoutError(f"Conta não encontrada em {self.file_name}: {label}")
        return valor


# ─── Helpers numéricos ────────────────────────────────────────────

def cents(value: Any) -> float:
    """Arredonda em centavos com half-up (o JS usa Math.round)."""
    try:
        numero = Decimal(str(value if value is not None else 0))
    except Exception:
        return 0.0
    return float(numero.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def absolute(value: Any) -> float:
    try:
        return abs(float(value or 0))
    except (TypeError, ValueError):
        return 0.0


def normalize(value: Any) -> str:
    texto = str(value if value is not None else "")
    texto = _FÓRMULA_RE.sub("", texto)
    if texto.endswith('"'):
        texto = texto[:-1]
    texto = unicodedata.normalize("NFD", texto)
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(texto.split()).strip().upper()


def numeric(value: Any) -> float | None:
    if isinstance(value, bool):
        return float(value)
    if isinstance(value, (int, float)):
        return float(value)
    if value is None:
        return None
    texto = _NUMERO_RE.sub("", str(value).replace("R$", "").replace("\u00a0", "").replace(" ", ""))
    if not texto:
        return None
    negativo = texto.startswith("(") and texto.endswith(")")
    texto = _PARENTESES_RE.sub("", texto)
    if "," in texto and "." in texto:
        texto = texto.replace(".", "").replace(",", ".")
    elif "," in texto:
        texto = texto.replace(",", ".")
    try:
        numero = float(texto)
    except ValueError:
        return None
    return -numero if negativo else numero


def clean_group(value: Any) -> str:
    """``(1.1) MV | SALGADOS`` → ``SALGADOS`` (mesma regex do protótipo)."""
    texto = str(value or "Sem grupo informado")
    texto = re.sub(r"^\([^)]*\)\s*(?:MV\s*\|\s*|\|\s*)", "", texto, flags=re.IGNORECASE)
    return texto.strip() or "Sem grupo informado"


# ─── Leitura da planilha ──────────────────────────────────────────

def read_matrix(path: str) -> list[list[Any]]:
    """Primeira planilha do XLSX como matriz crua (mesmo pipeline do SheetJS)."""
    import openpyxl

    workbook = openpyxl.load_workbook(path, data_only=True, read_only=True)
    try:
        worksheet = workbook.worksheets[0]
        return [list(linha) for linha in worksheet.iter_rows(values_only=True)]
    finally:
        workbook.close()


def records_from_matrix(matrix: list[list[Any]]) -> tuple[list[str], list[dict[str, Any]]]:
    if not matrix:
        return [], []
    headers = [normalize(celula) for celula in matrix[0]]
    registros: list[dict[str, Any]] = []
    for linha in matrix[1:]:
        if all(celula in (None, "") for celula in linha):
            continue
        registro: dict[str, Any] = {}
        for indice, chave in enumerate(headers):
            if not chave or indice >= len(linha):
                continue
            registro[chave] = linha[indice]
        if registro:
            registros.append(registro)
    return headers, registros


def parse_matrix(matrix: list[list[Any]], file_name: str, expected_kind: str | None = None) -> TabularReport:
    if not matrix:
        raise LayoutError(f"O relatório {file_name} está vazio ou fora do formato tabular.")

    rows: list[dict[str, Any]] = []
    for indice, linha in enumerate(matrix[1:], start=2):
        bruto = linha[0] if linha else None
        rotulo = str(bruto if bruto is not None else "")
        rotulo = _FÓRMULA_RE.sub("", rotulo)
        if rotulo.endswith('"'):
            rotulo = rotulo[:-1]
        rotulo = rotulo.strip()
        norm = normalize(rotulo)
        if not norm:
            continue
        valor = numeric(linha[1]) if len(linha) > 1 else None
        rows.append({"label": rotulo, "norm": norm, "value": valor, "row": indice})

    period = ""
    if matrix and len(matrix[0]) > 1 and matrix[0][1] not in (None, ""):
        period = str(matrix[0][1]).strip()

    report = TabularReport(kind="", file_name=file_name, period=period, rows=rows)
    headers, registros = records_from_matrix(matrix)
    report.headers = headers
    report.records = registros

    tipo = expected_kind or ""
    if report.has("(+) RECEITA BRUTA") and report.has("(=) LUCRO OU PREJUIZO LIQUIDO"):
        tipo = "dre"
    if report.has("01 RECEITAS") and report.has("02 DESPESAS") and report.has("Saldo inicial"):
        tipo = "financial"

    if expected_kind in ("financial", "dre") and tipo and tipo != expected_kind:
        achado = "demonstrativo financeiro" if tipo == "financial" else "DRE"
        raise LayoutError(f"Arquivo invertido ou inválido: {file_name} contém {achado}.")

    report.kind = tipo or (expected_kind or "")
    return report


# ─── Extrações ────────────────────────────────────────────────────

def extract_financial(report: TabularReport) -> dict[str, Any]:
    dados: dict[str, Any] = {}
    for campo, rotulo in FINANCIAL_LABELS.items():
        valor = report.required(rotulo)
        dados[campo] = valor if campo in SIGNED_KEYS else absolute(valor)
    dados["sales"] = cents(dados["available"] + dados["cards"])
    dados["operatingExpenses"] = cents(sum(dados[chave] for chave in EXPENSE_KEYS))
    dados["operatingResult"] = cents(dados["sales"] - dados["operatingExpenses"])
    dados["adjustedOperatingResult"] = cents(dados["operatingResult"] + dados["otherIncome"])
    return dados


def extract_dre(report: TabularReport) -> dict[str, Any]:
    # Nomes do protótipo: "operatingResult" lê LUCRO OU PREJUIZO LIQUIDO e
    # "finalResult" lê RESULTADO OPERACIONAL. Mantido de propósito.
    return {
        "revenue": absolute(report.required(DRE_LABELS["revenue"])),
        "cv": absolute(report.required(DRE_LABELS["cv"])),
        "fees": absolute(report.required(DRE_LABELS["fees"])),
        "operatingResult": report.required(DRE_LABELS["operatingResult"]),
        "finalResult": report.required(DRE_LABELS["finalResult"]),
    }


def parse_sales(report: TabularReport) -> None:
    exigidos = ("PRODUTO", "TOTAL", "DATA")
    faltando = [chave for chave in exigidos if chave not in report.headers]
    if faltando:
        raise LayoutError(f"{report.file_name} não segue o layout do relatório de vendas.")


def parse_transactions(report: TabularReport) -> None:
    exigidos = ("DESCRICAO", "CATEGORIA", "VALOR")
    faltando = [chave for chave in exigidos if chave not in report.headers]
    if faltando:
        raise LayoutError(f"{report.file_name} não segue o layout do extrato financeiro.")


def parse_clients(report: TabularReport) -> None:
    exigidos = ("COD", "NOME DO CLIENTE", "TOTAL DE VENDAS")
    faltando = [chave for chave in exigidos if chave not in report.headers]
    if faltando:
        raise LayoutError(f"{report.file_name} não segue o layout de vendas por cliente.")


def parse_invoices(report: TabularReport) -> None:
    exigidos = ("DATA DA COMPRA", "DOCUMENTO", "VALOR TOTAL")
    faltando = [chave for chave in exigidos if chave not in report.headers]
    if faltando:
        raise LayoutError(f"{report.file_name} não segue o layout das notas de entrada.")


def load_report(path: str, file_name: str, kind: str) -> TabularReport:
    report = parse_matrix(read_matrix(path), file_name, kind)
    if kind == "sales":
        parse_sales(report)
    elif kind == "transactions":
        parse_transactions(report)
    elif kind == "invoices":
        parse_invoices(report)
    elif kind == "clients":
        parse_clients(report)
    elif kind == "financial":
        extract_financial(report)  # valida rótulos já na importação
    elif kind == "dre":
        extract_dre(report)
    return report
