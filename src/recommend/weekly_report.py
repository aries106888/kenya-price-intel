"""Owner weekly self-improvement report generator (reports/improvement_YYYY_WW.md)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pandas as pd

from src.models.artifacts import verify_and_load_booster, verify_manifest


def generate_weekly_improvement_report(
    features_path: Path = Path("data/processed/features_weekly.parquet"),
    manifest_path: Path = Path("models/manifest.json"),
    reports_dir: Path = Path("reports"),
) -> Path:
    """Generate reports/improvement_YYYY_WW.md with segments, importance, gaps, experiments."""
    reports_dir.mkdir(parents=True, exist_ok=True)
    now = datetime.now(UTC)
    iso = now.isocalendar()
    out_path = reports_dir / f"improvement_{iso.year}_{iso.week:02d}.md"

    df = pd.read_parquet(features_path)
    manifest = verify_manifest(manifest_path) if manifest_path.is_file() else {}
    metric_rows = manifest.get("metrics", {}).get("rows", [])

    lines = [
        f"# Weekly Model & Data Improvement Report ({iso.year}-W{iso.week:02d})",
        f"Generated: {now.isoformat()}",
        "",
        "## 1. Worst Performing Segments (CV)",
    ]
    if metric_rows:
        mdf = pd.DataFrame(metric_rows).sort_values("lgb_mape", ascending=False).head(5)
        for _, r in mdf.iterrows():
            lines.append(
                f"- `{r['commodity']}` h={r['horizon']}w: MAPE={r['lgb_mape']}%, "
                f"MAE={r['lgb_mae']} KES/kg (seasonal MAE={r['seas_mae']})"
            )
    else:
        lines.append("- No evaluation metrics found in manifest.")

    lines.extend(["", "## 2. Feature Importance (Maize 4w Point Model)"])
    try:
        booster = verify_and_load_booster("maize_h4_p50", manifest_path=manifest_path)
        names = booster.feature_name()
        imps = booster.feature_importance(importance_type="gain")
        top = sorted(zip(names, imps, strict=False), key=lambda x: x[1], reverse=True)[:8]
        for fname, gain in top:
            lines.append(f"- `{fname}`: gain={gain:.1f}")
    except Exception as exc:
        lines.append(f"- Could not load feature importance: {type(exc).__name__}")

    lines.extend(["", "## 3. Priority Data Gaps (Sparse Counties)"])
    county_cov = (
        df.groupby("county", as_index=False)
        .agg(
            markets=("market", "nunique"),
            weeks=("week_start", "nunique"),
            missing_pct=("is_missing_beyond_2w", "mean"),
        )
        .sort_values(["weeks", "markets"])
        .head(8)
    )
    for _, r in county_cov.iterrows():
        lines.append(
            f"- {r['county']}: {int(r['markets'])} markets, {int(r['weeks'])} weeks, "
            f"gap_rate={float(r['missing_pct']) * 100:.1f}%"
        )

    prior_reports = sorted(
        p for p in reports_dir.glob("improvement_*.md") if p.name != out_path.name
    )[-4:]
    lines.extend(["", "## 4. Comparison with Last 4 Reports"])
    if prior_reports:
        for p in prior_reports:
            lines.append(f"- Prior report: `{p.name}`")
    else:
        lines.append("- Baseline report (no prior weekly improvement reports yet).")

    lines.extend(
        [
            "",
            "## 5. Ranked Next Experiments",
            "1. Add county-level fuel/transport proxy (EPRA monthly diesel if robots.txt allows).",
            "2. Test county-hierarchical pooling for sparse counties (<20 weeks of KAMIS history).",
            "3. Tune LightGBM `min_child_samples` and seasonal lag interactions for potatoes.",
        ]
    )

    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path
