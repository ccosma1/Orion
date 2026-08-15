"""Live mark-to-market for open positions: unrealized P&L, win/loss vs entry/SL/TP."""

from __future__ import annotations

from typing import Any

from app.market import enrich_with_indicators, fetch_tickers
from app.wallet import symbol_list_for_quote


def _prices_map(symbols: list[str] | None = None) -> dict[str, float]:
    syms = symbols or symbol_list_for_quote()
    try:
        tickers = enrich_with_indicators(fetch_tickers(syms))
        return {t["symbol"]: float(t["price"]) for t in tickers}
    except Exception:
        return {}


def enrich_open_positions(positions: list[dict[str, Any]], prices: dict[str, float] | None = None) -> list[dict[str, Any]]:
    """Add mark price, unrealized PnL $, %, status vs SL/TP."""
    px = prices or _prices_map([p["symbol"] for p in positions] or None)
    out = []
    for p in positions:
        meta = p.get("meta") or {}
        entry = float(p.get("entry_price") or 0)
        qty = float(p.get("qty") or 0)
        sym = p.get("symbol")
        mark = float(px.get(sym) or entry or 0)
        cost = entry * qty
        value = mark * qty
        # long-only MVP
        unrealized = value - cost
        unrealized_pct = ((mark / entry) - 1.0) * 100 if entry > 0 else 0.0
        sl = meta.get("stop_loss_price")
        tp = meta.get("take_profit_price")
        sl_pct = meta.get("stop_loss_pct")
        tp_pct = meta.get("take_profit_pct")
        if sl is None and sl_pct is not None and entry:
            sl = entry * (1 - float(sl_pct))
        if tp is None and tp_pct is not None and entry:
            tp = entry * (1 + float(tp_pct))

        result = "flat"
        if unrealized > 0.01:
            result = "winning"
        elif unrealized < -0.01:
            result = "losing"

        hit = None
        if sl is not None and mark <= float(sl):
            hit = "at_or_below_stop"
        elif tp is not None and mark >= float(tp):
            hit = "at_or_above_target"

        distance_to_sl_pct = ((mark - float(sl)) / mark * 100) if sl and mark else None
        distance_to_tp_pct = ((float(tp) - mark) / mark * 100) if tp and mark else None

        horizon = meta.get("horizon_label") or meta.get("horizon") or ""
        signal_tf = meta.get("signal_tf") or ""
        plan_label = " ".join(x for x in (str(horizon), str(signal_tf)) if x).strip() or None
        out.append(
            {
                **p,
                "mark_price": round(mark, 8),
                "cost_basis": round(cost, 2),
                "market_value": round(value, 2),
                "unrealized_pnl": round(unrealized, 2),
                "unrealized_pnl_pct": round(unrealized_pct, 3),
                "result": result,
                "result_label": (
                    f"WIN +{unrealized:.2f}" if result == "winning"
                    else f"LOSS {unrealized:.2f}" if result == "losing"
                    else "FLAT"
                ),
                "stop_loss_price": float(sl) if sl is not None else None,
                "take_profit_price": float(tp) if tp is not None else None,
                "level_hit": hit,
                "distance_to_sl_pct": round(distance_to_sl_pct, 3) if distance_to_sl_pct is not None else None,
                "distance_to_tp_pct": round(distance_to_tp_pct, 3) if distance_to_tp_pct is not None else None,
                "mode": meta.get("mode") or "paper",
                "horizon": meta.get("horizon"),
                "horizon_label": meta.get("horizon_label") or horizon,
                "signal_tf": signal_tf or None,
                "chart_tf": meta.get("chart_tf") or signal_tf or None,
                "chart_range": meta.get("chart_range"),
                "expected_hold": meta.get("expected_hold"),
                "invalidation_at": meta.get("invalidation_at"),
                "invalidation_bars": meta.get("invalidation_bars"),
                "invalidation_rule": meta.get("invalidation_rule"),
                "plan_label": plan_label,
                "entry_price": entry,
            }
        )
    return out


def portfolio_unrealized(positions_enriched: list[dict[str, Any]]) -> dict[str, float]:
    total = sum(float(p.get("unrealized_pnl") or 0) for p in positions_enriched)
    wins = sum(1 for p in positions_enriched if p.get("result") == "winning")
    losses = sum(1 for p in positions_enriched if p.get("result") == "losing")
    return {
        "unrealized_total": round(total, 2),
        "open_winning": wins,
        "open_losing": losses,
    }
