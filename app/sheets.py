"""Google Sheets reader — uses public CSV export, no credentials required.

The spreadsheet must be shared as "Anyone with the link can view".
"""
from __future__ import annotations

import csv
import io
import re
import urllib.request
from dataclasses import dataclass

# Period value in D2 → ordered list of period keys
PERIOD_MAP: dict[str, list[str]] = {
    "6,12":     ["6 мес", "12 мес"],
    "3,6,12":   ["3 мес", "6 мес", "12 мес"],
    "1,3,6,12": ["1 мес", "3 мес", "6 мес", "12 мес"],
}

# Old-format: period → column index (0-based); cols are B(1мес) C(3мес) D(6мес) E(12мес)
_OLD_COL: dict[str, int] = {"1 мес": 1, "3 мес": 2, "6 мес": 3, "12 мес": 4}

# Input section always occupies rows 1-13; price section starts at row 15 (0-indexed 14)
_PRICE_START = 14

# Input-parameter search substrings (lowercase) → internal key
_INPUT_LABELS: dict[str, str] = {
    "количество ответов":                         "communications",
    "количество заказов/месяц (ценообразование)": "pricing",
    "количество заказов/месяц (планировщик":       "supply_planner",
    "количество заказов/месяц (seo":               "seo_pro",
    "количество заказов/месяц (агент рекламы)":    "ad_agent",
    "количество заказов/месяц (мониторинг)":       "monitoring",
    "количество заказов/месяц (дашборд)":          "dashboard",
    "количество дополнительных сценариев":         "extra_scenarios",
    "персональное внедрение":                      "personal_onboarding",
    "студия. комплексное ведение":                 "studio_complex",
    "студия. управление рекламными":               "studio_ads",
    "студия консалтинг. кол-во встреч":            "studio_meetings",
    "студия консалтинг. кол-во часов":             "studio_analytics",
}

# Display name → search substring (lowercase) used only in the price section
PRODUCT_SEARCH: dict[str, str] = {
    "Агент Коммуникации":                       "агент коммуникации",
    "Агент Ценообразования":                    "агент ценообразования",
    "Планировщик поставок":                     "планировщик поставок",
    "SEO PRO (только WB)":                      "seo pro (только wb)",
    "Агент рекламы":                            "агент рекламы",
    "Мониторинг":                               "мониторинг",
    "Дашборд":                                  "дашборд",
    "Дополнительные сценарии":                  "дополнительные сценарии",
    "Персональное внедрение":                   "персональное внедрение",
    "Студия: Комплексное ведение кабинета":     "студия: комплексное",
    "Студия: Управление рекламными кампаниями": "студия: управление",
    "Студия: Встречи с экспертом":              "студия: встречи",
    "Студия: Работа аналитика":                 "студия: работа аналитика",
}


@dataclass
class SheetData:
    inputs: dict[str, str]
    periods: list[str]                     # e.g. ["6 мес", "12 мес"]
    prices: dict[str, dict[str, str]]      # product → {period → price_str}
    discount: dict[str, str]               # period → "20%"
    total: dict[str, str]                  # period → "6 294 600 ₽"
    benefit: dict[str, str]                # period → "893 000 ₽"


# ── fetch ─────────────────────────────────────────────────────────────────────

def _csv_url(spreadsheet_id: str, gid: str | None) -> str:
    url = f"https://docs.google.com/spreadsheets/d/{spreadsheet_id}/export?format=csv"
    if gid:
        url += f"&gid={gid}"
    return url


def _pad(row: list, width: int = 6) -> list[str]:
    """Pad row to width and normalise non-breaking spaces to regular spaces."""
    cells = [str(c).replace("\xa0", " ").strip() for c in row]
    return cells + [""] * max(0, width - len(cells))


def _fetch_csv(spreadsheet_id: str, gid: str | None = None) -> list[list[str]]:
    url = _csv_url(spreadsheet_id, gid)
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        raw = resp.read()
    text = raw.decode("utf-8", errors="replace")
    return [_pad(r) for r in csv.reader(io.StringIO(text))]


# ── helpers ────────────────────────────────────────────────────────────────────

def _find(rows: list[list[str]], needle: str, start: int = 0) -> int:
    needle = needle.lower()
    for i in range(start, len(rows)):
        if rows[i] and needle in rows[i][0].lower():
            return i
    return -1


# ── readers ────────────────────────────────────────────────────────────────────

def _read_inputs(rows: list[list[str]]) -> dict[str, str]:
    """Read input params from the first 14 rows only (avoids leaking into price section)."""
    result: dict[str, str] = {v: "" for v in _INPUT_LABELS.values()}
    for row in rows[:_PRICE_START]:
        a = row[0].lower()
        for label, key in _INPUT_LABELS.items():
            if label in a:
                result[key] = row[1]
                break
    return result


def _read_period(rows: list[list[str]]) -> list[str]:
    """Return active period list from D2 (col index 3)."""
    for row in rows[:20]:
        val = re.sub(r"\s+", "", row[3])
        if val in PERIOD_MAP:
            return PERIOD_MAP[val]
    return PERIOD_MAP["3,6,12"]


def _read_prices(
    rows: list[list[str]], periods: list[str]
) -> dict[str, dict[str, str]]:
    """Read prices from the price section (rows 14+) only."""
    price_rows = rows[_PRICE_START:]
    result: dict[str, dict[str, str]] = {}

    for display_name, search in PRODUCT_SEARCH.items():
        prices: dict[str, str] = {}

        # ── new format: one row per product×period, period in col D ──────────
        for row in price_rows:
            if search in row[0].lower() and row[3].strip() in periods:
                if re.search(r"\d", row[1]):   # skip non-numeric placeholders like "+"
                    prices[row[3].strip()] = row[1]

        if prices:
            result[display_name] = prices
            continue

        # ── old format: one row per product, prices in cols B/C/D/E ──────────
        for row in price_rows:
            if search in row[0].lower():
                temp: dict[str, str] = {}
                for period in periods:
                    col = _OLD_COL.get(period)
                    if col is not None:
                        temp[period] = row[col]
                # Only accept if at least one price contains actual digits
                if any(re.search(r"\d", v) for v in temp.values()):
                    prices = temp
                    break

        result[display_name] = prices or {p: "" for p in periods}

    return result


def _read_totals(
    rows: list[list[str]], periods: list[str]
) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    discount: dict[str, str] = {}
    total: dict[str, str] = {}
    benefit: dict[str, str] = {}

    # ── new format: "Итого 6 месяцев" rows with discount in col C ────────────
    _tokens = {
        "1 мес":  ["итого 1 мес", "итого за 1"],
        "3 мес":  ["итого 3 мес", "итого за 3"],
        "6 мес":  ["итого 6 мес", "итого за 6"],
        "12 мес": ["итого 12 мес", "итого за 12"],
    }
    for row in rows:
        a = row[0].lower()
        for period, tokens in _tokens.items():
            if period in periods and any(t in a for t in tokens):
                total[period] = row[1]
                m = re.search(r"(\d+)%", row[2])
                discount[period] = (m.group(1) + "%") if m else ""

    # ── old format: single "Скидка" and "Итого со скидкой" rows ──────────────
    if not total:
        sk = _find(rows, "скидка", 80)
        it = _find(rows, "итого со скидкой", 80)
        if sk >= 0 and it >= 0:
            for p in periods:
                col = _OLD_COL.get(p)
                if col is not None:
                    discount[p] = rows[sk][col]
                    total[p] = rows[it][col]

    # ── "Ваша выгода" — search near the bottom ────────────────────────────────
    vy = _find(rows, "ваша выгода", 90)
    if vy >= 0:
        for p in periods:
            col = _OLD_COL.get(p)
            if col is not None and rows[vy][col]:
                benefit[p] = rows[vy][col]
    # new-format fallback: separate rows per period
    if not benefit:
        for row in rows:
            if "ваша выгода" in row[0].lower() and row[3].strip() in periods:
                benefit[row[3].strip()] = row[1]

    for p in periods:
        discount.setdefault(p, "")
        total.setdefault(p, "")
        benefit.setdefault(p, "")

    return discount, total, benefit


# ── public API ─────────────────────────────────────────────────────────────────

_ALL_PERIODS = ["1 мес", "3 мес", "6 мес", "12 мес"]


def read_sheet(spreadsheet_id: str, gid: str | None = None) -> SheetData:
    rows = _fetch_csv(spreadsheet_id, gid)
    inputs = _read_inputs(rows)
    periods = _read_period(rows)
    prices = _read_prices(rows, _ALL_PERIODS)
    discount, total, benefit = _read_totals(rows, _ALL_PERIODS)
    return SheetData(
        inputs=inputs,
        periods=periods,
        prices=prices,
        discount=discount,
        total=total,
        benefit=benefit,
    )
