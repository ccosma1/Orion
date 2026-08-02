from app.cycle import propose_cycle
from app.db import init_db
from app.research import score_methods
from app.risk import validate_decision


def test_score_methods_bullish():
    tickers = [
        {"symbol": "BTC/USDT", "change_24h_pct": 4.0, "trend": "up"},
        {"symbol": "ETH/USDT", "change_24h_pct": 3.0, "trend": "up"},
    ]
    r = score_methods(tickers)
    assert r["regime"] in ("bull_momentum", "mixed")
    assert "momentum_trend" in r["scores"]
    assert r["recommendation"]["primary"]


def test_risk_blocks_low_confidence():
    v = validate_decision(
        {"action": "buy", "confidence": 0.1, "size_pct_equity": 0.05},
        equity=10_000,
        cash=10_000,
        open_positions=0,
        daily_pnl_pct=0,
        already_holding=False,
    )
    assert not v.ok
    assert "confidence" in v.reason


def test_risk_clips_size():
    v = validate_decision(
        {"action": "buy", "confidence": 0.9, "size_pct_equity": 0.5},
        equity=10_000,
        cash=10_000,
        open_positions=0,
        daily_pnl_pct=0,
        already_holding=False,
    )
    assert v.ok
    assert v.clipped_size_pct <= 0.10


def test_propose_does_not_require_execute():
    init_db()
    p = propose_cycle()
    assert p["status"] == "pending"
    assert "candidates" in p
    assert p["id"]
