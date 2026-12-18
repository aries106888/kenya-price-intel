"""Messaging adapters (simulator + Africa's Talking / WhatsApp interfaces) with toll-fraud caps."""

from __future__ import annotations

import os
from abc import ABC, abstractmethod
from collections import defaultdict
from datetime import UTC, datetime

from src.security.crypto import mask_phone


class MessagingBlockedError(ValueError):
    """Raised when outbound send is blocked by kill switch, allowlist, or anti-pumping cap."""


class MessagingAdapter(ABC):
    """Abstract messaging provider interface."""

    @abstractmethod
    def send_sms(self, phone: str, message: str) -> dict[str, str]:
        """Send an SMS message."""


class SimulatorAdapter(MessagingAdapter):
    """Safe local messaging simulator with anti-SMS-pumping and kill-switch enforcement."""

    def __init__(
        self,
        *,
        daily_cap_global: int | None = None,
        daily_cap_per_number: int | None = None,
        allowed_prefix: str | None = None,
    ) -> None:
        self.daily_cap_global = (
            daily_cap_global
            if daily_cap_global is not None
            else int(os.environ.get("SMS_DAILY_CAP_GLOBAL", "500"))
        )
        self.daily_cap_per_number = (
            daily_cap_per_number
            if daily_cap_per_number is not None
            else int(os.environ.get("SMS_DAILY_CAP_PER_NUMBER", "3"))
        )
        self.allowed_prefix = allowed_prefix or os.environ.get(
            "ALLOWED_PHONE_COUNTRY_PREFIX", "+254"
        )
        self.sent_log: list[dict[str, str]] = []
        self._daily_counts: dict[tuple[str, str], int] = defaultdict(int)
        self._global_counts: dict[str, int] = defaultdict(int)

    def send_sms(self, phone: str, message: str) -> dict[str, str]:
        if os.environ.get("MESSAGING_KILL_SWITCH", "false").lower() == "true":
            raise MessagingBlockedError("Outbound messaging disabled by global kill switch.")

        normalized = phone.strip().replace(" ", "")
        if not normalized.startswith(self.allowed_prefix) or not normalized[1:].isdigit():
            raise MessagingBlockedError(
                f"Destination {mask_phone(normalized)} blocked by country allowlist."
            )

        day = datetime.now(UTC).strftime("%Y-%m-%d")
        if self._global_counts[day] >= self.daily_cap_global:
            raise MessagingBlockedError("Global daily SMS spending cap reached.")
        if self._daily_counts[(day, normalized)] >= self.daily_cap_per_number:
            raise MessagingBlockedError(
                f"Per-number daily cap reached for {mask_phone(normalized)}."
            )

        self._global_counts[day] += 1
        self._daily_counts[(day, normalized)] += 1
        entry = {
            "timestamp": datetime.now(UTC).isoformat(),
            "recipient_masked": mask_phone(normalized),
            "message": message[:160],
            "status": "simulated_sent",
        }
        self.sent_log.append(entry)
        return entry
