from __future__ import annotations

import re
from datetime import date, datetime
from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, HTTPException, UploadFile, File, Query
from fastapi.responses import Response

from app.core import app_context
from app.core.logger import logger
from app.modules.conciliador.manifest import manifest
from app.modules.conciliador.constants import (
    empty_categories_posto,
    parse_money,
    empty_categories_restaurante,
    normalize_categories_posto,
    normalize_categories_restaurante,
)
from app.modules.conciliador.parsers import (
    parse_caixa_csv,
    parse_pagbank_csv,
    parse_premmia_file,
    parse_restaurante_pagbank_csv,
    parse_restaurante_pagbank_split,
    split_restaurante_pagbank_file,
)
from app.modules.conciliador.services import (
    totals_posto,
    totals_restaurante,
    consolidate_contagens,
    validate_contagens,
    total_contagens_dinheiro,
)
from app.modules.conciliador.relatorio_pasta import (
    find_report_file,
    list_reports,
    resolve_report_file,
)
from app.modules.conciliador.config_posto import (
    load_config,
    save_config,
    default_config,
    config_category_keys,
    config_labels,
    load_settings,
    save_settings,
    load_cloudfy_mapeamento,
    save_cloudfy_mapeamento,
    DEFAULT_CLOUDY_MAPEAMENTO,
)
from app.modules.conciliador.export import generate_conciliation_pdf_bytes
from app.modules.conciliador.automacao import (
    listar_caixas_cloudfy,
    importar_caixa_cloudfy,
    importar_caixas_cloudfy,
    lancar_caixa_cloudfy,
    lancar_financeiro_cloudfy,
    conferir_extrato_adm_cloudfy,
    baixar_descontos_cloudfy,
)
from app.modules.conciliador.conferencia_adm import (
    avaliar as avaliar_conferencia_adm,
    listar as listar_conferencias_adm,
    registrar as registrar_conferencia_adm,
    resumo_caixa,
)
from app.modules.conciliador import conferencia_cache
from app.modules.conciliador.financeiro import (
    STATUS_LANCADO,
    normalizar_despesas,
    pendentes_caixa,
    selecionar_por_chaves,
    registrar_resultado,
    config_financeiro,
)
from app.modules.conciliador import automacao_sessao
from app.modules.conciliador.automacao_sessao import (
    AutomacaoIndisponivel,
    AutomacaoOcupada,
)
from app.modules.conciliador.descontos import (
    list_descontos,
    toggle_conferido,
    upsert_descontos,
    delete_desconto,
)
from app.modules.conciliador.tarefas import TarefaOcupada, gerenciador
from app.modules.conciliador.saldos import (
    criar_funcionario,
    remover_funcionario,
    listar_funcionarios,
    criar_lancamento,
    listar_lancamentos,
    remover_lancamento,
)

router = APIRouter(prefix="/api/conciliador", tags=["Conciliador"])
TABLE = "conciliacoes"


def _posto_config() -> dict:
    return load_config(app_context.database)


# ─── Helpers ─────────────────────────────────────────────────────

def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _get_or_404(conciliacao_id: str) -> dict:
    doc = app_context.database.get(TABLE, conciliacao_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Conciliacao nao encontrada")
    return doc


def _normalize_posto(data: dict) -> dict:
    now = _now()
    config = _posto_config()
    keys = config_category_keys(config)
    labels = config_labels(config)
    data.setdefault("id", str(uuid4()))
    data.setdefault("status", "rascunho")
    data.setdefault("tipo", "posto")
    data.setdefault("categorias", empty_categories_posto(keys))
    data["categorias"] = normalize_categories_posto(data["categorias"], keys)
    data.setdefault("fitcard_total", 0.0)
    data.setdefault("sangria", 0.0)
    data.setdefault("notas_a_prazo", 0.0)
    data.setdefault("despesas", 0.0)
    data.setdefault("contagens_dinheiro", [])
    data.setdefault("lancamentos_avulsos", [])
    data.setdefault("premmia_lancamentos", [])
    data.setdefault("status_caixa", "")
    data.setdefault("status_pagbank", "")
    data.setdefault("status_premmia", "")
    data.setdefault("observacoes", "")
    data.setdefault("dinheiro_notas", 0.0)
    data.setdefault("dinheiro_moedas", 0.0)
    data.setdefault("criado_em", now)
    data["atualizado_em"] = now
    avulsos = data.get("lancamentos_avulsos") or []
    contagens = data.get("contagens_dinheiro") or []
    data["dinheiro_notas"], data["dinheiro_moedas"] = _dinheiro_breakdown(contagens)

    cash_total = _dinheiro_real_from_contagens(contagens)
    for key in data["categorias"]:
        if key == "SANGRIA" or labels.get(key, "").upper() == "SANGRIA":
            data["categorias"][key]["site"] = round(cash_total, 2)
            break

    total_sistema, total_site, diferenca = totals_posto(
        data["categorias"], avulsos, keys, labels
    )
    data["total_sistema"] = total_sistema
    data["total_site"] = total_site
    data["diferenca_total"] = diferenca
    return data


def _normalize_restaurante(data: dict) -> dict:
    now = _now()
    data.setdefault("id", str(uuid4()))
    data.setdefault("status", "rascunho")
    data.setdefault("tipo", "restaurante")
    data.setdefault("turno", None)
    data.setdefault("categorias", empty_categories_restaurante())
    data["categorias"] = normalize_categories_restaurante(data["categorias"])
    data.setdefault("contagens_dinheiro", [])
    data.setdefault("lancamentos_avulsos", [])
    data.setdefault("observacoes", "")
    data.setdefault("dinheiro_real", 0.0)
    data.setdefault("dinheiro_ajuste", 0.0)
    data.setdefault("despesas_notas", [])
    data.setdefault("criado_em", now)
    data["atualizado_em"] = now
    avulsos = data.get("lancamentos_avulsos") or []
    contagens = data.get("contagens_dinheiro") or []
    normalizar_despesas(data)
    ajuste = round(float(data.get("dinheiro_ajuste") or 0), 2)
    data["dinheiro_ajuste"] = ajuste
    dinheiro_real = round(_dinheiro_real_from_contagens(contagens) + ajuste, 2)
    total_sistema, total_real, diferenca = totals_restaurante(
        data["categorias"], avulsos, dinheiro_real
    )
    data["total_sistema"] = total_sistema
    data["total_real"] = total_real
    data["diferenca_total"] = diferenca
    data["dinheiro_real"] = dinheiro_real
    data["dinheiro_notas"], data["dinheiro_moedas"] = _dinheiro_breakdown(contagens)
    return data


def _sanitize_for_response(doc: dict) -> dict:
    result = dict(doc)
    result.pop("doc_id", None)
    if "doc_id" in result:
        del result["doc_id"]
    return result


def _dinheiro_real_from_contagens(contagens: list[dict]) -> float:
    """Soma o total de todas as contagens 'Geral'.

    Mantido como alias do servico compartilhado (usado tambem pelo ajuste
    manual do DINHEIRO e pelos testes).
    """
    return total_contagens_dinheiro(contagens)


def _dinheiro_breakdown(contagens: list[dict]) -> tuple[float, float]:
    gerais = [c for c in (contagens or []) if c.get("label") == "Geral"]
    notas_total = 0.0
    moedas_total = 0.0
    for c in gerais:
        total = float(c.get("total", 0) or 0)
        moedas = parse_money(c.get("moedas", 0))
        notas_total += round(total - moedas, 2)
        moedas_total += moedas
    return round(notas_total, 2), round(moedas_total, 2)


# ─── CRUD ────────────────────────────────────────────────────────

@router.get("/conciliacoes")
async def list_conciliacoes(
    tipo: str | None = Query(None),
    status: str | None = Query(None),
    data: str | None = Query(None),
):
    all_docs = app_context.database.all(TABLE)
    records = []
    for doc in all_docs:
        doc_tipo = doc.get("tipo", "posto")
        doc_status = doc.get("status", "rascunho")
        doc_data = doc.get("data", "")
        if tipo and doc_tipo != tipo:
            continue
        if data and doc_data != data:
            continue
        if status == "ativos":
            if doc_status == "arquivado":
                continue
        elif status and status != "todos":
            if doc_status != status:
                continue
        records.append(doc)
    records.sort(key=lambda item: item.get("data", ""), reverse=True)
    for doc in records:
        doc["_id"] = str(doc.get("doc_id", doc.get("id", "")))
    return [dict(d, _id=str(d.get("doc_id", d.get("id", "")))) for d in records]


@router.get("/conciliacoes/{conciliacao_id}")
async def get_conciliacao(conciliacao_id: str):
    doc = _get_or_404(conciliacao_id)
    doc["_id"] = str(doc.get("doc_id", doc.get("id", "")))
    return doc


def _normalize_contagem_avulsa(data: dict) -> dict:
    """Contagem de dinheiro autonoma (nao vinculada a um caixa)."""
    now = _now()
    data.setdefault("id", str(uuid4()))
    data.setdefault("status", "rascunho")
    data["kind"] = "contagem"
    data.setdefault("tipo", "posto")
    data.setdefault("contagens_dinheiro", [])
    data.setdefault("observacoes", "")
    data.setdefault("criado_em", now)
    data["atualizado_em"] = now
    contagens = data.get("contagens_dinheiro") or []
    total = _dinheiro_real_from_contagens(contagens)
    data["total_sistema"] = 0.0
    data["total_site"] = 0.0
    data["total_real"] = total
    data["diferenca_total"] = 0.0
    data["dinheiro_real"] = total
    data["dinheiro_notas"], data["dinheiro_moedas"] = _dinheiro_breakdown(contagens)
    return data


@router.post("/conciliacoes")
async def save_conciliacao(data: dict):
    tipo = data.get("tipo", "posto")
    kind = data.get("kind")
    conciliacao_id = data.get("id") or data.get("_id")

    existing = None
    if conciliacao_id:
        existing = app_context.database.get(TABLE, str(conciliacao_id))

    if kind == "contagem":
        normalized = _normalize_contagem_avulsa(data)
    elif tipo == "restaurante":
        normalized = _normalize_restaurante(data)
    else:
        normalized = _normalize_posto(data)

    if existing:
        existing_id = str(existing.get("doc_id", existing.get("id", "")))
        app_context.database.update(TABLE, existing_id, normalized)
        return {"id": existing_id, **normalized}
    else:
        new_id = app_context.database.insert(TABLE, normalized)
        return {"id": new_id, **normalized}


@router.post("/conciliacoes/{conciliacao_id}/conciliar")
async def conciliar(conciliacao_id: str):
    doc = _get_or_404(conciliacao_id)
    existing_id = str(doc.get("doc_id", doc.get("id", "")))
    doc["status"] = "conciliado"
    doc["atualizado_em"] = _now()
    app_context.database.update(TABLE, existing_id, doc)
    return {"id": existing_id, "status": "conciliado"}


@router.post("/conciliacoes/{conciliacao_id}/arquivar")
async def arquivar(conciliacao_id: str):
    doc = _get_or_404(conciliacao_id)
    existing_id = str(doc.get("doc_id", doc.get("id", "")))
    doc["status"] = "arquivado"
    doc["atualizado_em"] = _now()
    app_context.database.update(TABLE, existing_id, doc)
    return {"id": existing_id, "status": "arquivado"}


@router.post("/conciliacoes/{conciliacao_id}/restaurar")
async def restaurar(conciliacao_id: str):
    doc = _get_or_404(conciliacao_id)
    if doc.get("status") != "arquivado":
        raise HTTPException(status_code=400, detail="Apenas conciliacoes arquivadas podem ser restauradas")
    existing_id = str(doc.get("doc_id", doc.get("id", "")))
    doc["status"] = "rascunho"
    doc["atualizado_em"] = _now()
    app_context.database.update(TABLE, existing_id, doc)
    return {"id": existing_id, "status": "rascunho"}


@router.post("/conciliacoes/{conciliacao_id}/reabrir")
async def reabrir(conciliacao_id: str):
    doc = _get_or_404(conciliacao_id)
    if doc.get("status") == "arquivado":
        raise HTTPException(status_code=400, detail="Restaure a conciliacao arquivada antes de reabrir")
    existing_id = str(doc.get("doc_id", doc.get("id", "")))
    doc["status"] = "rascunho"
    doc["atualizado_em"] = _now()
    app_context.database.update(TABLE, existing_id, doc)
    return {"id": existing_id, "status": "rascunho"}


@router.delete("/conciliacoes/{conciliacao_id}")
async def delete_conciliacao(conciliacao_id: str):
    doc = _get_or_404(conciliacao_id)
    existing_id = str(doc.get("doc_id", doc.get("id", "")))
    app_context.database.delete(TABLE, existing_id)
    return {"deleted": True}


# ─── Parsers (upload de arquivos) ─────────────────────────────────

@router.post("/parser/caixa")
async def parser_caixa(file: UploadFile = File(...)):
    content = await file.read()
    try:
        result = parse_caixa_csv(content, file.filename or "caixa.csv", _posto_config())
        return result
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/parser/pagbank")
async def parser_pagbank(file: UploadFile = File(...)):
    content = await file.read()
    try:
        result = parse_pagbank_csv(content, file.filename or "pagbank.csv", _posto_config())
        return result
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/parser/premmia")
async def parser_premmia(file: UploadFile = File(...)):
    content = await file.read()
    try:
        result = parse_premmia_file(content, file.filename or "premmia.xls", _posto_config())
        return result
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/parser/pagbank-restaurante")
async def parser_pagbank_restaurante(
    file: UploadFile = File(...),
    hora_ini: str | None = Query(None),
    hora_fim: str | None = Query(None),
):
    content = await file.read()
    try:
        result = parse_restaurante_pagbank_csv(
            content,
            file.filename or "pagbank.csv",
            hora_ini=hora_ini,
            hora_fim=hora_fim,
        )
        return result
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/parser/pagbank-restaurante-split")
async def parser_pagbank_restaurante_split(
    file: UploadFile = File(...),
    split_time: str = Query(...),
):
    content = await file.read()
    try:
        result = parse_restaurante_pagbank_split(
            content,
            file.filename or "pagbank.csv",
            split_time=split_time,
        )
        return result
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.post("/parser/pagbank-restaurante-split-arquivo")
async def parser_pagbank_restaurante_split_arquivo(data: dict):
    """Divide um CSV que ja esta na pasta configurada (auto-import)."""
    filename = (data.get("filename") or "").strip()
    split_time = (data.get("split_time") or "").strip()
    if not filename:
        raise HTTPException(status_code=400, detail="Informe o nome do arquivo.")
    if not split_time:
        raise HTTPException(status_code=400, detail="Informe o horario de divisao.")

    settings = load_settings(app_context.database)
    directory = settings.get("relatorio_csv_dir", "")
    try:
        path = resolve_report_file(directory, filename)
        return split_restaurante_pagbank_file(path, split_time)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.get("/restaurante/csv-auto")
async def restaurante_csv_auto(data: str = Query(...), split_time: str | None = Query(None)):
    """Busca o relatorio pagMMDD.csv da data do caixa na pasta configurada."""
    settings = load_settings(app_context.database)
    directory = settings.get("relatorio_csv_dir", "")
    if not directory:
        return {"found": False, "filename": None, "split": False, "result": None}

    path = find_report_file(directory, data)
    if not path:
        return {"found": False, "filename": None, "split": False, "result": None}

    try:
        content = path.read_bytes()
        if split_time:
            result = parse_restaurante_pagbank_split(content, path.name, split_time)
            split = True
        else:
            result = parse_restaurante_pagbank_csv(content, path.name)
            split = False
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    return {
        "found": True,
        "filename": path.name,
        "split": split,
        "result": result,
    }


# ─── Resultado (conferencia) ──────────────────────────────────────

@router.post("/conciliacoes/{conciliacao_id}/resultado")
async def build_resultado(conciliacao_id: str):
    doc = _get_or_404(conciliacao_id)
    tipo = doc.get("tipo", "posto")
    avulsos = doc.get("lancamentos_avulsos") or []
    contagens = doc.get("contagens_dinheiro") or []

    if tipo == "restaurante":
        from app.modules.conciliador.services import build_conciliation_rows_restaurante
        ajuste = float(doc.get("dinheiro_ajuste") or 0)
        dinheiro_real = round(_dinheiro_real_from_contagens(contagens) + ajuste, 2)
        rows = build_conciliation_rows_restaurante(
            doc.get("categorias", {}), avulsos, dinheiro_real
        )
    else:
        from app.modules.conciliador.services import build_conciliation_rows_posto
        config = _posto_config()
        rows = build_conciliation_rows_posto(
            doc.get("categorias", {}),
            avulsos,
            config_category_keys(config),
            config_labels(config),
        )

    return {
        "rows": rows,
        "dinheiro_ajuste": float(doc.get("dinheiro_ajuste") or 0),
        "turnos_ajuste": {
            str(numero): float((turno or {}).get("dinheiro_ajuste") or 0)
            for numero, turno in (doc.get("turnos") or {}).items()
        },
        "total_sistema": doc.get("total_sistema", 0),
        "total_site" if tipo == "posto" else "total_real": doc.get(
            "total_site" if tipo == "posto" else "total_real", 0
        ),
        "diferenca_total": doc.get("diferenca_total", 0),
        "sangria": doc.get("sangria", 0),
        "notas_a_prazo": doc.get("notas_a_prazo", 0),
        "despesas": doc.get("despesas", 0),
    }


# ─── Export PDF ───────────────────────────────────────────────────

@router.get("/conciliacoes/{conciliacao_id}/export/pdf")
async def export_pdf(conciliacao_id: str):
    doc = _get_or_404(conciliacao_id)
    try:
        cfg = _posto_config() if doc.get("tipo", "posto") == "posto" else None
        pdf_bytes = generate_conciliation_pdf_bytes(doc, cfg)
        date_str = doc.get("data", "export")
        tipo = doc.get("tipo", "")
        tipo_str = f"_{tipo}" if tipo else ""
        filename = f"CaixaPos{tipo_str}_{date_str}.pdf"
        return Response(
            content=pdf_bytes,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{filename}"'},
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# ─── Configuração de grupos (Posto) ──────────────────────────────

@router.get("/config/posto")
async def get_config_posto():
    config = _posto_config()
    return {
        "grupos": config["grupos"],
        "categorias": config_category_keys(config),
        "labels": config_labels(config),
    }


@router.put("/config/posto")
async def update_config_posto(data: dict):
    try:
        saved = save_config(app_context.database, data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    config = {"grupos": saved["grupos"]}
    return {
        "grupos": config["grupos"],
        "categorias": config_category_keys(config),
        "labels": config_labels(config),
    }


@router.post("/config/posto/reset")
async def reset_config_posto():
    saved = save_config(app_context.database, default_config())
    config = {"grupos": saved["grupos"]}
    return {
        "grupos": config["grupos"],
        "categorias": config_category_keys(config),
        "labels": config_labels(config),
    }


# ─── Settings do módulo ──────────────────────────────────────────

@router.get("/config/settings")
async def get_module_settings():
    return load_settings(app_context.database)


@router.put("/config/settings")
async def update_module_settings(data: dict):
    try:
        saved = save_settings(app_context.database, data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    chaves_cloudfy = {
        "cloudfy_login",
        "cloudfy_senha",
        "cloudfy_debug",
        "otimizar_automacao",
    }
    if chaves_cloudfy & set(data or {}):
        if saved.get("otimizar_automacao", True):
            automacao_sessao.warm_from_settings(app_context.database)
        else:
            import asyncio as aio

            loop = aio.get_running_loop()
            try:
                await loop.run_in_executor(
                    None, automacao_sessao.SESSAO.fechar_navegador
                )
            except AutomacaoOcupada:
                pass
    return saved


@router.get("/config/pasta-csv/testar")
async def testar_pasta_csv(path: str = Query(...)):
    directory = Path(path).expanduser()
    if not directory.is_dir():
        return {
            "ok": False,
            "error": "Pasta nao encontrada ou nao e um diretorio.",
            "total": 0,
            "exemplos": [],
        }
    reports = list_reports(directory)
    return {
        "ok": True,
        "total": len(reports),
        "exemplos": [report.name for report in reports[:10]],
    }


# ─── Mapeamento Cloudfy → Sistema ──────────────────────────────

@router.get("/config/mapeamento")
async def get_mapeamento():
    return {
        "mapeamento": load_cloudfy_mapeamento(app_context.database),
        "padrao": DEFAULT_CLOUDY_MAPEAMENTO,
    }


@router.put("/config/mapeamento")
async def update_mapeamento(data: dict):
    mapping = data.get("mapeamento")
    if not isinstance(mapping, dict):
        raise HTTPException(status_code=400, detail="Mapeamento deve ser um dict.")
    try:
        saved = save_cloudfy_mapeamento(app_context.database, mapping)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    return {"mapeamento": saved}


# ─── Automação Cloudfy ──────────────────────────────────────────

def _cloudfy_config() -> tuple[str, str, bool, bool]:
    settings = load_settings(app_context.database)
    return (
        settings.get("cloudfy_login", ""),
        settings.get("cloudfy_senha", ""),
        bool(settings.get("cloudfy_debug", False)),
        bool(settings.get("otimizar_automacao", True)),
    )


@router.post("/automacao/listar")
async def automacao_listar():
    import asyncio as aio

    login, senha, debug, otimizar = _cloudfy_config()
    if not login or not senha:
        raise HTTPException(
            status_code=400,
            detail="Credenciais Cloudfy nao configuradas. Acesse Configuracoes.",
        )

    loop = aio.get_running_loop()
    try:
        result = await loop.run_in_executor(
            None, listar_caixas_cloudfy, login, senha, debug, otimizar
        )
    except AutomacaoOcupada as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    if "erro" in result:
        raise HTTPException(status_code=500, detail=result["erro"])
    return result


@router.post("/automacao/importar")
async def automacao_importar(data: dict):
    import asyncio as aio

    login, senha, debug, otimizar = _cloudfy_config()
    if not login or not senha:
        raise HTTPException(
            status_code=400,
            detail="Credenciais Cloudfy nao configuradas.",
        )

    data_iso = data.get("data")
    if data_iso is not None:
        texto = str(data_iso).strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", texto):
            raise HTTPException(status_code=400, detail="Campo 'data' deve ser YYYY-MM-DD.")
        data_iso = texto

    chaves = data.get("caixas")
    loop = aio.get_running_loop()

    if chaves is not None:
        if not isinstance(chaves, list) or not chaves:
            raise HTTPException(status_code=400, detail="Informe 'caixas' com pelo menos 1 item.")
        try:
            return await loop.run_in_executor(
                None,
                importar_caixas_cloudfy,
                login,
                senha,
                chaves,
                data_iso,
                debug,
                otimizar,
            )
        except AutomacaoOcupada as exc:
            raise HTTPException(status_code=409, detail=str(exc))

    caixa_idx = data.get("caixa_idx")
    if caixa_idx is None:
        raise HTTPException(status_code=400, detail="Informe 'caixas' ou 'caixa_idx'.")
    try:
        result = await loop.run_in_executor(
            None, importar_caixa_cloudfy, login, senha, int(caixa_idx), debug, otimizar
        )
    except AutomacaoOcupada as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    if "erro" in result:
        raise HTTPException(status_code=500, detail=result["erro"])
    return result


@router.post("/automacao/lancar")
async def automacao_lancar(data: dict):
    import asyncio as aio

    caixa_idx = data.get("caixa_idx")
    caixa = data.get("caixa")
    if caixa_idx is None and not isinstance(caixa, dict):
        raise HTTPException(status_code=400, detail="Informe 'caixa' ou 'caixa_idx'.")

    login, senha, debug, otimizar = _cloudfy_config()
    if not login or not senha:
        raise HTTPException(status_code=400, detail="Credenciais Cloudfy nao configuradas.")

    dinheiro_valor = str(data.get("dinheiro_valor", "0")).replace(".", ",")
    cheque_valor = str(data.get("cheque_valor", "0")).replace(".", ",")
    mapeamento = data.get("mapeamento", {})
    categorias = data.get("categorias", {})
    data_iso = data.get("data")

    loop = aio.get_running_loop()
    try:
        result = await loop.run_in_executor(
            None,
            lancar_caixa_cloudfy,
            login,
            senha,
            int(caixa_idx) if caixa_idx is not None else None,
            dinheiro_valor,
            cheque_valor,
            mapeamento,
            categorias,
            caixa if isinstance(caixa, dict) else None,
            data_iso,
            debug,
            otimizar,
        )
    except AutomacaoOcupada as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    if "erro" in result:
        raise HTTPException(status_code=500, detail=result["erro"])
    return result


@router.get("/automacao/status")
async def automacao_status():
    return automacao_sessao.SESSAO.status()


@router.post("/automacao/reconectar")
async def automacao_reconectar():
    import asyncio as aio

    login, senha, debug, _ = _cloudfy_config()
    if not login or not senha:
        raise HTTPException(status_code=400, detail="Credenciais Cloudfy nao configuradas.")

    loop = aio.get_running_loop()
    try:
        result = await loop.run_in_executor(
            None, automacao_sessao.SESSAO.reconectar, login, senha, debug
        )
    except AutomacaoOcupada as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    if not result.get("ok"):
        raise HTTPException(status_code=500, detail=result.get("erro", "Falha ao reconectar."))
    return result


@router.post("/automacao/navegador/fechar")
async def automacao_fechar_navegador():
    import asyncio as aio

    loop = aio.get_running_loop()
    try:
        return await loop.run_in_executor(
            None, automacao_sessao.SESSAO.fechar_navegador
        )
    except AutomacaoOcupada as exc:
        raise HTTPException(status_code=409, detail=str(exc))


# ─── Lançamentos financeiros do caixa restaurante ───────────────

@router.get("/financeiro/caixa/{caixa_id}/pendentes")
async def financeiro_pendentes(caixa_id: str):
    settings = load_settings(app_context.database)
    try:
        return pendentes_caixa(app_context.database, caixa_id, settings)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


def _descricao_tarefa_caixa(doc: dict) -> str:
    data_iso = str(doc.get("data") or "").strip()
    if data_iso:
        partes_data = data_iso.split("-")
        data_txt = (
            f"{partes_data[2]}/{partes_data[1]}/{partes_data[0]}"
            if len(partes_data) == 3
            else data_iso
        )
        descricao = f"Caixa {data_txt}"
    else:
        descricao = "Caixa sem data"
    turno = doc.get("turno")
    if not doc.get("split_mode") and turno in (1, 2):
        descricao += f" · Turno {turno}"
    return descricao


def _executar_lancamento_financeiro_tarefa(
    login: str,
    senha: str,
    itens: list[dict],
    config: dict,
    debug: bool,
    otimizar: bool,
) -> dict:
    try:
        result = lancar_financeiro_cloudfy(
            login,
            senha,
            itens,
            config,
            debug,
            otimizar,
        )
    except (AutomacaoOcupada, AutomacaoIndisponivel) as exc:
        return {"erro": str(exc)}
    except Exception as exc:  # noqa: BLE001 - vira erro de tarefa, nao 500
        logger.exception("[tarefa-financeiro] falha na automacao")
        return {"erro": str(exc) or "Falha ao lancar no financeiro."}

    if result.get("erro"):
        return {"erro": str(result["erro"])}

    resultados = result.get("resultados") or []
    por_chave = {str(r.get("chave")): r for r in resultados}
    registros: list[dict] = []
    erros: list[str] = []
    for item in itens:
        res = por_chave.get(
            str(item["chave"]),
            {"ok": False, "erro": "Lancamento nao executado."},
        )
        ok = bool(res.get("ok"))
        erro = str(res.get("erro") or "")
        try:
            registros.append(
                registrar_resultado(
                    app_context.database,
                    item,
                    ok,
                    erro,
                )
            )
        except Exception as exc:  # noqa: BLE001 - preserva o restante do lote
            logger.exception("[tarefa-financeiro] falha ao registrar resultado")
            erros.append(
                f"Falha ao registrar '{item.get('descricao', '')}': {exc}"
            )
        if not ok:
            erros.append(erro or "Lancamento nao executado.")

    sucessos = sum(
        1 for registro in registros if registro.get("status") == STATUS_LANCADO
    )
    vistos: set[str] = set()
    detalhes: list[str] = []
    for erro in erros:
        if erro and erro not in vistos:
            vistos.add(erro)
            detalhes.append(erro)
    return {
        "sucessos": sucessos,
        "falhas": max(0, len(itens) - sucessos),
        "detalhe": " | ".join(detalhes)[:1000],
    }


@router.post("/financeiro/lancar-tarefa", status_code=202)
async def financeiro_lancar_tarefa(data: dict):
    if gerenciador.status().get("ativa"):
        raise HTTPException(
            status_code=409,
            detail="Ja existe uma tarefa em andamento. Aguarde ela terminar.",
        )

    caixa_id = data.get("caixa_id")
    chaves = data.get("chaves")
    if not caixa_id:
        raise HTTPException(status_code=400, detail="Informe 'caixa_id'.")
    if not isinstance(chaves, list) or not chaves:
        raise HTTPException(
            status_code=400,
            detail="Informe 'chaves' com pelo menos 1 item.",
        )

    login, senha, debug, otimizar = _cloudfy_config()
    if not login or not senha:
        raise HTTPException(
            status_code=400,
            detail="Credenciais Cloudfy nao configuradas. Acesse Configuracoes.",
        )

    settings = load_settings(app_context.database)
    doc = app_context.database.get(TABLE, str(caixa_id))
    if not doc:
        raise HTTPException(status_code=404, detail="Conciliacao nao encontrada.")
    try:
        itens = selecionar_por_chaves(
            app_context.database,
            str(caixa_id),
            chaves,
            bool(data.get("forcar")),
            settings,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    sessao_status = automacao_sessao.SESSAO.status()
    if sessao_status.get("ocupado"):
        raise HTTPException(
            status_code=409,
            detail="Automacao ja esta rodando. Aguarde a rodada atual.",
        )
    if (
        sessao_status.get("browser_aberto")
        and sessao_status.get("headed")
        and not debug
    ):
        raise HTTPException(
            status_code=409,
            detail=(
                "Feche o navegador da automacao (botao 'Fechar navegador') "
                "antes de lancar no financeiro."
            ),
        )

    config = config_financeiro(settings)
    try:
        return gerenciador.iniciar(
            tipo="lancamento_financeiro",
            titulo="Lançando notas do caixa",
            descricao=_descricao_tarefa_caixa(doc),
            caixa_id=str(caixa_id),
            total=len(itens),
            executar=lambda: _executar_lancamento_financeiro_tarefa(
                login,
                senha,
                itens,
                config,
                debug,
                otimizar,
            ),
        )
    except TarefaOcupada as exc:
        raise HTTPException(status_code=409, detail=str(exc))


@router.get("/tarefas")
async def tarefas_status():
    return gerenciador.status()


@router.post("/financeiro/lancar")
async def financeiro_lancar(data: dict):
    import asyncio as aio

    caixa_id = data.get("caixa_id")
    chaves = data.get("chaves")
    if not caixa_id:
        raise HTTPException(status_code=400, detail="Informe 'caixa_id'.")
    if not isinstance(chaves, list) or not chaves:
        raise HTTPException(status_code=400, detail="Informe 'chaves' com pelo menos 1 item.")

    login, senha, debug, otimizar = _cloudfy_config()
    if not login or not senha:
        raise HTTPException(
            status_code=400,
            detail="Credenciais Cloudfy nao configuradas. Acesse Configuracoes.",
        )

    settings = load_settings(app_context.database)
    try:
        itens = selecionar_por_chaves(
            app_context.database,
            str(caixa_id),
            chaves,
            bool(data.get("forcar")),
            settings,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))

    loop = aio.get_running_loop()
    try:
        result = await loop.run_in_executor(
            None,
            lancar_financeiro_cloudfy,
            login,
            senha,
            itens,
            config_financeiro(settings),
            debug,
            otimizar,
        )
    except (AutomacaoOcupada, AutomacaoIndisponivel) as exc:
        raise HTTPException(status_code=409, detail=str(exc))

    if result.get("erro"):
        raise HTTPException(status_code=500, detail=str(result["erro"]))

    resultados = result.get("resultados") or []
    por_chave = {str(r.get("chave")): r for r in resultados}
    registros = []
    for item in itens:
        res = por_chave.get(str(item["chave"]), {
            "ok": False,
            "erro": "Lancamento nao executado.",
        })
        registros.append(
            registrar_resultado(
                app_context.database,
                item,
                bool(res.get("ok")),
                str(res.get("erro") or ""),
            )
        )

    return {**result, "registros": registros}


# ─── Conferência ADM (extrato x caixa restaurante) ──────────────

@router.get("/conferencia-adm")
async def conferencia_adm_historico(limite: int = Query(20, ge=1, le=100)):
    return {"historico": listar_conferencias_adm(app_context.database, limite)}


@router.post("/conferencia-adm")
async def conferencia_adm_executar(data: dict):
    import asyncio as aio

    data_iso = str(data.get("data") or "").strip()
    try:
        datetime.strptime(data_iso, "%Y-%m-%d")
    except ValueError:
        raise HTTPException(
            status_code=400, detail="Informe a data no formato YYYY-MM-DD."
        )

    modo = str(data.get("modo") or "completo").strip()
    if modo not in ("completo", "selecionar"):
        raise HTTPException(
            status_code=400, detail="modo invalido. Use 'completo' ou 'selecionar'."
        )

    # Segunda etapa do modo "selecionar": o extrato ja foi lido e o usuario
    # escolheu os itens; nao abre o Cloudfy de novo.
    extrato = data.get("extrato")
    if modo == "selecionar" and isinstance(extrato, dict) and isinstance(
        extrato.get("linhas"), list
    ):
        avaliado = avaliar_conferencia_adm(
            app_context.database,
            data_iso,
            extrato,
            modo=modo,
            selecionadas=data.get("selecionadas") or [],
        )
        return registrar_conferencia_adm(app_context.database, avaliado)

    login, senha, debug, otimizar = _cloudfy_config()
    if not login or not senha:
        raise HTTPException(
            status_code=400,
            detail="Credenciais Cloudfy nao configuradas. Acesse Configuracoes.",
        )

    extrato_cache, idade_s = conferencia_cache.obter(data_iso)
    reutilizado = extrato_cache is not None

    if reutilizado:
        logger.info(
            "[conferencia-adm] extrato reaproveitado (%.1fs) para %s", idade_s, data_iso
        )
        resultado = extrato_cache or {}
    else:
        loop = aio.get_running_loop()
        try:
            resultado = await loop.run_in_executor(
                None,
                conferir_extrato_adm_cloudfy,
                login,
                senha,
                data_iso,
                debug,
                otimizar,
            )
        except (AutomacaoOcupada, AutomacaoIndisponivel) as exc:
            raise HTTPException(status_code=409, detail=str(exc))

        if resultado.get("erro"):
            raise HTTPException(status_code=500, detail=str(resultado["erro"]))
        conferencia_cache.guardar(data_iso, resultado)
        idade_s = 0.0

    extras = {"extrato_reutilizado": reutilizado, "extrato_idade_s": idade_s}

    if modo == "selecionar":
        return {
            "data": data_iso,
            "modo": modo,
            "aguardando_selecao": True,
            "extrato_total": resultado.get("total", 0.0),
            "extrato_total_texto": resultado.get("total_texto", ""),
            "linhas": resultado.get("linhas", []),
            "soma_linhas": resultado.get("soma_linhas", 0.0),
            "extrato_inconsistente": resultado.get("extrato_inconsistente", False),
            **resumo_caixa(app_context.database, data_iso),
            **extras,
        }

    avaliado = avaliar_conferencia_adm(
        app_context.database, data_iso, resultado, modo=modo
    )
    return {**registrar_conferencia_adm(app_context.database, avaliado), **extras}


# ─── Gerenciador de Descontos ───────────────────────────────────

def _descontos_config() -> tuple[bool, float]:
    settings = load_settings(app_context.database)
    return (
        bool(settings.get("descontos_apenas_prazo", False)),
        float(settings.get("descontos_limite_percentual", 10.0)),
    )


@router.get("/descontos/config")
async def descontos_config_ler():
    apenas_prazo, limite = _descontos_config()
    return {"apenas_prazo": apenas_prazo, "limite_percentual": limite}


@router.post("/descontos/config")
async def descontos_config_salvar(data: dict):
    payload = {
        chave: (data or {}).get(chave)
        for chave in ("descontos_apenas_prazo", "descontos_limite_percentual")
        if chave in (data or {})
    }
    if not payload:
        raise HTTPException(status_code=400, detail="Informe apenas_prazo ou limite_percentual.")
    try:
        save_settings(app_context.database, payload)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    apenas_prazo, limite = _descontos_config()
    return {"apenas_prazo": apenas_prazo, "limite_percentual": limite}


@router.post("/descontos/sync")
async def descontos_sync():
    import asyncio as aio

    login, senha, debug, otimizar = _cloudfy_config()
    if not login or not senha:
        raise HTTPException(
            status_code=400,
            detail="Credenciais Cloudfy nao configuradas. Acesse Configuracoes.",
        )

    apenas_prazo, limite = _descontos_config()

    loop = aio.get_running_loop()
    try:
        result = await loop.run_in_executor(
            None,
            baixar_descontos_cloudfy,
            login,
            senha,
            debug,
            otimizar,
            apenas_prazo,
            limite,
        )
    except AutomacaoOcupada as exc:
        raise HTTPException(status_code=409, detail=str(exc))
    except Exception as exc:  # noqa: BLE001 - motivo real vai para a tela
        logger.warning("[descontos] sync falhou: %s", exc)
        raise HTTPException(
            status_code=500,
            detail=f"Falha ao puxar descontos do Cloudfy: {exc}",
        ) from exc
    if "erro" in result:
        raise HTTPException(status_code=500, detail=result["erro"])

    resumo = upsert_descontos(app_context.database, result.get("descontos", []))
    return {
        "baixados": result.get("total", 0),
        "apenas_prazo": apenas_prazo,
        "limite_percentual": limite,
        **resumo,
    }


@router.get("/descontos")
async def descontos_listar(
    data_ini: str | None = Query(None),
    data_fim: str | None = Query(None),
    cupom: str | None = Query(None),
    cliente: str | None = Query(None),
    motivo: str | None = Query(None),
):
    return list_descontos(
        app_context.database, data_ini, data_fim, cupom, cliente, motivo
    )


@router.post("/descontos/{desconto_id}/conferido")
async def descontos_toggle(desconto_id: str):
    doc = toggle_conferido(app_context.database, desconto_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Desconto nao encontrado")
    return doc


@router.delete("/descontos/{desconto_id}")
async def descontos_delete(desconto_id: str):
    if not delete_desconto(app_context.database, desconto_id):
        raise HTTPException(status_code=404, detail="Desconto nao encontrado")
    return {"deleted": True}


# ─── Relatório de resultados ────────────────────────────────────

from app.modules.conciliador.relatorio.api import router as relatorio_router  # noqa: E402

router.include_router(relatorio_router)


# ─── Saldos de caixa ────────────────────────────────────────────

@router.get("/saldos/funcionarios")
async def saldos_funcionarios_listar():
    return listar_funcionarios(app_context.database)


@router.post("/saldos/funcionarios")
async def saldos_funcionarios_criar(data: dict):
    try:
        return criar_funcionario(app_context.database, data.get("nome", ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/saldos/funcionarios/{funcionario_id}")
async def saldos_funcionarios_remover(funcionario_id: str):
    if not remover_funcionario(app_context.database, funcionario_id):
        raise HTTPException(status_code=404, detail="Funcionario nao encontrado")
    return {"deleted": True}


@router.get("/saldos/funcionarios/{funcionario_id}/lancamentos")
async def saldos_lancamentos_listar(funcionario_id: str):
    return listar_lancamentos(app_context.database, funcionario_id)


@router.post("/saldos/lancamentos")
async def saldos_lancamentos_criar(data: dict):
    try:
        return criar_lancamento(app_context.database, data)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


@router.delete("/saldos/lancamentos/{lancamento_id}")
async def saldos_lancamentos_remover(lancamento_id: str):
    if not remover_lancamento(app_context.database, lancamento_id):
        raise HTTPException(status_code=404, detail="Lancamento nao encontrado")
    return {"deleted": True}


# ─── Validação de contagens ──────────────────────────────────────

@router.post("/validar-contagens")
async def validar_contagens(data: dict):
    contagens = data.get("contagens", [])
    settings = load_settings(app_context.database)
    errors = validate_contagens(contagens, settings.get("serial_200_mode", "obrigatorio_todas"))
    return {"valid": len(errors) == 0, "errors": errors}
