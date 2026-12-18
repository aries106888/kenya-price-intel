"""NASA POWER daily weather scraper (PRECTOTCORR rainfall and T2M temperature) per county."""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import yaml

from src.scrapers.http_client import SafeHttpClient

NASA_HOST = "power.larc.nasa.gov"
NASA_ENDPOINT = "https://power.larc.nasa.gov/api/temporal/daily/point"


def load_counties(config_path: Path = Path("config/counties.yaml")) -> dict[str, dict[str, Any]]:
    """Load county coordinates from YAML config."""
    data = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    return dict(data.get("counties", {}))


def parse_nasa_power_json(
    payload: dict[str, Any],
    *,
    county_key: str,
    county_name: str,
    fetched_at: str,
    raw_hash: str,
) -> list[dict[str, Any]]:
    """Parse NASA POWER daily point JSON into tidy rows, filtering sentinel -999 values."""
    params = payload.get("properties", {}).get("parameter", {})
    rain_map: dict[str, float] = params.get("PRECTOTCORR", {})
    temp_map: dict[str, float] = params.get("T2M", {})
    dates = sorted(set(rain_map.keys()) | set(temp_map.keys()))
    rows: list[dict[str, Any]] = []
    for d in dates:
        if len(d) != 8 or not d.isdigit():
            continue
        iso_date = f"{d[:4]}-{d[4:6]}-{d[6:8]}"
        rain_val = rain_map.get(d)
        temp_val = temp_map.get(d)
        # NASA POWER uses -999.0 as missing sentinel
        rain_clean = None if rain_val is None or float(rain_val) <= -900 else float(rain_val)
        temp_clean = None if temp_val is None or float(temp_val) <= -900 else float(temp_val)
        rows.append(
            {
                "date": iso_date,
                "county_key": county_key,
                "county": county_name,
                "rainfall_mm": rain_clean,
                "temp_c": temp_clean,
                "source": "nasa_power",
                "fetched_at": fetched_at,
                "raw_hash": raw_hash,
            }
        )
    return rows


def scrape_nasa_power(
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    config_path: Path = Path("config/counties.yaml"),
    output_csv: Path = Path("data/raw/nasa_power/weather_daily.csv"),
    cache_dir: Path = Path("data/raw/nasa_power/cache"),
    delay_seconds: float = 1.0,
) -> pd.DataFrame:
    """Fetch daily rainfall and temperature for configured Kenyan counties."""
    now = datetime.now(UTC)
    if end_date is None:
        end_date = (now - timedelta(days=3)).strftime("%Y%m%d")
    if start_date is None:
        start_date = (now - timedelta(days=365 * 3)).strftime("%Y%m%d")

    counties = load_counties(config_path)
    cache_dir.mkdir(parents=True, exist_ok=True)
    output_csv.parent.mkdir(parents=True, exist_ok=True)

    client = SafeHttpClient(
        allowed_hosts=frozenset({NASA_HOST}),
        delay_seconds=delay_seconds,
        max_bytes=10 * 1024 * 1024,
    )

    all_rows: list[dict[str, Any]] = []
    fetched_at = now.isoformat()

    for county_key, info in counties.items():
        lat = float(info["lat"])
        lon = float(info["lon"])
        county_name = str(info["name"])
        url = (
            f"{NASA_ENDPOINT}?parameters=PRECTOTCORR,T2M"
            f"&community=AG&longitude={lon}&latitude={lat}"
            f"&start={start_date}&end={end_date}&format=JSON"
        )
        res = client.get(
            url,
            expected_content_types=("application/json",),
            check_robots=False,  # NASA POWER API endpoint
        )
        cache_file = cache_dir / f"nasa_{county_key}_{res.sha256[:12]}.json"
        if not cache_file.exists():
            cache_file.write_bytes(res.content)
        payload = json.loads(res.content.decode("utf-8"))
        all_rows.extend(
            parse_nasa_power_json(
                payload,
                county_key=county_key,
                county_name=county_name,
                fetched_at=fetched_at,
                raw_hash=res.sha256,
            )
        )

    df = pd.DataFrame(all_rows)
    tmp_path = output_csv.with_suffix(".csv.tmp")
    df.to_csv(tmp_path, index=False)
    os.replace(tmp_path, output_csv)
    return df
