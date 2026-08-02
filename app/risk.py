"""Hard risk gates — the LLM never bypasses these."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from app.config import get_settings


@dataclass
class RiskVerdict:
    ok: bool
    reason: str
    clipped_size_pct: float = 0.0


def validate_decision(
    decision: dict[str, Any],
    *,
    equity: float,
    cash: float,
    open_positions: int,
    daily_pnl_pct: float,
    already_holding: bool,
) -> RiskVerdict:
    settings = get_settings()
    action = (decision.get("action") or "hold").lower()
    confidence = float(decision.get("confidence") or 0)
    size_pct = float(decision.get("size_pct_equity") or 0)

    if action == "hold":
        return RiskVerdict(ok=False, reason="hold", clipped_size_pct=0)

    if daily_pnl_pct <= -abs(settings.daily_loss_limit_pct):
        return RiskVerdict(ok=False, reason="daily_loss_limit_hit", clipped_size_pct=0)

    if confidence < settings.min_confidence and action != "close":
        return RiskVerdict(
            ok=False,
            reason=f"confidence {confidence:.2f} < min {settings.min_confidence}",
            clipped_size_pct=0,
        )

    if action == "close":
        if not already_holding:
            return RiskVerdict(ok=False, reason="no_position_to_close", clipped_size_pct=0)
        return RiskVerdict(ok=True, reason="close_ok", clipped_size_pct=0)

    if action in ("buy", "sell"):
        if open_positions >= settings.max_open_positions and not already_holding:
            return RiskVerdict(ok=False, reason="max_open_positions", clipped_size_pct=0)
        clipped = max(0.0, min(size_pct, settings.max_position_pct))
        if clipped <= 0:
            return RiskVerdict(ok=False, reason="size_zero", clipped_size_pct=0)
        notional = equity * clipped
        if action == "buy" and notional > cash * 0.99:
            clipped = max(0.0, (cash * 0.99) / equity) if equity > 0 else 0
            if clipped <= 0:
                return RiskVerdict(ok=False, reason="insufficient_cash", clipped_size_pct=0)
        return RiskVerdict(ok=True, reason="ok", clipped_size_pct=clipped)

    return RiskVerdict(ok=False, reason=f"unknown_action:{action}", clipped_size_pct=0)
