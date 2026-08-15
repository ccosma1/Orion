"""Timeframe plan, no silent short-as-buy, and bag-aware DCA."""

from __future__ import annotations

from datetime import datetime, timezone

from app.config import get_settings
from app.cycle import resolve_spot_action
from app.db import get_db, init_db
from app.dca_bot import (
    create_dca_bot,
    evaluate_dca_guards,
    get_dca_bot,
    run_due_dca_bots,
)
from app.timeframe_plan import (
    PLAN_FIELDS,
    attach_timeframe_plan,
    default_sl_tp,
)
from app.wallet import connect_wallet


def test_timeframe_defaults_never_blank():
    for strategy in ("momentum_trend", "mean_reversion", "grok_discretionary", "other_thing"):
        c = attach_timeframe_plan(
            {"symbol": "BTC/USDT", "action": "buy", "strategy": strategy}
        )
        for field in PLAN_FIELDS:
            assert c.get(field) not in (None, ""), f"{strategy} missing {field}"
        assert c["horizon"] in ("scalp", "intraday", "swing", "position")
        assert c["signal_tf"] in ("15m", "1h", "4h", "1d")


def test_horizon_sl_tp_defaults():
    assert default_sl_tp("scalp") == (0.008, 0.016)
    assert default_sl_tp("intraday") == (0.012, 0.024)
    assert default_sl_tp("intradaily") == (0.012, 0.024)
    assert default_sl_tp("swing") == (0.02, 0.04)
    assert default_sl_tp("position") == (0.05, 0.12)
    mom = attach_timeframe_plan({"strategy": "momentum_trend", "action": "buy"})
    assert mom["horizon"] == "swing"
    assert mom["signal_tf"] == "4h"
    assert mom["stop_loss_pct"] == 0.02
    assert mom["take_profit_pct"] == 0.04
    mr = attach_timeframe_plan({"strategy": "mean_reversion", "action": "buy"})
    assert mr["horizon"] == "intraday"
    assert mr["signal_tf"] == "1h"
    assert mr["stop_loss_pct"] == 0.012
    assert mr["take_profit_pct"] == 0.024


def test_invalidation_at_is_in_the_future():
    now = datetime.now(timezone.utc)
    c = attach_timeframe_plan(
        {"symbol": "ETH/USDT", "action": "buy", "strategy": "momentum_trend"},
        now=now,
    )
    at = datetime.fromisoformat(str(c["invalidation_at"]).replace("Z", "+00:00"))
    if at.tzinfo is None:
        at = at.replace(tzinfo=timezone.utc)
    assert at > now


def test_sell_without_position_is_not_executed_as_buy():
    action, reason = resolve_spot_action("sell", None)
    assert action == "sell"
    assert reason == "no_short_paper_spot"
    action, reason = resolve_spot_action("short", None)
    assert reason == "no_short_paper_spot"
    action, reason = resolve_spot_action("sell", "long")
    assert action == "close"
    assert reason is None
    action, reason = resolve_spot_action("buy", None)
    assert action == "buy"
    assert reason is None


def _iso_db(tmp_path, monkeypatch):
    dbfile = tmp_path / "tf_dca.db"
    monkeypatch.setattr(get_settings(), "database_path", str(dbfile))
    init_db()
    connect_wallet(provider="demo", starting_balance=10_000)


def test_dca_skip_on_high_rsi_does_not_increment_total_spent(tmp_path, monkeypatch):
    _iso_db(tmp_path, monkeypatch)
    monkeypatch.setattr("app.dca_bot.fetch_condition_rsi", lambda *a, **k: 82.0)
    bot = create_dca_bot(
        symbol="BTC/USDT",
        amount_quote=50,
        schedule="daily",
        run_immediately=True,
        skip_if_rsi_above=70,
    )
    assert bot["total_spent"] == 0
    assert bot["runs"] == 0
    assert bot["last_skip_reason"]
    assert "rsi" in str(bot["last_skip_reason"]).lower()
    again = run_due_dca_bots()
    bot2 = get_dca_bot(bot["id"])
    assert bot2["total_spent"] == 0
    assert (again.get("results") or []) == [] or bot2["total_spent"] == 0


def test_dca_cap_pauses(tmp_path, monkeypatch):
    _iso_db(tmp_path, monkeypatch)
    monkeypatch.setattr("app.dca_bot.fetch_condition_rsi", lambda *a, **k: 40.0)
    bot = create_dca_bot(
        symbol="ETH/USDT",
        amount_quote=100,
        schedule="hourly",
        run_immediately=True,
        max_allocation_usdt=100,
        skip_if_rsi_above=70,
    )
    assert bot["total_spent"] >= 100
    with get_db() as conn:
        conn.execute(
            "UPDATE dca_bots SET next_run_at = ? WHERE id = ?",
            ("2000-01-01T00:00:00+00:00", bot["id"]),
        )
    ran = run_due_dca_bots()
    bot2 = get_dca_bot(bot["id"])
    assert bot2["active"] is False
    assert bot2["last_skip_reason"] == "cap"
    assert bot2["total_spent"] == bot["total_spent"]
    assert any(r.get("reason") == "cap" for r in ran.get("results") or [])


def test_dca_guards_unit():
    skip = evaluate_dca_guards(
        spent=0,
        amount=50,
        cap=400,
        rsi=75,
        skip_if_rsi_above=70,
        bag_entry=None,
        mark=None,
        pause_drawdown_pct=15,
    )
    assert skip["action"] == "skip"
    pause = evaluate_dca_guards(
        spent=400,
        amount=50,
        cap=400,
        rsi=40,
        skip_if_rsi_above=70,
        bag_entry=None,
        mark=None,
        pause_drawdown_pct=15,
    )
    assert pause["action"] == "pause"
    assert pause["reason"] == "cap"


def test_dca_rsi_unavailable_does_not_spend(tmp_path, monkeypatch):
    _iso_db(tmp_path, monkeypatch)
    monkeypatch.setattr("app.dca_bot.fetch_condition_rsi", lambda *a, **k: None)
    bot = create_dca_bot(
        symbol="BTC/USDT",
        amount_quote=50,
        schedule="daily",
        run_immediately=True,
    )
    assert bot["total_spent"] == 0
    assert bot["last_skip_reason"] == "rsi_unavailable"


def test_sync_bag_levels_skips_live_row(tmp_path, monkeypatch):
    from app.dca_bot import _sync_bag_levels
    from app.db import dumps

    _iso_db(tmp_path, monkeypatch)
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO positions (symbol, side, qty, entry_price, opened_at, strategy, meta_json)
            VALUES ('BTC/USDT', 'long', 1, 100, '2026-01-01T00:00:00+00:00', 'x', ?)
            """,
            (dumps({"mode": "live", "live_order_id": "abc", "stop_loss_price": 90}),),
        )
    meta = _sync_bag_levels("BTC/USDT", 0.05, 0.1, "whole_bag", "whole_bag")
    assert meta.get("mode") == "live"
    assert meta.get("stop_loss_price") == 90
    assert not meta.get("dca_paper")
