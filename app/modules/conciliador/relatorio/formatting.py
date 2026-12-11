"""Formatação pt-BR do relatório (mesmo resultado do Intl do protótipo)."""

from __future__ import annotations

from typing import Any


def _numero(value: Any, digits: int = 0) -> str:
    try:
        numero = float(value or 0)
    except (TypeError, ValueError):
        numero = 0.0
    texto = f"{numero:,.{digits}f}"
    return texto.replace(",", "\u0000").replace(".", ",").replace("\u0000", ".")


def money(value: Any) -> str:
    """``R$`` + NBSP + milhar ``.`` + decimal ``,`` (igual ao Intl pt-BR)."""
    return f"R$\u00A0{_numero(abs(float(value or 0)), 2)}"


def signed_money(value: Any) -> str:
    sinal = "−" if float(value or 0) < 0 else "+"
    return f"{sinal} {money(value)}"


def number(value: Any, digits: int = 0) -> str:
    return _numero(value, digits)


def percent(value: Any) -> str:
    return f"{_numero(value, 1)}%"


def money_signed_value(value: Any) -> str:
    """Valor absoluto formatado (a UI do protótipo mostra módulo)."""
    return money(abs(float(value or 0)))
