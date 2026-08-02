from app.backtest import run_backtest
from app.db import init_db
from app.live_orders import list_unsynced, mark_ledger_synced, reconcile_summary, record_live_order
from app.safety import clip_live_notional


def test_backtest_rsi_runs():
    r = run_backtest(symbol="BTC/USDT", interval="1h", limit=120, strategy="rsi_mean_reversion")
    assert r.get("ok") is True
    assert r["bars"] >= 60
    assert "return_pct" in r
    assert "max_drawdown_pct" in r


def test_backtest_sma_runs():
    r = run_backtest(symbol="ETH/USDT", interval="1h", limit=120, strategy="sma_cross")
    assert r.get("ok") is True
    assert r["final_equity"] > 0


def test_live_order_journal():
    init_db()
    jid = record_live_order(
        provider="binance",
        symbol="BTC/USDT",
        side="buy",
        notional=25.0,
        order_id="test-order-1",
    )
    assert jid > 0
    unsynced = list_unsynced(10)
    assert any(u["id"] == jid for u in unsynced)
    mark_ledger_synced(jid)
    summary = reconcile_summary()
    assert "unsynced_count" in summary


def test_live_notional_clip():
    assert clip_live_notional(10) == 10
    assert clip_live_notional(9999) == 250.0
    try:
        clip_live_notional(1)
        assert False, "should raise"
    except ValueError:
        pass
