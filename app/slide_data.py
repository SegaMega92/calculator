"""Business logic: transforms raw sheet data into slide-ready context."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .sheets import SheetData

# ── types ─────────────────────────────────────────────────────────────────────

@dataclass
class ServiceRow:
    name: str
    what_included: str
    prices: dict[str, str]          # period → price string (empty for simplified)
    is_free: bool = False            # Мониторинг / Дашборд shown as 0 ₽ with strikethrough
    original_prices: dict[str, str] = field(default_factory=dict)
    is_personal: bool = False        # Персональное внедрение
    is_personal_included: bool = True
    is_divider: bool = False         # pink bottom border (last ПО row before Студия)


@dataclass
class SlideContext:
    mode: str                        # "full" | "simplified"
    periods: list[str]               # ["6 мес", "12 мес"] etc.
    period_labels: dict[str, str]    # "6 мес" → "6 месяцев"
    rows: list[ServiceRow]
    discount: dict[str, str]
    total: dict[str, str]
    benefit: dict[str, str]
    font_size: int


# ── constants ──────────────────────────────────────────────────────────────────

FREE_PRODUCTS = {"Мониторинг", "Дашборд"}

_PERIOD_LABELS = {
    "1 мес":  "1 месяц",
    "3 мес":  "3 месяца",
    "6 мес":  "6 месяцев",
    "12 мес": "12 месяцев",
}

# Ordered list of all products and their input keys + unit declension forms
# forms = (1, 2-4, 5+) in nominative
_PRODUCTS = [
    # (display_name, input_key, unit_forms | None for personal)
    ("Агент Коммуникации",                       "communications",    ("ответ", "ответа", "ответов")),
    ("Агент Ценообразования",                    "pricing",           ("заказ", "заказа", "заказов")),
    ("Планировщик поставок",                     "supply_planner",    ("заказ", "заказа", "заказов")),
    ("SEO PRO (только WB)",                      "seo_pro",           ("заказ", "заказа", "заказов")),
    ("Агент рекламы",                            "ad_agent",          ("заказ", "заказа", "заказов")),
    ("Мониторинг",                               "monitoring",        ("заказ", "заказа", "заказов")),
    ("Дашборд",                                  "dashboard",         ("заказ", "заказа", "заказов")),
    ("Дополнительные сценарии",                  "extra_scenarios",   ("сценарий", "сценария", "сценариев")),
    ("Персональное внедрение",                   "personal_onboarding", None),
    ("Студия: Комплексное ведение кабинета",     "studio_complex",    ("кампания", "кампании", "кампаний")),
    ("Студия: Управление рекламными кампаниями", "studio_ads",        ("кампания", "кампании", "кампаний")),
    ("Студия: Встречи с экспертом",              "studio_meetings",   ("встреча", "встречи", "встреч")),
    ("Студия: Работа аналитика",                 "studio_analytics",  ("час", "часа", "часов")),
]

# Index of last ПО product in _PRODUCTS (before Studio section starts)
_LAST_PO_IDX = 8   # "Персональное внедрение"


# ── helpers ────────────────────────────────────────────────────────────────────

def _pluralize(n: int, forms: tuple[str, str, str]) -> str:
    """Russian plural: 1/2-4/5+"""
    mod100 = n % 100
    if 11 <= mod100 <= 14:
        return forms[2]
    mod10 = n % 10
    if mod10 == 1:
        return forms[0]
    if 2 <= mod10 <= 4:
        return forms[1]
    return forms[2]


def _parse_qty(raw: str) -> tuple[int | None, str]:
    """Parse '50 000' or 'До 10' → (number, prefix).
    Returns (None, '') if unparseable."""
    raw = raw.strip()
    if not raw:
        return None, ""
    m = re.match(r"^(До\s+)?(\d[\d\s]*)$", raw, re.IGNORECASE)
    if m:
        prefix = m.group(1).strip() if m.group(1) else ""
        num = int(re.sub(r"\s+", "", m.group(2)))
        return num, prefix
    return None, ""


def _what_included(
    display_name: str,
    unit_forms: tuple[str, str, str] | None,
    raw_input: str,
    is_personal: bool,
    is_personal_included: bool,
) -> str:
    if is_personal:
        return "✓ Включено" if is_personal_included else "✗ Не включено"

    num, prefix = _parse_qty(raw_input)
    if num is None:
        return raw_input  # pass through as-is

    unit = _pluralize(num, unit_forms)  # type: ignore[arg-type]
    num_fmt = f"{num:,}".replace(",", "\xa0")
    if prefix:
        return f"{prefix} {num_fmt} {unit}"
    return f"{num_fmt} {unit}"


def _parse_price(s: str) -> int:
    """'81 000 ₽' → 81000"""
    digits = re.sub(r"[^\d]", "", s)
    return int(digits) if digits else 0


def _format_price(n: int) -> str:
    if n == 0:
        return "0\xa0₽"
    s = f"{n:,}".replace(",", "\xa0")
    return f"{s}\xa0₽"


def _font_size(visible_rows: int) -> int:
    """Auto-scale: 13 rows → 18 px, 5 rows → 26 px, linear clamp."""
    size = 18 + max(0, 13 - visible_rows)
    return min(26, size)


# ── public API ─────────────────────────────────────────────────────────────────

def build_context(data: SheetData, mode: str = "full", periods: list[str] | None = None) -> SlideContext:
    """Transform raw SheetData into a SlideContext ready for the template."""
    periods = periods or data.periods

    rows: list[ServiceRow] = []
    free_prices_by_period: dict[str, int] = {p: 0 for p in periods}

    for idx, (display_name, input_key, unit_forms) in enumerate(_PRODUCTS):
        raw_input = data.inputs.get(input_key, "").strip()
        is_personal = unit_forms is None

        # Determine if row is "active" (non-zero input)
        if is_personal:
            is_included = raw_input not in ("", "0")
            active = True   # personal onboarding row always shown (included or not)
        else:
            num, _ = _parse_qty(raw_input)
            active = num is not None and num > 0

        if not active:
            continue

        product_prices = data.prices.get(display_name, {})
        is_free = display_name in FREE_PRODUCTS

        prices: dict[str, str] = {}
        original_prices: dict[str, str] = {}

        for p in periods:
            raw_price = product_prices.get(p, "")
            if is_free:
                parsed = _parse_price(raw_price)
                original_prices[p] = raw_price if parsed > 0 else ""
                prices[p] = "0\u00a0₽"
                free_prices_by_period[p] += parsed
            else:
                prices[p] = raw_price

        what = _what_included(
            display_name, unit_forms, raw_input,
            is_personal=is_personal,
            is_personal_included=is_included if is_personal else True,
        )

        rows.append(ServiceRow(
            name=display_name,
            what_included=what,
            prices=prices,
            is_free=is_free,
            original_prices=original_prices,
            is_personal=is_personal,
            is_personal_included=(is_included if is_personal else True),
        ))

    # Mark last ПО row before first Студия row as divider
    _mark_divider(rows)

    # Adjust totals: subtract free-product prices from both итого and выгода
    adjusted_total: dict[str, str] = {}
    adjusted_benefit: dict[str, str] = {}
    for p in periods:
        t = _parse_price(data.total.get(p, ""))
        b = _parse_price(data.benefit.get(p, ""))
        deduct = free_prices_by_period[p]
        adjusted_total[p] = _format_price(max(0, t - deduct)) if t else ""
        adjusted_benefit[p] = _format_price(max(0, b - deduct)) if b else ""

    # In simplified mode, clear per-row prices (keep only what_included)
    if mode == "simplified":
        for row in rows:
            row.prices = {p: "" for p in periods}
            row.original_prices = {}

    return SlideContext(
        mode=mode,
        periods=periods,
        period_labels=_PERIOD_LABELS,
        rows=rows,
        discount=data.discount,
        total=adjusted_total,
        benefit=adjusted_benefit,
        font_size=_font_size(len(rows)),
    )


def _mark_divider(rows: list[ServiceRow]) -> None:
    """Set is_divider=True on the last ПО row when Студия rows follow."""
    studio_exists = any(r.name.startswith("Студия") for r in rows)
    if not studio_exists:
        return
    last_po_idx = -1
    for i, r in enumerate(rows):
        if not r.name.startswith("Студия"):
            last_po_idx = i
    if last_po_idx >= 0:
        rows[last_po_idx].is_divider = True
