"""Tarefas em segundo plano do conciliador.

A sessão de automação do Cloudfy é única e serializada. Aqui fica o registro
em memória da tarefa financeira em andamento e do último resultado, para que a
UI possa acompanhar por polling mesmo depois de sair da tela do caixa.

A tarefa não sobrevive ao fechamento do processo: é um estado de runtime.
"""

from __future__ import annotations

import copy
import threading
from datetime import datetime
from typing import Any, Callable
from uuid import uuid4


class TarefaOcupada(RuntimeError):
    """Já existe uma tarefa em segundo plano em andamento."""


def _agora() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _segundos(iniciada_em: str) -> int:
    try:
        inicio = datetime.fromisoformat(iniciada_em)
        return max(0, int(round((datetime.now() - inicio).total_seconds())))
    except (TypeError, ValueError):
        return 0


class GerenciadorTarefas:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._ativa: dict[str, Any] | None = None
        self._ultima: dict[str, Any] | None = None

    def iniciar(
        self,
        *,
        tipo: str,
        titulo: str,
        descricao: str,
        caixa_id: str = "",
        total: int = 0,
        executar: Callable[[], dict[str, Any]],
    ) -> dict[str, Any]:
        with self._lock:
            if self._ativa and self._ativa.get("status") == "rodando":
                raise TarefaOcupada(
                    "Ja existe uma tarefa em andamento. Aguarde ela terminar."
                )
            tarefa: dict[str, Any] = {
                "id": str(uuid4()),
                "tipo": tipo,
                "titulo": titulo,
                "descricao": descricao,
                "caixa_id": str(caixa_id or ""),
                "status": "rodando",
                "iniciada_em": _agora(),
                "concluida_em": "",
                "total": max(0, int(total or 0)),
                "sucessos": 0,
                "falhas": 0,
                "erro": "",
                "detalhe": "",
            }
            self._ativa = tarefa

        retorno = self._snapshot(tarefa)
        thread = threading.Thread(
            target=self._executar,
            args=(tarefa["id"], executar),
            name="conciliador-tarefa",
            daemon=True,
        )
        try:
            thread.start()
        except Exception as exc:  # noqa: BLE001 - devolve o estado para a UI
            self._finalizar(tarefa["id"], erro=str(exc) or "Falha ao iniciar a tarefa.")
            raise
        return retorno

    def _executar(
        self,
        tarefa_id: str,
        executar: Callable[[], dict[str, Any]],
    ) -> None:
        try:
            resultado = executar() or {}
            if resultado.get("erro"):
                self._finalizar(
                    tarefa_id,
                    sucessos=0,
                    falhas=0,
                    erro=str(resultado.get("erro")),
                    detalhe=str(resultado.get("detalhe") or ""),
                )
                return
            self._finalizar(
                tarefa_id,
                sucessos=int(resultado.get("sucessos") or 0),
                falhas=int(resultado.get("falhas") or 0),
                detalhe=str(resultado.get("detalhe") or ""),
            )
        except Exception as exc:  # noqa: BLE001 - a tarefa não pode matar o servidor
            self._finalizar(
                tarefa_id,
                erro=str(exc) or exc.__class__.__name__,
            )

    def _finalizar(
        self,
        tarefa_id: str,
        *,
        sucessos: int = 0,
        falhas: int = 0,
        erro: str = "",
        detalhe: str = "",
    ) -> None:
        with self._lock:
            atual = self._ativa
            if not atual or atual.get("id") != tarefa_id:
                return
            atual["sucessos"] = int(sucessos or 0)
            atual["falhas"] = int(falhas or 0)
            atual["erro"] = str(erro or "")
            atual["detalhe"] = str(detalhe or "")
            atual["concluida_em"] = _agora()
            atual["status"] = "erro" if erro else "concluida"
            self._ultima = copy.deepcopy(atual)
            self._ativa = None

    def status(self) -> dict[str, Any]:
        with self._lock:
            ativa = copy.deepcopy(self._ativa) if self._ativa else None
            ultima = copy.deepcopy(self._ultima) if self._ultima else None
        if ativa:
            ativa["decorrido_segundos"] = _segundos(ativa.get("iniciada_em", ""))
        if ultima:
            ultima["decorrido_segundos"] = _segundos(ultima.get("iniciada_em", ""))
        return {"ativa": ativa, "ultima": ultima}

    @staticmethod
    def _snapshot(tarefa: dict[str, Any]) -> dict[str, Any]:
        retorno = copy.deepcopy(tarefa)
        retorno["decorrido_segundos"] = _segundos(tarefa.get("iniciada_em", ""))
        return retorno


gerenciador = GerenciadorTarefas()
