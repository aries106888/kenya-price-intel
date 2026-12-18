"""Unit tests for Phase 5 English and Swahili SMS/WhatsApp templates."""

from __future__ import annotations

from src.messaging.templates import format_sms_forecast, format_whatsapp_forecast


def test_sms_length_language_and_safety() -> None:
    for lang in ("en", "sw"):
        sms = format_sms_forecast(
            commodity="maize",
            market="Wakulima Market Nairobi",
            current_kes_kg=55.0,
            forecast_kes_kg=59.0,
            horizon_weeks=4,
            language=lang,
        )
        assert len(sms) <= 160
        assert "KES" in sms
        assert "/kg" in sms
        assert "STOP" in sms


def test_whatsapp_includes_interval_and_disclaimer() -> None:
    wa_en = format_whatsapp_forecast(
        commodity="beans",
        market="Gikomba",
        county="Nairobi",
        current_kes_kg=140.0,
        forecast_kes_kg=148.0,
        q10_kes_kg=132.0,
        q90_kes_kg=165.0,
        horizon_weeks=4,
        best_market="Thika",
        best_net_kes_kg=151.0,
        language="en",
    )
    assert "not a price guarantee" in wa_en.lower()
    assert "132.0" in wa_en and "165.0" in wa_en

    wa_sw = format_whatsapp_forecast(
        commodity="potatoes",
        market="Karatina",
        county="Nyeri",
        current_kes_kg=60.0,
        forecast_kes_kg=65.0,
        q10_kes_kg=54.0,
        q90_kes_kg=76.0,
        horizon_weeks=2,
        language="sw",
    )
    assert "Viazi" in wa_sw
    assert "si uhakika wa bei" in wa_sw.lower()
