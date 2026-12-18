"""KAMIS scraper for Kenyan agricultural market prices."""

from __future__ import annotations

import os
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pandas as pd
from bs4 import BeautifulSoup

from src.scrapers.http_client import SafeHttpClient

KAMIS_HOST = "kamis.kilimo.go.ke"
KAMIS_BASE_URL = "https://kamis.kilimo.go.ke/site/market"

# Map KAMIS product IDs to canonical commodity names
DEFAULT_PRODUCT_IDS: dict[str, str] = {
    "1": "maize",  # Dry Maize
    "64": "beans",  # Beans Rosecoco
    "29": "beans",  # Beans Red Haricot (Wairimu)
    "65": "beans",  # Beans (Mwitemania)
    "66": "beans",  # Beans (Mwezi Moja)
    "67": "beans",  # Beans (Canadian wonder)
    "183": "beans",  # Beans Rosecoco (Nyayo)
    "246": "beans",  # Mixed Beans
    "57": "potatoes",  # Red Irish potato
    "163": "potatoes",  # White Irish Potatoes
}

_CONTROL_CHARS_RE = re.compile(r"[\x00-\x1f\x7f-\x9f]")
_PRICE_UNIT_RE = re.compile(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*(?:/\s*([A-Za-z0-9]+))?\s*$")


def sanitize_text(value: str) -> str:
    """Strip control characters and normalize whitespace from untrusted scraped cells."""
    cleaned = _CONTROL_CHARS_RE.sub(" ", value)
    return " ".join(cleaned.split())


def parse_price_and_unit(raw: str) -> tuple[float | None, str]:
    """Parse KAMIS price cell such as '45.56/Kg' or '-' into (float|None, unit)."""
    text = sanitize_text(raw)
    if not text or text in {"-", "N/A", "na", "null"}:
        return None, "KES/kg"
    m = _PRICE_UNIT_RE.match(text.replace(",", ""))
    if not m:
        return None, "KES/kg"
    val = float(m.group(1))
    unit_raw = (m.group(2) or "kg").lower()
    if unit_raw == "kg":
        return val, "KES/kg"
    return val, f"KES/{unit_raw}"


def parse_kamis_html(
    html: str,
    *,
    canonical_commodity: str,
    fetched_at: str,
    raw_hash: str,
) -> list[dict[str, Any]]:
    """Parse KAMIS HTML table into structured records (treating all text as untrusted)."""
    soup = BeautifulSoup(html, "lxml")
    table = soup.select_one("table")
    if table is None:
        return []

    headers = [sanitize_text(th.get_text()).lower() for th in table.select("thead th")]
    if not headers:
        headers = [sanitize_text(th.get_text()).lower() for th in table.select("tr th")]

    rows: list[dict[str, Any]] = []
    for tr in table.select("tbody tr"):
        cells = [sanitize_text(td.get_text()) for td in tr.select("td")]
        if len(cells) < 9:
            continue
        # Columns: Commodity, Class, Grade, Sex, Market, Wholesale, Retail, Supply, County, Date
        raw_commodity = cells[0]
        classification = cells[1]
        market = cells[4]
        wholesale_val, w_unit = parse_price_and_unit(cells[5])
        retail_val, r_unit = parse_price_and_unit(cells[6])
        supply_raw = cells[7].replace(",", "")
        try:
            supply_volume = float(supply_raw) if supply_raw not in {"", "-"} else None
        except ValueError:
            supply_volume = None
        county = cells[8]
        date_str = cells[9] if len(cells) > 9 else ""

        rows.append(
            {
                "date": date_str,
                "commodity": canonical_commodity,
                "raw_commodity": raw_commodity,
                "classification": classification,
                "market": market,
                "county": county,
                "wholesale_price": wholesale_val,
                "retail_price": retail_val,
                "unit": w_unit if wholesale_val is not None else r_unit,
                "supply_volume": supply_volume,
                "source": "kamis",
                "fetched_at": fetched_at,
                "raw_hash": raw_hash,
            }
        )
    return rows


def scrape_kamis(
    *,
    output_csv: Path = Path("data/raw/kamis/kamis_prices.csv"),
    cache_dir: Path = Path("data/raw/kamis/cache"),
    product_ids: dict[str, str] | None = None,
    per_page: int = 3000,
    delay_seconds: float = 2.0,
) -> pd.DataFrame:
    """Fetch live KAMIS market price tables and write tidy CSV."""
    products = product_ids or DEFAULT_PRODUCT_IDS
    cache_dir.mkdir(parents=True, exist_ok=True)
    output_csv.parent.mkdir(parents=True, exist_ok=True)

    client = SafeHttpClient(
        allowed_hosts=frozenset({KAMIS_HOST}),
        delay_seconds=delay_seconds,
        max_bytes=15 * 1024 * 1024,
    )

    all_rows: list[dict[str, Any]] = []
    fetched_at = datetime.now(UTC).isoformat()

    for pid, canonical in products.items():
        url = f"{KAMIS_BASE_URL}?product={pid}&per_page={per_page}"
        res = client.get(url, expected_content_types=("text/html",))
        cache_file = cache_dir / f"kamis_product_{pid}_{res.sha256[:12]}.html"
        if not cache_file.exists():
            cache_file.write_bytes(res.content)
        html = res.content.decode("utf-8", errors="replace")
        parsed = parse_kamis_html(
            html,
            canonical_commodity=canonical,
            fetched_at=fetched_at,
            raw_hash=res.sha256,
        )
        all_rows.extend(parsed)

    df = pd.DataFrame(all_rows)
    if not df.empty:
        df = df.drop_duplicates(
            subset=[
                "date",
                "commodity",
                "raw_commodity",
                "market",
                "county",
                "wholesale_price",
                "retail_price",
            ]
        )
    tmp_path = output_csv.with_suffix(".csv.tmp")
    df.to_csv(tmp_path, index=False)
    os.replace(tmp_path, output_csv)
    return df
