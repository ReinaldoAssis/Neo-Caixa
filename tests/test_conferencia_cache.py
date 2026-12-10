"""Cache de 40 s do extrato CAIXA ADM (reuso entre modos)."""

from __future__ import annotations

import pytest

from app.modules.conciliador import conferencia_cache


@pytest.fixture(autouse=True)
def _limpar():
    conferencia_cache.limpar()
    yield
    conferencia_cache.limpar()


def _extrato(total=1234.56, linhas=None):
    return {
        "total": total,
        "total_texto": "1.234,56",
        "linhas": linhas or [{"descricao": "PIX", "valor": 1234.56, "data": "09/12/2026"}],
        "soma_linhas": total,
        "extrato_inconsistente": False,
    }


def test_sem_pull_nao_devolve_nada():
    assert conferencia_cache.obter("2026-12-09", agora=100.0) == (None, 0.0)


def test_reusa_dentro_da_janela_de_40s():
    conferencia_cache.guardar("2026-12-09", _extrato(), agora=100.0)
    extrato, idade = conferencia_cache.obter("2026-12-09", agora=112.5)
    assert extrato is not None
    assert extrato["total"] == 1234.56
    assert idade == 12.5


def test_janela_de_40s_e_limite_inclusivo():
    conferencia_cache.guardar("2026-12-09", _extrato(), agora=100.0)
    extrato, idade = conferencia_cache.obter("2026-12-09", agora=140.0)
    assert extrato is not None
    assert idade == 40.0


def test_passa_de_40s_puxa_de_novo():
    conferencia_cache.guardar("2026-12-09", _extrato(), agora=100.0)
    assert conferencia_cache.obter("2026-12-09", agora=140.1) == (None, 0.0)


def test_outra_data_nao_reaproveita():
    conferencia_cache.guardar("2026-12-09", _extrato(), agora=100.0)
    assert conferencia_cache.obter("2026-12-08", agora=101.0) == (None, 0.0)


def test_guardar_substitui_o_pull_anterior():
    conferencia_cache.guardar("2026-12-09", _extrato(100.0), agora=100.0)
    conferencia_cache.guardar("2026-12-09", _extrato(200.0), agora=130.0)
    extrato, idade = conferencia_cache.obter("2026-12-09", agora=131.0)
    assert extrato is not None and extrato["total"] == 200.0
    assert idade == 1.0


def test_extrato_devolvido_nao_altera_o_cache():
    conferencia_cache.guardar("2026-12-09", _extrato(), agora=100.0)
    extrato, _ = conferencia_cache.obter("2026-12-09", agora=101.0)
    assert extrato is not None
    extrato["total"] = 0.0
    novamente, _ = conferencia_cache.obter("2026-12-09", agora=102.0)
    assert novamente is not None and novamente["total"] == 1234.56
