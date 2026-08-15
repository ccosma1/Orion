"""Timeframe plan stamped on every long / close / stay-flat idea."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any


TF_SECONDS = {"15m": 15 * 60, "1h": 3600, "4h": 4 * 3600, "1d": 86400}
TF_TO_CHART_RANGE = {"15m": "1d", "1h": "1d", "4h": "1w", "1d": "1m"}

HORIZONS: dict[str, dict[str, Any]] = {
    "scalp": {
        "horizon": "scalp",
        "horizon_label": "Scalp",
        "signal_tf": "15m",
        "chart_tf": "15m",
        "expected_hold": "15m–2h",
        "invalidation_bars": 6,
        "stop_loss_pct": 0.008,
        "take_profit_pct": 0.016,
    },
    "intraday": {
        "horizon": "intraday",
        "horizon_label": "Intraday",
        "signal_tf": "1h",
        "chart_tf": "1h",
        "expected_hold": "2h–12h",
        "invalidation_bars": 4,
        "stop_loss_pct": 0.012,
        "take_profit_pct": 0.024,
    },
    "swing": {
        "horizon": "swing",
        "horizon_label": "Swing",
        "signal_tf": "4h",
        "chart_tf": "4h",
        "expected_hold": "1d–5d",
        "invalidation_bars": 6,
        "stop_loss_pct": 0.02,
        "take_profit_pct": 0.04,
    },
    "position": {
        "horizon": "position",
        "horizon_label": "Position",
        "signal_tf": "1d",
        "chart_tf": "1d",
        "expected_hold": "1d–1w",
        "invalidation_bars": 6,
        "stop_loss_pct": 0.05,
        "take_profit_pct": 0.12,
    },
}

STRATEGY_HORIZON = {
    "momentum_trend": "swing",
    "mean_reversion": "intraday",
    "grok_discretionary": "swing",
    "grid_dca": "swing",
    "arbitrage_scan": "intraday",
    "manual": "swing",
}

HORIZON_ALIASES = {
    "intradaily": "intraday",
    "intra_day": "intraday",
    "intra-day": "intraday",
    "daytrade": "intraday",
    "long_term": "position",
    "longer": "position",
}

TF_TO_HORIZON = {"15m": "scalp", "1h": "intraday", "4h": "swing", "1d": "position"}

PLAN_FIELDS = (
    "horizon",
    "horizon_label",
    "signal_tf",
    "chart_tf",
    "chart_range",
    "expected_hold",
    "invalidation_bars",
    "invalidation_at",
    "invalidation_rule",
    "indicators_tf",
    "rsi_14",
    "trend",
    "source_label",
    "confirm_sentence",
    "plan_chip",
)


def default_sl_tp(horizon: str) -> tuple[float, float]:
    spec = HORIZONS.get(_norm_horizon(horizon), HORIZONS["swing"])
    return float(spec["stop_loss_pct"]), float(spec["take_profit_pct"])


def _norm_horizon(value: str | None) -> str:
    raw = (value or "").strip().lower()
    raw = HORIZON_ALIASES.get(raw, raw)
    if raw in HORIZONS:
        return raw
    return ""


def _norm_tf(value: str | None) -> str:
    raw = (value or "").strip().lower()
    if raw in ("15", "15min", "15m"):
        return "15m"
    if raw in ("60", "60m", "1hr", "1hour", "1h"):
        return "1h"
    if raw in ("240", "4hr", "4hour", "4h"):
        return "4h"
    if raw in ("1day", "1d", "d", "daily"):
        return "1d"
    return raw if raw in TF_SECONDS else ""


def horizon_for_strategy(strategy: str | None, explicit: str | None = None, signal_tf: str | None = None) -> str:
    h = _norm_horizon(explicit)
    if h:
        return h
    tf = _norm_tf(signal_tf)
    if tf and tf in TF_TO_HORIZON:
        return TF_TO_HORIZON[tf]
    return STRATEGY_HORIZON.get((strategy or "").strip().lower(), "swing")


def invalidation_at_iso(signal_tf: str, bars: int, now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    secs = TF_SECONDS.get(signal_tf, 4 * 3600) * max(1, int(bars or 1))
    when = (now + timedelta(seconds=secs)).replace(microsecond=0)
    return when.isoformat()


def source_label_for(source: str | None, indicators_tf: str) -> str:
    src = (source or "").strip().lower()
    if src in ("rule_based_fallback", "rules", "rule"):
        return f"Rules ({indicators_tf} RSI)"
    return "Grok"


def plan_slice(obj: dict[str, Any]) -> dict[str, Any]:
    return {k: obj.get(k) for k in PLAN_FIELDS if obj.get(k) is not None}


def confirm_sentence(cand: dict[str, Any]) -> str:
    coin = str(cand.get("symbol") or "?").split("/")[0]
    act = (cand.get("action") or "buy").lower()
    if act == "close":
        side = "CLOSE"
    elif act in ("buy", "long"):
        side = "LONG"
    else:
        side = "FLAT"
    hold = str(cand.get("expected_hold") or "1d–5d").replace("1d–5d", "1–5d")
    tf = cand.get("signal_tf") or "4h"
    label = cand.get("horizon_label") or "Swing"
    when = cand.get("invalidation_at") or ""
    return f"{coin} {side} · {label} {tf} · hold {hold} · dead if {tf} close beyond SL or after {when}"


def attach_timeframe_plan(
    cand: dict[str, Any],
    *,
    ticker: dict[str, Any] | None = None,
    now: datetime | None = None,
    source: str | None = None,
) -> dict[str, Any]:
    """Fill horizon / TF / invalidation. Never leaves plan fields blank."""
    ticker = ticker or {}
    strategy = cand.get("strategy") or "grok_discretionary"
    horizon = horizon_for_strategy(strategy, cand.get("horizon"), cand.get("signal_tf"))
    spec = HORIZONS[horizon]
    signal_tf = _norm_tf(cand.get("signal_tf")) or spec["signal_tf"]
    chart_tf = _norm_tf(cand.get("chart_tf")) or signal_tf
    bars = cand.get("invalidation_bars")
    try:
        bars = int(bars)
    except (TypeError, ValueError):
        bars = int(spec["invalidation_bars"])
    bars = max(1, bars)
    expected_hold = (cand.get("expected_hold") or spec["expected_hold"] or "").strip() or spec["expected_hold"]
    inv_at = cand.get("invalidation_at")
    if not inv_at:
        inv_at = invalidation_at_iso(signal_tf, bars, now=now)
    rule = (cand.get("invalidation_rule") or "").strip() or (
        f"{signal_tf} close beyond SL or after {bars} bars"
    )
    src = source if source is not None else cand.get("source")
    ind_tf = (
        cand.get("indicators_tf")
        or ticker.get("indicators_tf")
        or signal_tf
    )
    rsi = cand.get("rsi_14")
    if rsi is None:
        rsi = ticker.get("rsi_14")
    if rsi is None:
        rsi = 50.0
    trend = cand.get("trend") or ticker.get("trend") or "flat"
    src_label = cand.get("source_label") or source_label_for(src, str(ind_tf))
    sl = cand.get("stop_loss_pct")
    tp = cand.get("take_profit_pct")
    if sl is None:
        sl = spec["stop_loss_pct"]
    if tp is None:
        tp = spec["take_profit_pct"]

    out = {
        **cand,
        "horizon": spec["horizon"],
        "horizon_label": spec["horizon_label"],
        "signal_tf": signal_tf,
        "chart_tf": chart_tf,
        "chart_range": TF_TO_CHART_RANGE.get(signal_tf, "1w"),
        "expected_hold": expected_hold,
        "invalidation_bars": bars,
        "invalidation_at": inv_at,
        "invalidation_rule": rule,
        "indicators_tf": ind_tf,
        "rsi_14": round(float(rsi), 2),
        "trend": trend,
        "source": src or cand.get("source") or "",
        "source_label": src_label,
        "stop_loss_pct": float(sl),
        "take_profit_pct": float(tp),
        "plan_chip": f"{spec['horizon_label']} · {signal_tf}",
    }
    out["confirm_sentence"] = confirm_sentence(out)
    return out
