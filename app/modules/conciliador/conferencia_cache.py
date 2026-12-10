"""Cache curto do ultimo extrato CAIXA ADM puxado do Cloudfy.

Trocar de "extrato completo" para "selecionar itens" logo depois do pull nao
precisa reabrir o Cloudfy. Guarda um slot por data com janela fixa de 40 s;
passado isso, a automacao puxa tudo de novo para garantir dado atualizado.
"""

from __future__ import annotations

import time
from typing import Any

TTL_S = 40.0

_ultimo: dict[str, Any] | None = None


def guardar(data_iso: str, extrato: dict[str, Any], agora: float | None = None) -> None:
    global _ultimo
    _ultimo = {
        "data": str(data_iso or "").strip(),
        "extrato": dict(extrato or {}),
        "em": time.monotonic() if agora is None else float(agora),
    }


def obter(
    data_iso: str, agora: float | None = None
) -> tuple[dict[str, Any] | None, float]:
    """Devolve ``(extrato, idade_s)`` dentro da janela; ``(None, 0.0)`` fora dela."""
    if _ultimo is None:
        return None, 0.0
    if _ultimo.get("data") != str(data_iso or "").strip():
        return None, 0.0
    instante = time.monotonic() if agora is None else float(agora)
    idade = instante - float(_ultimo.get("em") or 0.0)
    if idade < 0 or idade > TTL_S:
        return None, 0.0
    return dict(_ultimo.get("extrato") or {}), round(idade, 1)


def limpar() -> None:
    global _ultimo
    _ultimo = None
