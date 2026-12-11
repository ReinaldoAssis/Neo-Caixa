"""API do Relatório de resultados (dentro do módulo Conciliador)."""

from __future__ import annotations

import asyncio
from datetime import date, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Response

from app.core import app_context
from app.core.logger import logger
from app.modules.conciliador import automacao_sessao
from app.modules.conciliador.config_posto import load_settings
from app.modules.conciliador.relatorio import report_html, service
from app.modules.conciliador.relatorio.pdf import html_para_pdf

router = APIRouter(prefix="/relatorio", tags=["Relatório de resultados"])


def _cloudfy_config() -> tuple[str, str, bool, bool]:
    settings = load_settings(app_context.database)
    return (
        settings.get("cloudfy_login", ""),
        settings.get("cloudfy_senha", ""),
        bool(settings.get("cloudfy_debug", False)),
        bool(settings.get("otimizar_automacao", True)),
    )


def _socios() -> list[dict[str, str]]:
    return list(load_settings(app_context.database).get("relatorio_socios") or [])


def _parse_data(valor: Any, campo: str) -> date:
    texto = str(valor or "").strip()
    try:
        return datetime.strptime(texto, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(status_code=400, detail=f"Informe {campo} no formato YYYY-MM-DD.")


def _resolver_periodo(payload: dict[str, Any]) -> tuple[date, date]:
    periodo = payload.get("periodo")
    if isinstance(periodo, str) and len(periodo) == 7:
        try:
            ano, mes = periodo.split("-")
            inicio = date(int(ano), int(mes), 1)
        except ValueError:
            raise HTTPException(status_code=400, detail="Periodo invalido. Use AAAA-MM.")
        proximo = date(inicio.year + (inicio.month == 12), 1 if inicio.month == 12 else inicio.month + 1, 1)
        from datetime import timedelta

        return inicio, proximo - timedelta(days=1)
    data_ini = payload.get("data_ini")
    data_fim = payload.get("data_fim")
    if data_ini and data_fim:
        inicio = _parse_data(data_ini, "data inicial")
        fim = _parse_data(data_fim, "data final")
        if fim < inicio:
            raise HTTPException(status_code=400, detail="Data final anterior a inicial.")
        return inicio, fim
    raise HTTPException(status_code=400, detail="Informe periodo (AAAA-MM) ou data_ini/data_fim.")


def _analise(doc: dict[str, Any] | None = None) -> dict[str, Any]:
    doc = doc or service.carregar(app_context.database)
    if not doc:
        return {"vazio": True, "periodos": service.listar_periodos(app_context.database)}
    analise = service.analisar(doc, _socios())
    analise["periodos"] = service.listar_periodos(app_context.database)
    analise["socios"] = _socios()
    return analise


@router.get("")
async def relatorio_atual(periodo: str | None = None):
    return _analise(service.carregar(app_context.database, periodo))


@router.get("/periodos")
async def relatorio_periodos():
    return {"periodos": service.listar_periodos(app_context.database)}


@router.post("/importar")
async def relatorio_importar(payload: dict):
    data_ini, data_fim = _resolver_periodo(payload)
    login, senha, debug, otimizar = _cloudfy_config()
    if not login or not senha:
        raise HTTPException(
            status_code=400,
            detail="Credenciais Cloudfy nao configuradas. Acesse Configuracoes.",
        )

    loop = asyncio.get_running_loop()
    try:
        fontes = await loop.run_in_executor(
            None,
            automacao_sessao.SESSAO.relatorios,
            login,
            senha,
            data_ini,
            data_fim,
            debug,
            otimizar,
        )
    except automacao_sessao.AutomacaoOcupada as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except Exception as exc:  # noqa: BLE001 - motivo real vai para a tela
        logger.warning("[relatorio] importacao falhou: %s", exc)
        raise HTTPException(
            status_code=500, detail=f"Falha ao baixar os relatorios do Cloudfy: {exc}"
        ) from exc

    obrigatorias = [kind for kind in ("financial", "dre") if fontes.get(kind) is None]
    if obrigatorias:
        detalhe = "; ".join(
            f"{kind}: {(fontes.get('erros') or {}).get(kind, 'nao baixado')}"
            for kind in obrigatorias
        )
        raise HTTPException(
            status_code=502, detail=f"Nao foi possivel baixar os relatorios base ({detalhe})."
        )

    try:
        doc = service.montar_documento(fontes, data_ini, data_fim)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    service.salvar(app_context.database, doc)
    return _analise(doc)


@router.patch("/ajustes")
async def relatorio_ajustes(payload: dict):
    key = str(payload.get("key") or "").strip()
    if not key:
        raise HTTPException(status_code=400, detail="Informe o periodo (key).")
    try:
        atualizado = service.atualizar_ajustes(app_context.database, key, payload)
        atualizado = {**atualizado, "socios": _socios()}
        return atualizado
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))


@router.post("/compras/{purchase_id}")
async def relatorio_compra(purchase_id: int, payload: dict):
    key = str(payload.get("key") or "").strip()
    acao = str(payload.get("action") or "").strip()
    if not key:
        raise HTTPException(status_code=400, detail="Informe o periodo (key).")
    try:
        atualizado = service.acao_compra(app_context.database, key, purchase_id, acao)
        return {**atualizado, "socios": _socios()}
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/documento.html")
async def relatorio_documento(periodo: str | None = None):
    doc = service.carregar(app_context.database, periodo)
    if not doc:
        raise HTTPException(status_code=404, detail="Periodo nao importado.")
    html = report_html.documento(service.analisar(doc, _socios()))
    return Response(content=html, media_type="text/html; charset=utf-8")


@router.get("/documento.pdf")
async def relatorio_pdf(periodo: str | None = None):
    doc = service.carregar(app_context.database, periodo)
    if not doc:
        raise HTTPException(status_code=404, detail="Periodo nao importado.")
    html = report_html.documento(service.analisar(doc, _socios()))
    loop = asyncio.get_running_loop()
    try:
        pdf = await loop.run_in_executor(None, html_para_pdf, html)
    except Exception as exc:  # noqa: BLE001
        logger.warning("[relatorio] pdf falhou: %s", exc)
        raise HTTPException(status_code=500, detail=f"Falha ao gerar o PDF: {exc}") from exc
    nome = f"relatorio-{doc.get('key', 'periodo')}.pdf"
    return Response(
        content=pdf,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{nome}"'},
    )


@router.get("/socios")
async def relatorio_socios():
    return {"socios": _socios()}


@router.post("/socios")
async def relatorio_socios_salvar(payload: dict):
    from app.modules.conciliador.config_posto import save_settings

    key = str(payload.get("key") or "").strip()
    try:
        save_settings(app_context.database, {"relatorio_socios": (payload or {}).get("socios")})
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    doc = service.carregar(app_context.database, key or None)
    if not doc:
        return {"socios": _socios()}
    return _analise(doc)
