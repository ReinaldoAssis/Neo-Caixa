"""Probe: estrutura de uma pagina de relatorio do Cloudfy (sem interagir)."""
import asyncio
import json
import sys

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

LOGIN = sys.argv[1]
SENHA = sys.argv[2]
ROTA = sys.argv[3]
BASE = "https://app.cloudfy.net.br/site"
LOGIN_URL = f"{BASE}/#/login"


async def main():
    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        browser = await pw.chromium.launch(channel="chrome", headless=True)
        ctx = await browser.new_context(accept_downloads=True, viewport={"width": 1600, "height": 1000})
        page = await ctx.new_page()
        page.set_default_timeout(15000)

        async def route(r):
            if r.request.resource_type in ("image", "media", "font"):
                await r.abort()
            else:
                await r.continue_()

        await ctx.route("**/*", route)
        await page.goto(LOGIN_URL, wait_until="domcontentloaded")
        await page.fill("#loginControllerLoginId", LOGIN)
        await page.fill("#inputPassword", SENHA)
        await page.press("#inputPassword", "Enter")
        await page.wait_for_function("() => !document.querySelector('#inputPassword')", timeout=30000)
        await page.wait_for_timeout(2500)
        await page.goto(f"{BASE}/#/{ROTA}", wait_until="domcontentloaded")
        await page.wait_for_timeout(9000)
        print("url:", page.url)

        info = await page.evaluate(
            """() => {
                const vis = el => !!(el.offsetWidth || el.offsetHeight || el.getClientRects().length);
                const sels = Array.from(document.querySelectorAll('.selectize-control')).map((w, i) => ({
                    i, skn: w.closest('[skn-id]') ? w.closest('[skn-id]').getAttribute('skn-id') : '',
                    texto: (w.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 80), vis: vis(w),
                })).filter(s => s.vis);
                const campos = Array.from(document.querySelectorAll('[skn-id]')).filter(vis).map(w => ({
                    skn: w.getAttribute('skn-id'),
                    valor: (w.querySelector('input') ? w.querySelector('input').value : '') ||
                           (w.querySelector('.selectize-input') ? w.querySelector('.selectize-input').innerText.replace(/\\s+/g,' ').trim() : ''),
                    texto: (w.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 60),
                }));
                const botoes = Array.from(document.querySelectorAll('a, button')).filter(vis)
                    .map(b => ({ t: (b.innerText || '').replace(/\\s+/g, ' ').trim().slice(0, 40),
                                 ng: b.getAttribute('ng-click') || '', cls: (b.className || '').slice(0, 50) }))
                    .filter(b => b.t && !/^(|Início|Configurações)$/.test(b.t));
                const grids = Array.from(document.querySelectorAll('.k-grid, .k-widget, table')).filter(vis)
                    .map(g => ({ tag: g.tagName, cls: (g.className || '').slice(0, 40), linhas: g.querySelectorAll('tr').length }))
                    .filter(g => g.linhas > 2);
                return { sels, campos, botoes, grids, texto: (document.body.innerText || '').slice(0, 1500) };
            }"""
        )
        print("selectize:", json.dumps(info["sels"], ensure_ascii=False, indent=1))
        print("campos:", json.dumps(info["campos"], ensure_ascii=False, indent=1))
        print("botoes:", json.dumps(info["botoes"], ensure_ascii=False, indent=1)[:3000])
        print("grids:", json.dumps(info["grids"], ensure_ascii=False))
        print("--- texto ---")
        print(info["texto"].replace("\n", " | ")[:1200])
        await page.screenshot(path=f"probe_{ROTA}.png", full_page=True)
        with open(f"probe_{ROTA}.html", "w", encoding="utf-8") as fh:
            fh.write(await page.content())
        await browser.close()


asyncio.run(main())
