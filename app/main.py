"""FastAPI entry point."""
from __future__ import annotations

import re
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import Response, HTMLResponse
from pydantic import BaseModel

from .sheets import read_sheet
from .slide_data import build_context
from .renderer import render_jpeg, render_html
from .pptx_builder import jpeg_to_pptx

app = FastAPI(title="JVO Slide Generator")

_UI_TEMPLATE = Path(__file__).parent / "templates" / "ui.html"

_SHEETS_URL_RE = re.compile(
    r"docs\.google\.com/spreadsheets/d/([a-zA-Z0-9_-]+)(?:.*[#&]gid=(\d+))?"
)


def _parse_sheet_ref(raw: str) -> tuple[str, str | None]:
    """Accept either a plain sheet ID or a full Google Sheets URL.
    Returns (sheet_id, gid | None).
    """
    m = _SHEETS_URL_RE.search(raw)
    if m:
        return m.group(1), m.group(2)
    return raw.strip(), None


_VALID_PERIODS = {"1 мес", "3 мес", "6 мес", "12 мес"}


class GenerateRequest(BaseModel):
    sheet_url: str
    mode: str = "full"                        # "full" | "simplified"
    format: str = "jpeg"                      # "jpeg" | "pptx" | "html"
    periods: list[str] | None = None          # override sheet periods


@app.post("/generate")
def generate(req: GenerateRequest):
    if req.mode not in ("full", "simplified"):
        raise HTTPException(400, "mode must be 'full' or 'simplified'")
    if req.format not in ("jpeg", "pptx", "html"):
        raise HTTPException(400, "format must be 'jpeg', 'pptx', or 'html'")

    periods_override: list[str] | None = None
    if req.periods:
        order = ["1 мес", "3 мес", "6 мес", "12 мес"]
        periods_override = [p for p in order if p in req.periods and p in _VALID_PERIODS]
        if not periods_override:
            raise HTTPException(400, "no valid periods selected")

    sheet_id, gid = _parse_sheet_ref(req.sheet_url)

    try:
        data = read_sheet(sheet_id, gid)
    except Exception as exc:
        raise HTTPException(502, f"Failed to read Google Sheet: {exc}") from exc

    ctx = build_context(data, mode=req.mode, periods=periods_override)

    if req.format == "html":
        html = render_html(ctx)
        return Response(content=html, media_type="text/html")

    jpeg = render_jpeg(ctx)

    if req.format == "pptx":
        pptx = jpeg_to_pptx(jpeg)
        return Response(
            content=pptx,
            media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            headers={"Content-Disposition": "attachment; filename=slide.pptx"},
        )

    return Response(
        content=jpeg,
        media_type="image/jpeg",
        headers={"Content-Disposition": "attachment; filename=slide.jpg"},
    )


@app.get("/debug")
def debug(sheet_url: str):
    sheet_id, gid = _parse_sheet_ref(sheet_url)
    from .sheets import _fetch_csv, _read_period, _read_prices, _read_inputs, _read_totals
    rows = _fetch_csv(sheet_id, gid)
    periods = _read_period(rows)
    inputs = _read_inputs(rows)
    prices = _read_prices(rows, periods)
    discount, total, benefit = _read_totals(rows, periods)
    return {
        "periods": periods,
        "inputs": inputs,
        "prices": prices,
        "discount": discount,
        "total": total,
        "benefit": benefit,
    }


@app.get("/", response_class=HTMLResponse)
def ui():
    return HTMLResponse(_UI_TEMPLATE.read_text(encoding="utf-8"))


@app.get("/health")
def health():
    return {"status": "ok"}
