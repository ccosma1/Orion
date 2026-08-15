"""Paper DCA bot: daily / weekly / monthly (or custom hours) scheduled buys."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from app.alerts import add_alert
from app.db import dumps, get_db, loads, row_to_dict, rows_to_list, utcnow
from app.manual_trade import place_manual_trade
from app.timeframe_plan import attach_timeframe_plan, plan_slice
from app.wallet import get_wallet, require_wallet

# Default cap is amount × 8 (user can type 20% of cash instead).
DEFAULT_CAP_FILLS = 8
DEFAULT_SKIP_RSI = 70.0
DEFAULT_CONDITION_TF = "1d"
DEFAULT_PAUSE_DD_PCT = 15.0

# Named schedules → hours
SCHEDULES = {
    "hourly": {"hours": 1.0, "label": "Hourly"},
    "daily": {"hours": 24.0, "label": "Daily"},
    "weekly": {"hours": 24.0 * 7, "label": "Weekly"},
    "monthly": {"hours": 24.0 * 30, "label": "Monthly (~30 days)"},
    "custom": {"hours": None, "label": "Custom hours"},
}


def schedule_presets() -> list[dict[str, Any]]:
    return [
        {"id": k, "label": v["label"], "hours": v["hours"]}
        for k, v in SCHEDULES.items()
    ]


def resolve_interval_hours(schedule: str | None, interval_hours: float | None) -> tuple[float, str]:
    """Return (hours, schedule_id)."""
    sid = (schedule or "daily").lower().strip()
    if sid not in SCHEDULES:
        # allow numeric-like aliases
        if sid in ("week", "7d"):
            sid = "weekly"
        elif sid in ("month", "30d"):
            sid = "monthly"
        elif sid in ("day", "24h"):
            sid = "daily"
        else:
            sid = "custom"
    if sid == "custom" or SCHEDULES[sid]["hours"] is None:
        hours = max(0.25, float(interval_hours or 24))
        return hours, "custom"
    return float(SCHEDULES[sid]["hours"]), sid


def _ensure(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS dca_bots (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            symbol TEXT NOT NULL,
            amount_quote REAL NOT NULL,
            interval_hours REAL NOT NULL,
            stop_loss_pct REAL NOT NULL,
            take_profit_pct REAL NOT NULL,
            active INTEGER NOT NULL DEFAULT 1,
            next_run_at TEXT NOT NULL,
            last_run_at TEXT,
            runs INTEGER NOT NULL DEFAULT 0,
            total_spent REAL NOT NULL DEFAULT 0,
            meta_json TEXT
        )
        """
    )


def list_dca_bots() -> list[dict[str, Any]]:
    with get_db() as conn:
        _ensure(conn)
        rows = rows_to_list(conn.execute("SELECT * FROM dca_bots ORDER BY id DESC").fetchall())
    return [_public_dca(r) for r in rows]


def dca_policy(amount: float, meta: dict[str, Any] | None = None) -> dict[str, Any]:
    """Defaults for existing rows that predate bag fields (stored in meta_json)."""
    meta = meta or {}
    amt = float(amount or 0)
    cap = meta.get("max_allocation_usdt")
    try:
        cap_f = float(cap) if cap is not None else amt * DEFAULT_CAP_FILLS
    except (TypeError, ValueError):
        cap_f = amt * DEFAULT_CAP_FILLS
    skip_rsi = meta.get("skip_if_rsi_above")
    try:
        skip_rsi_f = float(skip_rsi) if skip_rsi is not None else DEFAULT_SKIP_RSI
    except (TypeError, ValueError):
        skip_rsi_f = DEFAULT_SKIP_RSI
    pause_dd = meta.get("pause_drawdown_pct")
    try:
        pause_dd_f = float(pause_dd) if pause_dd is not None else DEFAULT_PAUSE_DD_PCT
    except (TypeError, ValueError):
        pause_dd_f = DEFAULT_PAUSE_DD_PCT
    tp_on = (meta.get("tp_on") or "whole_bag").strip().lower()
    sl_on = (meta.get("sl_on") or "whole_bag").strip().lower()
    if tp_on not in ("whole_bag", "each_buy"):
        tp_on = "whole_bag"
    if sl_on not in ("whole_bag", "each_buy"):
        sl_on = "whole_bag"
    return {
        "max_allocation_usdt": cap_f,
        "skip_if_rsi_above": skip_rsi_f,
        "condition_tf": (
            meta.get("condition_tf")
            if meta.get("condition_tf") in ALLOWED_CONDITION_TF
            else DEFAULT_CONDITION_TF
        ),
        "pause_drawdown_pct": pause_dd_f,
        "tp_on": tp_on,
        "sl_on": sl_on,
        "last_skip_reason": meta.get("last_skip_reason"),
        "paper": True,
    }


def build_dca_preview(
    *,
    amount: float,
    cap: float,
    schedule_label: str,
    skip_rsi: float,
    condition_tf: str,
    take_profit_pct: float,
    tp_on: str,
) -> dict[str, Any]:
    amt = float(amount or 0)
    cap_f = float(cap or 0)
    fills_max = int(cap_f // amt) if amt > 0 else 0
    skip_rule = f"Skip if {condition_tf} RSI ≥ {skip_rsi:g}"
    if tp_on == "whole_bag":
        tp_note = f"Take profit +{float(take_profit_pct) * 100:.0f}% from average bag"
    else:
        tp_note = f"Take profit +{float(take_profit_pct) * 100:.0f}% on each buy"
    return {
        "fills_max": fills_max,
        "spent_cap": round(cap_f, 2),
        "skip_rule": skip_rule,
        "tp_note": tp_note,
        "sentence": (
            f"{schedule_label} ${amt:g} buys, cap ${cap_f:g} → at most {fills_max} fills. "
            f"{skip_rule}. {tp_note}."
        ),
    }


def _public_dca(row: dict[str, Any]) -> dict[str, Any]:
    meta = loads(row.get("meta_json"), {}) or {}
    if not isinstance(meta, dict):
        meta = {}
    pol = dca_policy(float(row.get("amount_quote") or 0), meta)
    spent = float(row.get("total_spent") or 0)
    amt = float(row.get("amount_quote") or 0)
    remaining = max(0.0, float(pol["max_allocation_usdt"]) - spent)
    fills_left = int(remaining // amt) if amt > 0 else 0
    out = {
        **row,
        "meta": meta,
        "active": bool(row.get("active")),
        "schedule": meta.get("schedule") or "custom",
        "schedule_label": meta.get("schedule_label") or _label_for_hours(float(row.get("interval_hours") or 0)),
        **pol,
        "spent": spent,
        "spent_cap": pol["max_allocation_usdt"],
        "remaining": round(remaining, 2),
        "fills_left": fills_left,
        "paper": True,
    }
    out["preview"] = build_dca_preview(
        amount=amt,
        cap=pol["max_allocation_usdt"],
        schedule_label=out["schedule_label"],
        skip_rsi=pol["skip_if_rsi_above"],
        condition_tf=pol["condition_tf"],
        take_profit_pct=float(row.get("take_profit_pct") or 0.1),
        tp_on=pol["tp_on"],
    )
    return out


ALLOWED_CONDITION_TF = ("1d", "4h", "1h")


def fetch_condition_rsi(symbol: str, interval: str = "1d") -> float | None:
    """RSI on an allowlisted TF. None = feed unavailable (caller must skip, not buy)."""
    from app.market import compute_rsi, fetch_klines

    tf = interval if interval in ALLOWED_CONDITION_TF else "1d"
    klines = fetch_klines(symbol, interval=tf, limit=30)
    closes = [k["close"] for k in (klines or [])]
    if len(closes) < 15:
        return None
    return float(compute_rsi(closes))


def evaluate_dca_guards(
    *,
    spent: float,
    amount: float,
    cap: float,
    rsi: float | None,
    skip_if_rsi_above: float,
    bag_entry: float | None,
    mark: float | None,
    pause_drawdown_pct: float,
) -> dict[str, Any]:
    """Pure guards: buy | skip | pause. Skip does not spend."""
    if float(spent) + float(amount) > float(cap) + 1e-9:
        return {"action": "pause", "reason": "cap"}
    if rsi is not None and float(rsi) >= float(skip_if_rsi_above):
        return {
            "action": "skip",
            "reason": f"rsi {float(rsi):.0f} >= {float(skip_if_rsi_above):g}",
        }
    if bag_entry and mark and float(bag_entry) > 0 and float(pause_drawdown_pct) > 0:
        dd = (float(bag_entry) - float(mark)) / float(bag_entry) * 100.0
        if dd >= float(pause_drawdown_pct):
            return {"action": "pause", "reason": "drawdown"}
    return {"action": "buy", "reason": None}


def _label_for_hours(hours: float) -> str:
    for sid, conf in SCHEDULES.items():
        if conf["hours"] is not None and abs(conf["hours"] - hours) < 0.01:
            return conf["label"]
    if abs(hours - 168) < 0.1:
        return "Weekly"
    if abs(hours - 720) < 1 or abs(hours - 730) < 5:
        return "Monthly"
    return f"Every {hours:g}h"


def create_dca_bot(
    *,
    symbol: str,
    amount_quote: float,
    interval_hours: float | None = 24,
    schedule: str | None = "daily",
    stop_loss_pct: float = 0.05,
    take_profit_pct: float = 0.1,
    run_immediately: bool = True,
    max_allocation_usdt: float | None = None,
    skip_if_rsi_above: float | None = None,
    condition_tf: str | None = None,
    pause_drawdown_pct: float | None = None,
    tp_on: str | None = None,
    sl_on: str | None = None,
) -> dict[str, Any]:
    require_wallet()
    symbol = symbol if "/" in symbol else f"{symbol}/USDT"
    amount_quote = float(amount_quote)
    hours, schedule_id = resolve_interval_hours(schedule, interval_hours)
    if amount_quote < 1:
        raise ValueError("DCA amount must be at least 1")

    now = datetime.now(timezone.utc)
    next_run = now if run_immediately else now + timedelta(hours=hours)
    label = SCHEDULES.get(schedule_id, {}).get("label") or _label_for_hours(hours)
    seed_meta = {
        "max_allocation_usdt": max_allocation_usdt,
        "skip_if_rsi_above": skip_if_rsi_above,
        "condition_tf": condition_tf,
        "pause_drawdown_pct": pause_drawdown_pct,
        "tp_on": tp_on,
        "sl_on": sl_on,
    }
    pol = dca_policy(amount_quote, seed_meta)
    plan = attach_timeframe_plan(
        {"symbol": symbol, "action": "buy", "strategy": "grid_dca", "horizon": "position"}
    )
    meta = {
        "mode": "paper",
        "schedule": schedule_id,
        "schedule_label": label,
        **pol,
        **plan_slice(plan),
    }
    preview = build_dca_preview(
        amount=amount_quote,
        cap=pol["max_allocation_usdt"],
        schedule_label=label,
        skip_rsi=pol["skip_if_rsi_above"],
        condition_tf=pol["condition_tf"],
        take_profit_pct=take_profit_pct,
        tp_on=pol["tp_on"],
    )
    with get_db() as conn:
        _ensure(conn)
        cur = conn.execute(
            """
            INSERT INTO dca_bots (
                created_at, symbol, amount_quote, interval_hours, stop_loss_pct, take_profit_pct,
                active, next_run_at, runs, total_spent, meta_json
            ) VALUES (?, ?, ?, ?, ?, ?, 1, ?, 0, 0, ?)
            """,
            (
                utcnow(),
                symbol,
                amount_quote,
                hours,
                stop_loss_pct,
                take_profit_pct,
                next_run.replace(microsecond=0).isoformat(),
                dumps(meta),
            ),
        )
        bot_id = int(cur.lastrowid)
    add_alert("info", "DCA bot created", f"{symbol} · {amount_quote} · {label} · cap {pol['max_allocation_usdt']}")
    if run_immediately:
        run_due_dca_bots()
    bot = get_dca_bot(bot_id)
    if bot:
        bot["preview"] = preview
    return bot  # type: ignore


def get_dca_bot(bot_id: int) -> dict[str, Any] | None:
    with get_db() as conn:
        _ensure(conn)
        row = row_to_dict(conn.execute("SELECT * FROM dca_bots WHERE id = ?", (bot_id,)).fetchone())
    if not row:
        return None
    return _public_dca(row)


def _patch_bot(
    bot_id: int,
    *,
    active: int | None = None,
    next_run_at: str | None = None,
    last_run_at: str | None = None,
    add_spent: float = 0.0,
    increment_runs: bool = False,
    meta_patch: dict[str, Any] | None = None,
) -> None:
    with get_db() as conn:
        row = row_to_dict(conn.execute("SELECT * FROM dca_bots WHERE id = ?", (bot_id,)).fetchone())
        if not row:
            return
        meta = loads(row.get("meta_json"), {}) or {}
        if not isinstance(meta, dict):
            meta = {}
        if meta_patch:
            meta.update(meta_patch)
        sets = ["meta_json = ?"]
        args: list[Any] = [dumps(meta)]
        if active is not None:
            sets.append("active = ?")
            args.append(active)
        if next_run_at is not None:
            sets.append("next_run_at = ?")
            args.append(next_run_at)
        if last_run_at is not None:
            sets.append("last_run_at = ?")
            args.append(last_run_at)
        if increment_runs:
            sets.append("runs = runs + 1")
        if add_spent:
            sets.append("total_spent = total_spent + ?")
            args.append(float(add_spent))
        args.append(bot_id)
        conn.execute(f"UPDATE dca_bots SET {', '.join(sets)} WHERE id = ?", args)


def _bag_position(symbol: str) -> dict[str, Any] | None:
    from app.broker import PaperBroker

    port = PaperBroker().get_portfolio()
    return next((p for p in port.get("positions") or [] if p["symbol"] == symbol), None)


def _position_is_live(meta: dict[str, Any]) -> bool:
    mode = str(meta.get("mode") or "").lower()
    if mode in ("live", "xportal_guided"):
        return True
    if meta.get("live_order_id") or meta.get("live_order") or meta.get("xportal_intent_id"):
        return True
    return False


def _sync_bag_levels(symbol: str, sl_pct: float, tp_pct: float, sl_on: str, tp_on: str) -> dict[str, Any]:
    """Point a paper bag's SL/TP at average entry. Never overwrite a LIVE row."""
    with get_db() as conn:
        row = row_to_dict(conn.execute("SELECT * FROM positions WHERE symbol = ?", (symbol,)).fetchone())
        if not row:
            return {}
        meta = loads(row.get("meta_json"), {}) or {}
        if not isinstance(meta, dict):
            meta = {}
        if _position_is_live(meta):
            return meta
        entry = float(row["entry_price"])
        if sl_on == "whole_bag":
            meta["stop_loss_pct"] = sl_pct
            meta["stop_loss_price"] = entry * (1 - sl_pct)
        if tp_on == "whole_bag":
            meta["take_profit_pct"] = tp_pct
            meta["take_profit_price"] = entry * (1 + tp_pct)
        meta["tp_on"] = tp_on
        meta["sl_on"] = sl_on
        meta["dca_paper"] = 1
        meta["mode"] = "paper"
        conn.execute("UPDATE positions SET meta_json = ? WHERE symbol = ?", (dumps(meta), symbol))
    return meta


def _maybe_close_bag(symbol: str, sl_pct: float, tp_pct: float, sl_on: str, tp_on: str, mark: float) -> dict[str, Any] | None:
    pos = _bag_position(symbol)
    if not pos:
        return None
    entry = float(pos.get("entry_price") or 0)
    if entry <= 0 or mark <= 0:
        return None
    hit = None
    if tp_on == "whole_bag" and mark >= entry * (1 + float(tp_pct)):
        hit = "bag_tp"
    if sl_on == "whole_bag" and mark <= entry * (1 - float(sl_pct)):
        hit = "bag_sl"
    if not hit:
        return None
    fill = place_manual_trade(
        symbol=symbol,
        action="close",
        amount_usdt=0,
        stop_loss_pct=sl_pct,
        take_profit_pct=tp_pct,
        rationale=f"DCA whole-bag {hit}",
        force_paper=True,
    )
    add_alert("success", f"DCA bag {hit} {symbol}", f"avg {entry} · mark {mark}")
    return fill


def set_dca_active(bot_id: int, active: bool) -> dict[str, Any]:
    with get_db() as conn:
        _ensure(conn)
        conn.execute("UPDATE dca_bots SET active = ? WHERE id = ?", (1 if active else 0, bot_id))
    bot = get_dca_bot(bot_id)
    if not bot:
        raise ValueError("DCA bot not found")
    return bot


def delete_dca_bot(bot_id: int) -> dict[str, Any]:
    with get_db() as conn:
        _ensure(conn)
        conn.execute("DELETE FROM dca_bots WHERE id = ?", (bot_id,))
    return {"ok": True, "id": bot_id}


def run_due_dca_bots() -> dict[str, Any]:
    """Execute any DCA buys that are due (paper). Safe no-op if no wallet."""
    if not get_wallet():
        return {"ran": 0, "results": [], "skipped": "no_wallet"}
    now = datetime.now(timezone.utc)
    results = []
    with get_db() as conn:
        _ensure(conn)
        bots = rows_to_list(conn.execute("SELECT * FROM dca_bots WHERE active = 1").fetchall())

    for bot in bots:
        try:
            next_run = datetime.fromisoformat(str(bot["next_run_at"]).replace("Z", "+00:00"))
            if next_run.tzinfo is None:
                next_run = next_run.replace(tzinfo=timezone.utc)
        except Exception:
            next_run = now
        if next_run > now:
            continue
        hours = float(bot["interval_hours"] or 24)
        next_at = (now + timedelta(hours=hours)).replace(microsecond=0).isoformat()
        meta = loads(bot.get("meta_json"), {}) or {}
        if not isinstance(meta, dict):
            meta = {}
        amount = float(bot["amount_quote"])
        spent = float(bot.get("total_spent") or 0)
        sl_pct = float(bot["stop_loss_pct"])
        tp_pct = float(bot["take_profit_pct"])
        pol = dca_policy(amount, meta)
        cap = float(pol["max_allocation_usdt"])
        skip_rsi = float(pol["skip_if_rsi_above"])
        cond_tf = str(pol["condition_tf"])
        pause_dd = float(pol["pause_drawdown_pct"])
        tp_on = pol["tp_on"]
        sl_on = pol["sl_on"]
        try:
            from app.market import fetch_tickers

            px = fetch_tickers([bot["symbol"]])
            mark = float((px[0]["price"] if px else 0) or 0)
        except Exception:
            mark = 0.0
        pos = _bag_position(bot["symbol"])
        bag_entry = float(pos["entry_price"]) if pos else None
        if pos and mark:
            closed = _maybe_close_bag(bot["symbol"], sl_pct, tp_pct, sl_on, tp_on, mark)
            if closed:
                results.append({"id": bot["id"], "status": "bag_closed", "fill": closed.get("status")})
                _patch_bot(
                    bot["id"],
                    last_run_at=utcnow(),
                    next_run_at=next_at,
                    meta_patch={"last_skip_reason": None},
                )
                continue
        try:
            rsi = fetch_condition_rsi(bot["symbol"], cond_tf)
        except Exception:
            rsi = None
        if rsi is None:
            _patch_bot(
                bot["id"],
                last_run_at=utcnow(),
                next_run_at=next_at,
                meta_patch={"last_skip_reason": "rsi_unavailable"},
            )
            add_alert("info", f"DCA skip {bot['symbol']}", "rsi_unavailable")
            results.append({"id": bot["id"], "status": "skipped", "reason": "rsi_unavailable"})
            continue
        guard = evaluate_dca_guards(
            spent=spent,
            amount=amount,
            cap=cap,
            rsi=rsi,
            skip_if_rsi_above=skip_rsi,
            bag_entry=bag_entry,
            mark=mark or None,
            pause_drawdown_pct=pause_dd,
        )
        if guard["action"] == "pause":
            _patch_bot(
                bot["id"],
                active=0,
                last_run_at=utcnow(),
                meta_patch={"last_skip_reason": guard["reason"]},
            )
            add_alert("warn", f"DCA bot #{bot['id']} paused", str(guard["reason"]))
            results.append({"id": bot["id"], "status": "paused", "reason": guard["reason"]})
            continue
        if guard["action"] == "skip":
            # Advance next_run; do NOT increment total_spent
            _patch_bot(
                bot["id"],
                last_run_at=utcnow(),
                next_run_at=next_at,
                meta_patch={"last_skip_reason": guard["reason"]},
            )
            add_alert("info", f"DCA skip {bot['symbol']}", str(guard["reason"]))
            results.append({"id": bot["id"], "status": "skipped", "reason": guard["reason"]})
            continue
        try:
            # xPortal LIVE: each DCA creates a guided intent + paper mirror (user signs in xPortal)
            # CEX LIVE: keep force paper for auto DCA (never auto-spend on CEX without intent)
            from app.wallet import is_live_session

            w = get_wallet()
            xportal_live = bool(
                is_live_session() and w and w.get("provider") == "xportal"
            )
            fill = place_manual_trade(
                symbol=bot["symbol"],
                action="buy",
                amount_usdt=amount,
                stop_loss_pct=sl_pct,
                take_profit_pct=tp_pct,
                slippage_pct=0.001,
                rationale=f"DCA bot #{bot['id']} scheduled buy"
                + (" [xPortal guided]" if xportal_live else " [paper-only auto]"),
                force_paper=not xportal_live,
            )
            _patch_bot(
                bot["id"],
                last_run_at=utcnow(),
                next_run_at=next_at,
                increment_runs=True,
                add_spent=amount,
                meta_patch={"last_skip_reason": None},
            )
            _sync_bag_levels(bot["symbol"], sl_pct, tp_pct, sl_on, tp_on)
            if mark:
                _maybe_close_bag(bot["symbol"], sl_pct, tp_pct, sl_on, tp_on, mark)
            add_alert(
                "success",
                f"DCA buy {bot['symbol']}",
                f"Bot #{bot['id']} spent {amount}",
            )
            results.append({"id": bot["id"], "status": "filled", "fill": fill.get("status")})
        except Exception as exc:
            add_alert("warn", f"DCA bot #{bot['id']} failed", str(exc))
            _patch_bot(
                bot["id"],
                last_run_at=utcnow(),
                next_run_at=next_at,
                meta_patch={"last_skip_reason": "error"},
            )
            results.append({"id": bot["id"], "status": "error", "error": str(exc)})

    return {"ran": len(results), "results": results}
