"""Geração de PDF A4 a partir do HTML do relatório (Playwright/Chromium)."""

from __future__ import annotations

from app.core.logger import logger


def html_para_pdf(html: str) -> bytes:
    """Renderiza o HTML em PDF A4 (2 páginas, sem margem). Roda em thread."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="chrome", headless=True)
        except Exception:
            browser = pw.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            page.set_content(html, wait_until="load")
            page.wait_for_timeout(400)
            return page.pdf(
                prefer_css_page_size=True,
                print_background=True,
                margin={"top": "0", "bottom": "0", "left": "0", "right": "0"},
            )
        finally:
            browser.close()
