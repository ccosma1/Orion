"""Build clear trade details: size from wallet, stops, targets, risk/reward."""

from __future__ import annotations

from typing import Any

from app.timeframe_plan import attach_timeframe_plan


def clip(n: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, n))


def size_from_wallet(
    equity: float,
    cash: float,
    size_pct: float,
    max_position_pct: float,
) -> dict[str, float]:
    pct = clip(float(size_pct or 0), 0.0, float(max_position_pct))
    notional = equity * pct
    if notional > cash * 0.99:
        notional = cash * 0.99
        pct = (notional / equity) if equity > 0 else 0.0
    return {
        "size_pct": round(pct, 6),
        "amount_usdt": round(notional, 2),
        "max_affordable_usdt": round(cash * 0.99, 2),
    }


def levels(
    *,
    action: str,
    entry: float,
    stop_loss_pct: float | None,
    take_profit_pct: float | None,
    slippage_pct: float = 0.001,
) -> dict[str, Any]:
    """Compute absolute stop / take-profit prices and risk numbers."""
    action = (action or "buy").lower()
    sl_pct = float(stop_loss_pct if stop_loss_pct is not None else 0.02)
    tp_pct = float(take_profit_pct if take_profit_pct is not None else 0.04)
    slip = abs(float(slippage_pct or 0))

    # Slippage worsens entry
    if action in ("buy",):
        fill = entry * (1 + slip)
        stop_price = fill * (1 - sl_pct)
        take_price = fill * (1 + tp_pct)
        risk_per_unit = fill - stop_price
        reward_per_unit = take_price - fill
    elif action in ("sell", "close"):
        fill = entry * (1 - slip)
        stop_price = fill * (1 + sl_pct)
        take_price = fill * (1 - tp_pct)
        risk_per_unit = stop_price - fill
        reward_per_unit = fill - take_price
    else:
        fill = entry
        stop_price = take_price = entry
        risk_per_unit = reward_per_unit = 0.0

    rr = (reward_per_unit / risk_per_unit) if risk_per_unit > 0 else 0.0
    return {
        "market_price": round(entry, 8),
        "entry_price_est": round(fill, 8),
        "stop_loss_pct": round(sl_pct, 6),
        "take_profit_pct": round(tp_pct, 6),
        "slippage_pct": round(slip, 6),
        "stop_loss_price": round(stop_price, 8),
        "take_profit_price": round(take_price, 8),
        "risk_reward": round(rr, 2),
    }


def enrich_candidate(
    cand: dict[str, Any],
    *,
    equity: float,
    cash: float,
    max_position_pct: float,
) -> dict[str, Any]:
    """Attach full trade ticket fields to a proposal candidate."""
    ticker = cand.pop("_ticker", None) if isinstance(cand, dict) else None
    cand = attach_timeframe_plan(cand, ticker=ticker, source=cand.get("source"))
    # Prefer RSI/trend on the stated signal TF (rules already stamp 1h)
    if cand.get("symbol") and (cand.get("source") or "") != "rule_based_fallback":
        try:
            from app.market import indicators_for_interval

            ind = indicators_for_interval(str(cand["symbol"]), str(cand.get("signal_tf") or "4h"))
            cand["rsi_14"] = ind["rsi_14"]
            cand["trend"] = ind["trend"]
            cand["indicators_tf"] = ind["indicators_tf"]
        except Exception:
            pass
    action = (cand.get("action") or "hold").lower()
    price = float(cand.get("price") or 0)
    sl = cand.get("stop_loss_pct")
    tp = cand.get("take_profit_pct")
    if sl is None:
        sl = 0.02
    if tp is None:
        tp = 0.04
    slip = float(cand.get("slippage_pct") if cand.get("slippage_pct") is not None else 0.001)
    no_short = cand.get("risk_reason") == "no_short_paper_spot" or action in ("sell", "short")

    sizing = size_from_wallet(
        equity,
        cash,
        float(cand.get("clipped_size_pct") or cand.get("size_pct_equity") or 0.05),
        max_position_pct,
    )
    # suggested presets based on wallet
    presets = []
    for label, p in (("Tiny 1%", 0.01), ("Small 2%", 0.02), ("Normal 5%", 0.05), ("Max", max_position_pct)):
        s = size_from_wallet(equity, cash, p, max_position_pct)
        presets.append({"label": label, "size_pct": s["size_pct"], "amount_usdt": s["amount_usdt"]})

    detail = levels(
        action=action if action != "hold" else "buy",
        entry=price or 0,
        stop_loss_pct=float(sl),
        take_profit_pct=float(tp),
        slippage_pct=slip,
    )
    amount = sizing["amount_usdt"]
    qty = (amount / detail["entry_price_est"]) if detail["entry_price_est"] else 0
    risk_usdt = round(amount * float(sl), 2)
    reward_usdt = round(amount * float(tp), 2)
    tf_bit = (
        f"{cand.get('horizon_label') or 'Swing'} {cand.get('signal_tf') or '4h'} · "
        f"hold {cand.get('expected_hold') or '1d–5d'} · "
        f"invalidate after {cand.get('invalidation_bars') or 6}×{cand.get('signal_tf') or '4h'}"
    )
    if no_short:
        summary = "No short — paper spot desk. Stay flat."
    else:
        summary = (
            f"{action.upper()} ~{sizing['amount_usdt']} USDT of {cand.get('symbol')} "
            f"@ ~{detail['entry_price_est']} | SL {detail['stop_loss_price']} "
            f"(-{float(sl)*100:.1f}%) | TP {detail['take_profit_price']} "
            f"(+{float(tp)*100:.1f}%) | R:R {detail['risk_reward']} | slip {slip*100:.2f}% "
            f"| {tf_bit}"
        )

    out = {
        **cand,
        "stop_loss_pct": float(sl),
        "take_profit_pct": float(tp),
        "slippage_pct": slip,
        "clipped_size_pct": sizing["size_pct"],
        "size_pct_equity": sizing["size_pct"],
        "est_notional": sizing["amount_usdt"],
        "amount_usdt": sizing["amount_usdt"],
        "qty_est": round(qty, 8),
        "max_affordable_usdt": sizing["max_affordable_usdt"],
        "wallet_equity": round(equity, 2),
        "wallet_cash": round(cash, 2),
        "size_presets": presets,
        "entry_price_est": detail["entry_price_est"],
        "stop_loss_price": detail["stop_loss_price"],
        "take_profit_price": detail["take_profit_price"],
        "risk_reward": detail["risk_reward"],
        "risk_usdt": risk_usdt,
        "reward_usdt": reward_usdt,
        "trade_summary": summary,
        "tf_summary": tf_bit,
    }
    return out
