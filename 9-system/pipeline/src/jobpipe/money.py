"""Costs are reported in euros (error contract); services that bill in USD are converted here."""

from __future__ import annotations

USD_TO_EUR = 0.86


def usd_to_eur(usd: float) -> float:
    return round(usd * USD_TO_EUR, 6)
