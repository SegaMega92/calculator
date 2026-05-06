"""FastAPI entry point."""
from __future__ import annotations

import re
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel

from .sheets import read_sheet
from .slide_data import build_context, SlideContext

app = FastAPI(title="JVO Slide Generator")

_UI_TEMPLATE = Path(__file__).parent / "templates" / "ui.html"
_SLIDE_TEMPLATE = Path(__file__).parent / "templates" / "slide.html"

_SHEETS_URL_RE = re.compile(
    r"docs\.google\.com/spreadsheets/d/([a-zA-Z0-9_-]+)(?:.*[#&]gid=(\d+))?"
)
_VALID_PERIODS = {"1 мес", "3 мес", "6 мес", "12 мес"}


def _parse_sheet_ref(raw: str) -> tuple[str, str | None]:
    m = _SHEETS_URL_RE.search(raw)
    if m:
        return m.group(1), m.group(2)
    return raw.strip(), None


class DataRequest(BaseModel):
    sheet_url: str
    mode: str = "full"
    periods: list[str] | None = None


@app.post("/data")
def get_data(req: DataRequest):
    if req.mode not in ("full", "simplified"):
        raise HTTPException(400, "mode must be 'full' or 'simplified'")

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
    return _ctx_to_dict(ctx)


def _ctx_to_dict(ctx: SlideContext) -> dict:
    return {
        "mode": ctx.mode,
        "periods": ctx.periods,
        "period_labels": ctx.period_labels,
        "rows": [
            {
                "name": r.name,
                "what_included": r.what_included,
                "prices": r.prices,
                "is_free": r.is_free,
                "original_prices": r.original_prices,
                "is_personal": r.is_personal,
                "is_personal_included": r.is_personal_included,
                "is_divider": r.is_divider,
            }
            for r in ctx.rows
        ],
        "discount": ctx.discount,
        "total": ctx.total,
        "benefit": ctx.benefit,
        "font_size": ctx.font_size,
    }


@app.get("/slide", response_class=HTMLResponse)
def slide():
    return HTMLResponse(_SLIDE_TEMPLATE.read_text(encoding="utf-8"))


@app.get("/", response_class=HTMLResponse)
def ui():
    return HTMLResponse(_UI_TEMPLATE.read_text(encoding="utf-8"))


@app.get("/health")
def health():
    return {"status": "ok"}
