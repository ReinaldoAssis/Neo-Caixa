"""Download dos relatórios do Cloudfy para o Relatório de resultados.

Duas rotas comprovadas:

- **API JSON** ``https://api.cloudfy.net.br/QueryApi`` (mesmo ``AutToken`` do
  localStorage): DRE, demonstrativo financeiro, extrato e notas de entrada vêm
  em uma chamada só, sem paginação.
- **Modal de relatório** (``com-report``): vendas por produto sai pelo Excel(XLS)
  com as datas ajustadas no scope do Angular.
"""

from __future__ import annotations

import json
import re
import tempfile
import time
import unicodedata
from datetime import date
from typing import Any

from app.core.logger import logger
from app.modules.conciliador import automacao as opa
from app.modules.conciliador.relatorio import parsers as p

API_URL = "https://api.cloudfy.net.br/QueryApi"
CLOUDY_HOME = "https://app.cloudfy.net.br/site/#/"
MENU_VENDAS = "Relatório de vendas"
MENU_CLIENTES = "Vendas por cliente"

MESES = (
    "Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho",
    "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro",
)


def periodo_cloudfy(data: date) -> int:
    """Data no formato numérico do Cloudfy (``20261101``)."""
    return data.year * 10000 + data.month * 100 + data.day


def rotulo_periodo(data_ini: date, data_fim: date) -> str:
    if (data_ini.year, data_ini.month) == (data_fim.year, data_fim.month):
        return f"{MESES[data_ini.month - 1]}/{data_ini.year}"
    return f"{data_ini.strftime('%d/%m/%Y')} a {data_fim.strftime('%d/%m/%Y')}"


def _data_api(valor: Any) -> str:
    """``20261206`` → ``06/12/2026``."""
    texto = re.sub(r"\D", "", str(valor or ""))
    if len(texto) != 8:
        return str(valor or "")
    return f"{texto[6:8]}/{texto[4:6]}/{texto[0:4]}"


def _valor(value: Any) -> float:
    numero = p.numeric(value)
    return float(numero or 0.0)


async def _garantir_login(page, usuario: str, senha: str) -> None:
    await page.goto(CLOUDY_HOME, wait_until="domcontentloaded")
    await page.wait_for_timeout(1500)
    if opa._url_login(page.url) or await opa.tem_form_login(page):
        await opa.login(page, usuario, senha)
    else:
        await page.wait_for_timeout(1500)
    await page.wait_for_timeout(1500)


async def _token(page) -> str:
    token = await page.evaluate("() => window.localStorage.getItem('Token')")
    if not token:
        raise RuntimeError("Sessao do Cloudfy sem token; refaca o login nas configuracoes.")
    return str(token)


async def _query(page, nome: str, parametros: dict[str, Any]) -> list[dict[str, Any]]:
    token = await _token(page)
    payload = json.dumps(
        {"Parameters": {"Query": nome, "QueryParameter": parametros}, "AutToken": token},
        ensure_ascii=False,
    )
    resposta = await page.context.request.post(
        API_URL,
        data=payload,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    texto = await resposta.text()
    try:
        dados = json.loads(texto)
        result_set = json.loads(dados.get("ResultSet") or "{}")
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Resposta invalida do Cloudfy em {nome}: {texto[:120]}") from exc
    linhas = result_set.get("ResultSet") or []
    logger.info("[relatorio] %s: %s linhas", nome, len(linhas))
    return linhas


def _meses_no_periodo(data_ini: date, data_fim: date) -> int:
    """Quantidade de colunas mensais na resposta (m01..mNN)."""
    return (data_fim.year - data_ini.year) * 12 + (data_fim.month - data_ini.month) + 1


def _relatorio_contabil(
    linhas: list[dict[str, Any]],
    file_name: str,
    kind: str,
    data_ini: date,
    data_fim: date,
) -> p.TabularReport:
    """Converte linhas ``fi011_/fi030_`` em relatório de 2 colunas.

    As colunas mensais do Cloudfy são sequenciais (``fi030_vl_m01`` é o primeiro
    mês do período), não o número do mês calendário.
    """
    meses = max(1, _meses_no_periodo(data_ini, data_fim))
    rows = []
    for indice, linha in enumerate(linhas, start=2):
        rotulo = str(linha.get("fi011_vc_cat") or "").strip()
        if not rotulo:
            continue
        valor = 0.0
        for mes in range(1, meses + 1):
            valor += _valor(linha.get(f"fi030_vl_m{mes:02d}"))
        rows.append(
            {"label": rotulo, "norm": p.normalize(rotulo), "value": p.cents(valor), "row": indice}
        )
    rotulo = rotulo_periodo(data_ini, data_fim)
    return p.TabularReport(
        kind=kind, file_name=file_name, period=rotulo, headers=["Categoria", rotulo], rows=rows
    )


def _registros_extrato(linhas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    registros = []
    for linha in linhas:
        registros.append(
            {
                "DATA": _data_api(linha.get("fi030_dt_data")),
                "DESCRICAO": str(linha.get("fi030_vc_lanc") or "").strip(),
                "NR. DOC.": str(linha.get("fi030_vc_nrdoc") or "").strip(),
                "CATEGORIA": str(linha.get("fi011_vc_cat") or "").strip(),
                "CONTA BANCARIA": str(linha.get("fi020_vc_conta") or "").strip(),
                "VALOR": linha.get("fi030_vl_lanc"),
                "SALDO": linha.get("fi030_vl_sdo"),
                "SITUACAO": linha.get("fi030_it_situac"),
            }
        )
    return registros


def _registros_notas(linhas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    registros = []
    for linha in linhas:
        registros.append(
            {
                "DATA DA COMPRA": _data_api(linha.get("cp030_dt_solic")),
                "FORNECEDOR": str(linha.get("ad020_vc_pessoa") or "").strip(),
                "CNPJ/CPF": str(linha.get("ad020_vc_cpfcnpj") or "").strip(),
                "VALOR TOTAL": linha.get("cp030_vl_total"),
                "DOCUMENTO": str(linha.get("cp030_vc_nrdoc") or "").strip(),
                "SITUACAO": linha.get("cp030_it_sitcomp"),
            }
        )
    return registros


async def _baixar_modal_relatorio(
    page, menu: str, data_ini: date, data_fim: date
) -> tuple[str, str]:
    """Abre um relatório ``com-report`` pelo menu, ajusta as datas e baixa o Excel.

    Devolve ``(caminho, nome_sugerido)``; o chamador apaga o arquivo.
    """
    await page.goto(CLOUDY_HOME, wait_until="domcontentloaded")
    menu_ok = False
    for _ in range(3):
        try:
            await page.wait_for_function(
                """(nome) => Array.from(document.querySelectorAll('a'))
                    .some((a) => (a.textContent || '').trim() === nome)""",
                arg=menu,
                timeout=30000,
            )
            menu_ok = True
            break
        except Exception:
            await page.reload(wait_until="domcontentloaded")
            await page.wait_for_timeout(2500)
    if not menu_ok:
        raise RuntimeError(f"Menu '{menu}' nao apareceu no Cloudfy.")

    await opa._fechar_modal_anterior(page)

    await page.evaluate(
        """(nome) => {
            const a = Array.from(document.querySelectorAll('a'))
                .find((x) => (x.textContent || '').trim() === nome);
            const scope = window.angular.element(a).scope();
            scope.$apply(() => scope.ClickLink(scope.item));
        }""",
        menu,
    )
    await page.wait_for_function(
        """(nome) => Array.from(document.querySelectorAll('.uk-modal-dialog'))
            .some((m) => (m.innerText || '').toLowerCase().includes(nome.toLowerCase())
                && !!(m.offsetWidth || m.offsetHeight))""",
        arg=menu,
        timeout=opa.TIMEOUT_PADRAO_MS,
    )
    await page.wait_for_timeout(2500)

    ini = periodo_cloudfy(data_ini)
    fim = periodo_cloudfy(data_fim)
    await page.evaluate(
        """(datas) => {
            const modal = Array.from(document.querySelectorAll('.uk-modal-dialog')).pop();
            const report = modal.querySelector('com-report');
            const scope = window.angular.element(report).scope();
            scope.$apply(() => {
                scope.RS.ENT_DT_INI = datas.ini;
                scope.RS.ENT_DT_FIM = datas.fim;
            });
        }""",
        {"ini": ini, "fim": fim},
    )
    await page.wait_for_timeout(2000)

    modal = page.locator(".uk-modal-dialog").last
    botao = None
    candidatos = modal.locator('a:has-text("Excel")')
    for indice in range(await candidatos.count()):
        item = candidatos.nth(indice)
        if await item.is_visible():
            botao = item
            break
    if botao is None:
        raise RuntimeError(f"Botao Excel do relatorio '{menu}' nao encontrado.")

    tmp = tempfile.NamedTemporaryFile(suffix=".xlsx", delete=False)
    caminho = tmp.name
    tmp.close()
    try:
        async with page.expect_download(timeout=120000) as info:
            await botao.click()
        download = await info.value
        await download.save_as(caminho)
        return caminho, download.suggested_filename or "relatorio.xlsx"
    except Exception:
        try:
            import os

            os.remove(caminho)
        except OSError:
            pass
        raise


async def baixar_vendas(page, data_ini: date, data_fim: date) -> p.TabularReport:
    """Vendas por produto (Excel do modal ``com-report``)."""
    caminho, nome = await _baixar_modal_relatorio(page, MENU_VENDAS, data_ini, data_fim)
    try:
        return p.load_report(caminho, nome, "sales")
    finally:
        _remover(caminho)


async def baixar_clientes(page, data_ini: date, data_fim: date) -> p.TabularReport:
    """Vendas por cliente (fonte do consumo interno dos sócios)."""
    caminho, nome = await _baixar_modal_relatorio(page, MENU_CLIENTES, data_ini, data_fim)
    try:
        return p.load_report(caminho, nome, "clients")
    finally:
        _remover(caminho)


def _remover(caminho: str) -> None:
    import os

    try:
        os.remove(caminho)
    except OSError:
        pass


async def baixar_relatorios(
    page,
    usuario: str,
    senha: str,
    data_ini: date,
    data_fim: date,
) -> dict[str, Any]:
    """Baixa as 5 fontes. Devolve ``{kind: relatorio, "erros": {...}}``."""
    await _garantir_login(page, usuario, senha)
    token = await _token(page)
    if not token:
        raise RuntimeError("Sessao do Cloudfy sem token.")

    relatorios: dict[str, Any] = {}
    erros: dict[str, str] = {}
    inicio = time.perf_counter()

    dt_ini = periodo_cloudfy(data_ini)
    dt_fim = periodo_cloudfy(data_fim)

    async def tentar(kind: str, corotina) -> None:
        try:
            relatorios[kind] = await corotina
        except Exception as exc:  # noqa: BLE001
            erros[kind] = str(exc)
            logger.warning("[relatorio] fonte %s falhou: %s", kind, exc)

    dre_linhas = await _query(
        page,
        "site/H02SF0201O/PFI0201035_EXEC",
        {
            "ENT_IT_REGIME": 30,
            "ENT_IT_PERIOD": 30,
            "ENT_IT_CMV": 1,
            "ENT_DT_INI": dt_ini,
            "ENT_DT_FIM": dt_fim,
            "ENT_IT_CUSTO": 1,
            "ENT_IT_TPREL": 1,
            "ENT_IT_SITUAC": 10,
        },
    )
    relatorios["dre"] = _relatorio_contabil(
        dre_linhas, "DRE Cloudfy", "dre", data_ini, data_fim
    )

    financeiro_linhas = await _query(
        page,
        "site/H02SF0201M/PFI0201029_EXEC",
        {
            "ENT_IT_REGIME": 30,
            "ENT_IT_PERIOD": 30,
            "ENT_DT_INI": dt_ini,
            "ENT_DT_FIM": dt_fim,
            "ENT_IT_SITUAC": 10,
        },
    )
    relatorios["financial"] = _relatorio_contabil(
        financeiro_linhas, "Demonstrativo financeiro", "financial", data_ini, data_fim
    )

    extrato_linhas = await _query(
        page,
        "site/H02SF0201E/PFI0201004_EXEC",
        {
            "ENT_IT_TPDATA": 10,
            "ENT_DT_INI": dt_ini,
            "ENT_DT_FIM": dt_fim,
            "ENT_IT_TPMOVTO": 10,
            "ENT_VC_GUID": _guid(),
        },
    )
    extrato = p.TabularReport(
        kind="transactions",
        file_name="Extrato financeiro",
        period=rotulo_periodo(data_ini, data_fim),
        headers=["DATA", "DESCRICAO", "NR. DOC.", "CATEGORIA", "CONTA BANCARIA", "VALOR"],
        records=_registros_extrato(extrato_linhas),
    )
    relatorios["transactions"] = extrato

    notas_linhas = await _query(
        page,
        "site/H02SF0130A/QueryGetCompras",
        {"DtIni": dt_ini, "DtFim": dt_fim, "ENT_IT_TPCP": "3"},
    )
    relatorios["invoices"] = p.TabularReport(
        kind="invoices",
        file_name="Notas de entrada",
        period=rotulo_periodo(data_ini, data_fim),
        headers=["DATA DA COMPRA", "FORNECEDOR", "CNPJ/CPF", "VALOR TOTAL", "DOCUMENTO"],
        records=_registros_notas(notas_linhas),
    )

    await tentar("sales", baixar_vendas(page, data_ini, data_fim))
    await tentar("clients", baixar_clientes(page, data_ini, data_fim))

    logger.info(
        "[relatorio] download concluido em %.1fs (%s fontes, %s erros)",
        time.perf_counter() - inicio,
        len(relatorios),
        len(erros),
    )
    relatorios["erros"] = erros
    return relatorios


def _guid() -> str:
    import uuid

    return uuid.uuid4().hex
