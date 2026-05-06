"""Render HTML slide to JPEG via Playwright."""
from __future__ import annotations

import asyncio
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

from .slide_data import SlideContext

_TEMPLATE_DIR = Path(__file__).parent / "templates"
_jinja_env = Environment(loader=FileSystemLoader(str(_TEMPLATE_DIR)), autoescape=True)


def render_html(ctx: SlideContext) -> str:
    """Render Jinja2 template → HTML string."""
    tmpl = _jinja_env.get_template("slide.html")
    return tmpl.render(
        mode=ctx.mode,
        periods=ctx.periods,
        period_labels=ctx.period_labels,
        rows=ctx.rows,
        discount=ctx.discount,
        total=ctx.total,
        benefit=ctx.benefit,
        font_size=ctx.font_size,
    )


async def _screenshot(html: str) -> bytes:
    from playwright.async_api import async_playwright

    async with async_playwright() as pw:
        browser = await pw.chromium.launch()
        page = await browser.new_page(viewport={"width": 1920, "height": 1080})
        await page.set_content(html, wait_until="networkidle")
        jpeg = await page.screenshot(
            type="jpeg",
            quality=95,
            clip={"x": 0, "y": 0, "width": 1920, "height": 1080},
        )
        await browser.close()
    return jpeg


def render_jpeg(ctx: SlideContext) -> bytes:
    html = render_html(ctx)
    return asyncio.run(_screenshot(html))
