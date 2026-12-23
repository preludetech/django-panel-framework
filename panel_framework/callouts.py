"""The tones a callout takes, shared by the templates and the code behind them."""

from __future__ import annotations

#: Most severe first.
CALLOUT_TONES = ("error", "warning", "info", "success")


def callout_tone(tone: str) -> str:
    """`tone`, or `info` when it is not one of the callout tones."""
    return tone if tone in CALLOUT_TONES else "info"
