"""Testes do registro de tarefas em segundo plano do conciliador."""

from __future__ import annotations

import threading
import time

import pytest

from app.modules.conciliador.tarefas import GerenciadorTarefas, TarefaOcupada


def _esperar_fim(mgr: GerenciadorTarefas, timeout: float = 2.0) -> dict:
    limite = time.time() + timeout
    while time.time() < limite:
        estado = mgr.status()
        if not estado["ativa"]:
            return estado
        time.sleep(0.01)
    raise AssertionError("Tarefa nao terminou dentro do prazo.")


def _iniciar(mgr: GerenciadorTarefas, executar):
    return mgr.iniciar(
        tipo="lancamento_financeiro",
        titulo="Lancando notas do caixa",
        descricao="Caixa 21/12/2026",
        caixa_id="cx-1",
        total=3,
        executar=executar,
    )


def test_tarefa_roda_em_segundo_plano_e_conclui():
    mgr = GerenciadorTarefas()
    liberar = threading.Event()

    def executar():
        liberar.wait(2)
        return {"sucessos": 2, "falhas": 1, "detalhe": "Cloudfy recusou"}

    ativa = _iniciar(mgr, executar)
    assert ativa["status"] == "rodando"
    assert mgr.status()["ativa"]["id"] == ativa["id"]

    with pytest.raises(TarefaOcupada):
        _iniciar(mgr, executar)

    liberar.set()
    estado = _esperar_fim(mgr)
    ultima = estado["ultima"]
    assert ultima["id"] == ativa["id"]
    assert ultima["status"] == "concluida"
    assert ultima["sucessos"] == 2
    assert ultima["falhas"] == 1
    assert ultima["detalhe"] == "Cloudfy recusou"


def test_tarefa_com_erro_global_fica_como_erro():
    mgr = GerenciadorTarefas()

    def executar():
        return {"erro": "Credenciais invalidas"}

    ativa = _iniciar(mgr, executar)
    estado = _esperar_fim(mgr)
    ultima = estado["ultima"]
    assert ultima["id"] == ativa["id"]
    assert ultima["status"] == "erro"
    assert ultima["erro"] == "Credenciais invalidas"


def test_excecao_na_tarefa_nao_deixa_tarefa_presa():
    mgr = GerenciadorTarefas()

    def executar():
        raise RuntimeError("falha inesperada")

    ativa = _iniciar(mgr, executar)
    estado = _esperar_fim(mgr)
    assert estado["ultima"]["id"] == ativa["id"]
    assert estado["ultima"]["status"] == "erro"
    assert "falha inesperada" in estado["ultima"]["erro"]


def test_permite_nova_tarefa_depois_de_concluir():
    mgr = GerenciadorTarefas()
    _iniciar(mgr, lambda: {"sucessos": 1, "falhas": 0})
    _esperar_fim(mgr)

    nova = _iniciar(mgr, lambda: {"sucessos": 3, "falhas": 0})
    assert nova["status"] == "rodando"
    estado = _esperar_fim(mgr)
    assert estado["ultima"]["id"] == nova["id"]


def test_execucao_registra_sucesso_e_falha_por_item(monkeypatch):
    from app.modules import conciliador as mod

    itens = [
        {"chave": "a", "descricao": "GAS", "valor": 10.0},
        {"chave": "b", "descricao": "AGUA", "valor": 5.0},
    ]
    registrados = []

    def fake_lancar(*args, **kwargs):
        return {
            "resultados": [
                {"chave": "a", "ok": True},
                {"chave": "b", "ok": False, "erro": "Cloudfy recusou"},
            ]
        }

    def fake_registrar(db, item, ok, erro):
        registrados.append((item["chave"], ok, erro))
        return {"status": "lancado" if ok else "erro"}

    monkeypatch.setattr(mod, "lancar_financeiro_cloudfy", fake_lancar)
    monkeypatch.setattr(mod, "registrar_resultado", fake_registrar)

    resultado = mod._executar_lancamento_financeiro_tarefa(
        "login", "senha", itens, {}, False, True
    )

    assert registrados == [("a", True, ""), ("b", False, "Cloudfy recusou")]
    assert resultado["sucessos"] == 1
    assert resultado["falhas"] == 1
    assert "Cloudfy recusou" in resultado["detalhe"]
