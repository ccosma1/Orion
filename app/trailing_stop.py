"""Trailing stop: raise stop as price moves in favor; close if trail hit."""

from __future__ import annotations

from typing import Any

from app.alerts import add_alert
from app.db import dumps, get_db, loads, rows_to_list
from app.execute_path import run_close
from app.positions_live import enrich_open_positions
from app.wallet import get_wallet


def enable_trailing_on_position(symbol: str, trail_pct: float = 0.02) -> dict[str, Any]:
    """Attach trailing stop % to an open position (long)."""
    trail_pct = max(0.005, min(0.25, float(trail_pct)))
    with get_db() as conn:
        row = conn.execute("SELECT * FROM positions WHERE symbol = ?", (symbol,)).fetchone()
        if not row:
            raise ValueError(f"No open position for {symbol}")
        meta = loads(row["meta_json"], {})
        entry = float(row["entry_price"])
        high = float(meta.get("trail_high") or entry)
        stop = high * (1 - trail_pct)
        meta["trailing_stop"] = True
        meta["trail_pct"] = trail_pct
        meta["trail_high"] = high
        meta["stop_loss_price"] = stop
        meta["stop_loss_pct"] = trail_pct
        conn.execute(
            "UPDATE positions SET meta_json = ? WHERE symbol = ?",
            (dumps(meta), symbol),
        )
    add_alert("info", f"Trailing stop on {symbol}", f"Trail {trail_pct*100:.1f}% from high")
    return {"ok": True, "symbol": symbol, "trail_pct": trail_pct, "stop_loss_price": stop}


def update_trailing_stops() -> dict[str, Any]:
    """Update highs / stops; close if mark <= trailing stop."""
    if not get_wallet():
        return {"updated": 0, "closed": []}
    with get_db() as conn:
        positions = rows_to_list(conn.execute("SELECT * FROM positions").fetchall())
        for p in positions:
            p["meta"] = loads(p.get("meta_json"), {})
    positions = enrich_open_positions(positions)
    updated = 0
    closed = []
    for p in positions:
        meta = p.get("meta") or {}
        if not meta.get("trailing_stop"):
            continue
        trail_pct = float(meta.get("trail_pct") or 0.02)
        mark = float(p.get("mark_price") or p["entry_price"])
        high = float(meta.get("trail_high") or p["entry_price"])
        if mark > high:
            high = mark
            meta["trail_high"] = high
            meta["stop_loss_price"] = high * (1 - trail_pct)
            with get_db() as conn:
                conn.execute(
                    "UPDATE positions SET meta_json = ? WHERE symbol = ?",
                    (dumps(meta), p["symbol"]),
                )
            updated += 1
        stop = float(meta.get("stop_loss_price") or 0)
        if stop and mark <= stop:
            try:
                fill = run_close(
                    symbol=p["symbol"],
                    price=mark,
                    confidence=1.0,
                    strategy="trailing_stop",
                    rationale=f"Trailing stop hit @ {mark} (trail {trail_pct*100:.1f}%)",
                    meta={"auto": True, "trailing": True, "trail_high": high},
                )
                add_alert(
                    "success" if (p.get("unrealized_pnl") or 0) >= 0 else "warn",
                    f"Trailing stop closed {p['symbol']}",
                    f"P&L est {p.get('unrealized_pnl')}",
                )
                closed.append({"symbol": p["symbol"], "fill": fill.get("status"), "mark": mark})
            except Exception as exc:
                closed.append({"symbol": p["symbol"], "error": str(exc)})
    return {"updated": updated, "closed": closed}
