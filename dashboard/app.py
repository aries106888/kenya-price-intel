"""Internal authenticated Streamlit dashboard for Kenya Food Price Intelligence."""

from __future__ import annotations

import hmac
import os
from pathlib import Path

import pandas as pd
import pyotp
import streamlit as st
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from src.db.models import AlertQueue, AnomalyEvent
from src.db.session import SessionLocal, init_db
from src.models.artifacts import verify_and_load_booster, verify_manifest

st.set_page_config(page_title="Kenya Price Intel (Internal)", layout="wide")

_PH = PasswordHasher()


def _verify_admin_login(username: str, password: str, totp_code: str) -> bool:
    expected_user = os.environ.get("ADMIN_USERNAME", "admin")
    pw_hash = os.environ.get("ADMIN_PASSWORD_HASH", "")
    totp_secret = os.environ.get("ADMIN_TOTP_SECRET", "")

    if not hmac.compare_digest(username.strip(), expected_user):
        return False

    if pw_hash:
        try:
            _PH.verify(pw_hash, password)
        except VerifyMismatchError:
            return False
    else:
        # Dev-only explicit fallback when ADMIN_PASSWORD_HASH is not configured
        dev_pw = os.environ.get("ADMIN_DEV_PASSWORD", "")
        if not dev_pw or not hmac.compare_digest(password, dev_pw):
            return False

    if totp_secret:
        totp = pyotp.TOTP(totp_secret)
        if not totp.verify(totp_code.strip(), valid_window=1):
            return False

    return True


def _require_auth() -> None:
    if st.session_state.get("authenticated"):
        return
    st.title("Internal Analyst & Admin Sign-In")
    st.caption(
        "Private internal dashboard. Never expose publicly without TLS and network controls."
    )
    with st.form("login_form"):
        username = st.text_input("Username")
        password = st.text_input("Password", type="password")
        totp_code = st.text_input("MFA TOTP Code (if configured)")
        submitted = st.form_submit_button("Sign In")
        if submitted:
            if _verify_admin_login(username, password, totp_code):
                st.session_state["authenticated"] = True
                st.session_state["admin_user"] = username.strip()
                st.rerun()
            else:
                st.error("Invalid credentials or TOTP code.")
    st.stop()


def main() -> None:
    init_db()
    _require_auth()

    st.sidebar.success(f"Signed in as: {st.session_state.get('admin_user', 'admin')}")
    if st.sidebar.button("Sign Out"):
        st.session_state.clear()
        st.rerun()

    page = st.sidebar.radio(
        "Navigation",
        ["Market Forecasts", "County Coverage & Accuracy", "Anomaly Feed", "Alert Review Queue"],
    )

    feat_path = Path("data/processed/features_weekly.parquet")
    manifest_path = Path("models/manifest.json")
    if not feat_path.is_file():
        st.warning("Processed features not found. Run Phase 2 pipeline first.")
        return
    df = pd.read_parquet(feat_path)

    if page == "Market Forecasts":
        st.header("Weekly Price History & 1-8 Week Forecast")
        comm = st.selectbox("Commodity", sorted(df["commodity"].unique().tolist()))
        mkts = sorted(df[df["commodity"] == comm]["market"].unique().tolist())
        mkt = st.selectbox("Market", mkts)
        sub = df[(df["commodity"] == comm) & (df["market"] == mkt)].sort_values("week_start")
        st.line_chart(sub.set_index("week_start")["price_kes_kg"])

        if manifest_path.is_file() and not sub.empty:
            horizon = st.slider("Forecast Horizon (weeks)", 1, 8, 4)
            latest = sub.iloc[[-1]]
            from src.features.build_features import FEATURE_COLUMNS

            feat_cols = [c for c in FEATURE_COLUMNS if c in latest.columns]
            p50 = float(
                verify_and_load_booster(f"{comm}_h{horizon}_p50").predict(latest[feat_cols])[0]
            )
            q10 = float(
                verify_and_load_booster(f"{comm}_h{horizon}_q10").predict(latest[feat_cols])[0]
            )
            q90 = float(
                verify_and_load_booster(f"{comm}_h{horizon}_q90").predict(latest[feat_cols])[0]
            )
            c1, c2, c3 = st.columns(3)
            c1.metric("Current (KES/kg)", f"{float(latest['price_kes_kg'].iloc[0]):.2f}")
            c2.metric(f"{horizon}w Forecast (KES/kg)", f"{p50:.2f}")
            c3.metric("80% Interval (q10-q90)", f"{min(q10, q90):.2f} - {max(q10, q90):.2f}")
            st.caption("Statistical forecast only, not a price guarantee.")

    elif page == "County Coverage & Accuracy":
        st.header("County Data Coverage & Model Metrics")
        county_summary = (
            df.groupby("county", as_index=False)
            .agg(markets=("market", "nunique"), weekly_rows=("price_kes_kg", "count"))
            .sort_values("weekly_rows", ascending=False)
        )
        st.dataframe(county_summary, use_container_width=True)
        if manifest_path.is_file():
            m = verify_manifest(manifest_path)
            rows = m.get("metrics", {}).get("rows", [])
            if rows:
                st.subheader("Expanding-Window CV Metrics")
                st.dataframe(pd.DataFrame(rows), use_container_width=True)

    elif page == "Anomaly Feed":
        st.header("Detected Price & Regional Anomalies")
        with SessionLocal() as db:
            events = db.query(AnomalyEvent).order_by(AnomalyEvent.id.desc()).limit(200).all()
        if not events:
            st.info("No anomalies recorded yet. Run anomaly detection job.")
        else:
            ev_df = pd.DataFrame(
                [
                    {
                        "id": e.id,
                        "week": e.week_start,
                        "commodity": e.commodity,
                        "market": e.market,
                        "county": e.county,
                        "severity": e.severity,
                        "type": e.anomaly_type,
                        "score": e.score,
                        "explanation": e.explanation,
                    }
                    for e in events
                ]
            )
            sev_filter = st.multiselect(
                "Severity", ["high", "medium", "low"], default=["high", "medium"]
            )
            st.dataframe(ev_df[ev_df["severity"].isin(sev_filter)], use_container_width=True)

    elif page == "Alert Review Queue":
        st.header("Human Review Gate for High-Severity Public Alerts")
        with SessionLocal() as db:
            pending = (
                db.query(AlertQueue)
                .filter(AlertQueue.status == "pending_review")
                .order_by(AlertQueue.id.desc())
                .all()
            )
            if not pending:
                st.info("No pending alerts in review queue.")
            for item in pending:
                with st.expander(
                    f"#{item.id} [{item.severity.upper()}] {item.commodity} - {item.county}"
                ):
                    st.write("EN:", item.message_en)
                    st.write("SW:", item.message_sw)
                    col_a, col_b = st.columns(2)
                    if col_a.button("Approve", key=f"app_{item.id}"):
                        item.status = "approved"
                        item.reviewed_by = st.session_state.get("admin_user", "admin")
                        db.commit()
                        st.rerun()
                    if col_b.button("Reject", key=f"rej_{item.id}"):
                        item.status = "rejected"
                        item.reviewed_by = st.session_state.get("admin_user", "admin")
                        db.commit()
                        st.rerun()


if __name__ == "__main__":
    main()
