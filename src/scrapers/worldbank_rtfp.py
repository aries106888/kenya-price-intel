"""World Bank / WFP historical Kenya food prices downloader with checksum and schema validation."""

from __future__ import annotations

import hashlib
import io
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd

from src.scrapers.http_client import SafeHttpClient, SecurityFetchError

ALLOWED_WB_HOSTS = frozenset(
    {
        "data.humdata.org",
        "s3.us-east-1.amazonaws.com",
        "microdata.worldbank.org",
        "datacatalogfiles.worldbank.org",
        "objects.githubusercontent.com",
    }
)
HDX_KENYA_PACKAGE_API = (
    "https://data.humdata.org/api/3/action/package_show?id=wfp-food-prices-for-kenya"
)

REQUIRED_COLUMNS_ANY = (
    {"date", "market", "commodity", "price"},
    {"date", "mktname", "cmname", "price"},
)


def validate_wfp_schema(df: pd.DataFrame) -> None:
    """Ensure downloaded CSV has expected food price schema."""
    cols = {c.lower().strip() for c in df.columns}
    if not any(req.issubset(cols) for req in REQUIRED_COLUMNS_ANY):
        raise ValueError(f"Unexpected schema columns: {sorted(cols)}")
    if df.empty:
        raise ValueError("Downloaded food price CSV is empty")


def normalize_wfp_dataframe(
    df: pd.DataFrame,
    *,
    fetched_at: str,
    raw_hash: str,
) -> pd.DataFrame:
    """Normalize WFP/World Bank Kenya CSV into standard tidy columns."""
    # HDX WFP CSVs sometimes have HXL tag row (#date, #adm1+name, ...) as row 0
    if not df.empty and str(df.iloc[0].get("date", "")).startswith("#"):
        df = df.iloc[1:].copy()

    df.columns = [c.lower().strip() for c in df.columns]
    # Filter to maize, beans, potatoes
    comm_col = "commodity" if "commodity" in df.columns else "cmname"
    market_col = "market" if "market" in df.columns else "mktname"
    county_col = (
        "admin1" if "admin1" in df.columns else ("admname" if "admname" in df.columns else None)
    )

    def _map_commodity(name: object) -> str | None:
        s = str(name).lower()
        if "maize" in s and "flour" not in s and "bran" not in s:
            return "maize"
        if "bean" in s:
            return "beans"
        if "potato" in s and "sweet" not in s:
            return "potatoes"
        return None

    df["canonical_commodity"] = df[comm_col].map(_map_commodity)
    df = df[df["canonical_commodity"].notna()].copy()

    out = pd.DataFrame(
        {
            "date": pd.to_datetime(df["date"], errors="coerce").dt.strftime("%Y-%m-%d"),
            "commodity": df["canonical_commodity"],
            "raw_commodity": df[comm_col].astype(str),
            "market": df[market_col].astype(str),
            "county": df[county_col].astype(str) if county_col else "",
            "price": pd.to_numeric(df["price"], errors="coerce"),
            "unit": df["unit"].astype(str) if "unit" in df.columns else "KG",
            "pricetype": df["pricetype"].astype(str) if "pricetype" in df.columns else "Retail",
            "currency": df["currency"].astype(str) if "currency" in df.columns else "KES",
            "source": "worldbank_wfp",
            "fetched_at": fetched_at,
            "raw_hash": raw_hash,
        }
    )
    out = out[out["date"].notna() & out["price"].notna()].copy()
    return out


def fetch_worldbank_wfp(
    *,
    output_csv: Path = Path("data/raw/worldbank/kenya_food_prices.csv"),
    cache_dir: Path = Path("data/raw/worldbank/cache"),
    expected_sha256: str | None = None,
) -> pd.DataFrame:
    """Download WFP/World Bank Kenya food prices CSV, verify checksum and schema."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    output_csv.parent.mkdir(parents=True, exist_ok=True)

    client = SafeHttpClient(
        allowed_hosts=ALLOWED_WB_HOSTS,
        delay_seconds=1.0,
        max_bytes=50 * 1024 * 1024,
    )
    meta_res = client.get(
        HDX_KENYA_PACKAGE_API,
        expected_content_types=("application/json",),
        check_robots=False,
    )
    meta = json.loads(meta_res.content.decode("utf-8"))
    resources = meta.get("result", {}).get("resources", [])
    csv_url = None
    for res in resources:
        url = str(res.get("download_url") or res.get("url") or "")
        fmt = str(res.get("format") or "").lower()
        if fmt == "csv" or url.lower().endswith(".csv"):
            host = (urlparse(url).hostname or "").lower()
            if host in ALLOWED_WB_HOSTS:
                csv_url = url
                break

    if not csv_url:
        raise SecurityFetchError("No allowlisted CSV resource found in HDX Kenya package")

    csv_res = client.get(
        csv_url,
        expected_content_types=(
            "text/csv",
            "text/plain",
            "application/octet-stream",
            "application/csv",
        ),
        check_robots=False,
        allow_allowlisted_redirects=True,
    )
    actual_sha = hashlib.sha256(csv_res.content).hexdigest()
    if expected_sha256 and actual_sha != expected_sha256:
        raise SecurityFetchError(
            f"Checksum mismatch for {csv_url}: expected {expected_sha256}, got {actual_sha}"
        )

    raw_cache = cache_dir / f"wfp_kenya_{actual_sha[:12]}.csv"
    if not raw_cache.exists():
        raw_cache.write_bytes(csv_res.content)

    # Record checksum sidecar for auditability
    checksum_file = cache_dir / "latest_sha256.txt"
    checksum_file.write_text(f"{actual_sha}  {raw_cache.name}\n", encoding="utf-8")

    raw_df = pd.read_csv(io.BytesIO(csv_res.content), low_memory=False)
    validate_wfp_schema(raw_df)
    fetched_at = datetime.now(UTC).isoformat()
    norm_df = normalize_wfp_dataframe(raw_df, fetched_at=fetched_at, raw_hash=actual_sha)

    tmp_path = output_csv.with_suffix(".csv.tmp")
    norm_df.to_csv(tmp_path, index=False)
    os.replace(tmp_path, output_csv)
    return norm_df
