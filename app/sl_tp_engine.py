"""Auto-check open positions against stop-loss / take-profit and close if hit."""

from __future__ import annotations

from typing import Any

from app.execute_path import run_close
from app.positions_live import enrich_open_positions
from app.wallet import dashboard_summary, get_wallet


def check_and_close_levels() -> dict[str, Any]:
    if not get_wallet():
        return {"checked": 0, "closed": []}
    # trailing stops first (updates highs / may close)
    trail = {"updated": 0, "closed": []}
    try:
        from app.trailing_stop import update_trailing_stops

        trail = update_trailing_stops()
    except Exception:
        pass

    dash = dashboard_summary()
    positions = dash.get("active_trades") or []
    closed = list(trail.get("closed") or [])
    for p in positions:
        if (p.get("meta") or {}).get("trailing_stop"):
            continue  # handled by trailing engine
        hit = p.get("level_hit")
        if not hit:
            continue
        reason = "stop_loss_hit" if hit == "at_or_below_stop" else "take_profit_hit"
        meta = p.get("meta") or {}
        # Paper / DCA bags must never trigger a CEX market sell
        force_paper = bool(meta.get("dca_paper")) or str(meta.get("mode") or "paper") in (
            "paper",
            "",
        )
        if meta.get("live_order_id") or str(meta.get("mode") or "").lower() in (
            "live",
            "xportal_guided",
        ):
            force_paper = False
        try:
            fill = run_close(
                symbol=p["symbol"],
                price=float(p.get("mark_price") or p["entry_price"]),
                confidence=1.0,
                strategy=p.get("strategy") or "sl_tp_auto",
                rationale=f"Auto close: {reason}",
                meta={
                    "auto": True,
                    "level_hit": hit,
                    "unrealized_at_close": p.get("unrealized_pnl"),
                    "force_paper": force_paper,
                },
                force_paper=force_paper,
            )
            from app.alerts import add_alert
            from app.notify import notify

            title = f"Auto-closed {p['symbol']}"
            body = f"{reason} · est P&L {p.get('unrealized_pnl')}"
            add_alert(
                "success" if (p.get("unrealized_pnl") or 0) >= 0 else "warn",
                title,
                body,
                {"symbol": p["symbol"], "reason": reason},
            )
            notify(f"Orion {title}", body, level="warn")
            closed.append(
                {
                    "symbol": p["symbol"],
                    "reason": reason,
                    "pnl_est": p.get("unrealized_pnl"),
                    "fill": fill.get("status"),
                }
            )
        except Exception as exc:
            closed.append({"symbol": p["symbol"], "reason": reason, "error": str(exc)})
    return {
        "checked": len(positions),
        "closed": closed,
        "trailing_updated": trail.get("updated", 0),
    }
