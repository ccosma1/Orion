"""Simple paper backtest on public klines (no LIVE, educational only)."""

from __future__ import annotations

from typing import Any

from app.market import fetch_klines


def _rsi(closes: list[float], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) <= period:
        return out
    gains = 0.0
    losses = 0.0
    for i in range(1, period + 1):
        d = closes[i] - closes[i - 1]
        if d >= 0:
            gains += d
        else:
            losses -= d
    avg_g = gains / period
    avg_l = losses / period
    rs = avg_g / avg_l if avg_l > 0 else 100.0
    out[period] = 100 - (100 / (1 + rs))
    for i in range(period + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        g = max(d, 0.0)
        l = max(-d, 0.0)
        avg_g = (avg_g * (period - 1) + g) / period
        avg_l = (avg_l * (period - 1) + l) / period
        rs = avg_g / avg_l if avg_l > 0 else 100.0
        out[i] = 100 - (100 / (1 + rs))
    return out


def _sma(closes: list[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(closes)
    if len(closes) < period:
        return out
    s = sum(closes[:period])
    out[period - 1] = s / period
    for i in range(period, len(closes)):
        s += closes[i] - closes[i - period]
        out[i] = s / period
    return out


def run_backtest(
    symbol: str = "BTC/USDT",
    interval: str = "1h",
    limit: int = 240,
    strategy: str = "rsi_mean_reversion",
    start_cash: float = 10_000.0,
    fee_pct: float = 0.1,
) -> dict[str, Any]:
    """
    Strategies:
      - rsi_mean_reversion: buy RSI<30, sell RSI>70
      - sma_cross: buy SMA20>SMA50, sell opposite
    """
    if "/" not in symbol:
        symbol = f"{symbol}/USDT"
    bars = fetch_klines(symbol, interval=interval, limit=max(60, min(int(limit), 1000)))
    closes = [float(b["close"]) for b in bars]
    if len(closes) < 60:
        return {
            "ok": False,
            "error": "Not enough candles for backtest",
            "symbol": symbol,
        }

    rsi = _rsi(closes, 14)
    sma20 = _sma(closes, 20)
    sma50 = _sma(closes, 50)

    cash = float(start_cash)
    qty = 0.0
    entry = 0.0
    trades: list[dict[str, Any]] = []
    equity_curve: list[float] = []

    for i in range(len(closes)):
        px = closes[i]
        mark = cash + qty * px
        equity_curve.append(round(mark, 2))

        if strategy == "sma_cross":
            if sma20[i] is None or sma50[i] is None:
                continue
            bull = sma20[i] > sma50[i]
            if qty <= 0 and bull and cash > 0:
                spend = cash * 0.95
                fee = spend * (fee_pct / 100)
                qty = (spend - fee) / px
                cash -= spend
                entry = px
                trades.append({"i": i, "side": "buy", "price": px, "qty": round(qty, 8)})
            elif qty > 0 and not bull:
                proceeds = qty * px
                fee = proceeds * (fee_pct / 100)
                cash += proceeds - fee
                pnl = (px - entry) * qty - fee
                trades.append({"i": i, "side": "sell", "price": px, "pnl": round(pnl, 2)})
                qty = 0.0
        else:
            # rsi_mean_reversion default
            r = rsi[i]
            if r is None:
                continue
            if qty <= 0 and r < 30 and cash > 0:
                spend = cash * 0.95
                fee = spend * (fee_pct / 100)
                qty = (spend - fee) / px
                cash -= spend
                entry = px
                trades.append({"i": i, "side": "buy", "price": px, "qty": round(qty, 8), "rsi": r})
            elif qty > 0 and r > 70:
                proceeds = qty * px
                fee = proceeds * (fee_pct / 100)
                cash += proceeds - fee
                pnl = (px - entry) * qty - fee
                trades.append({"i": i, "side": "sell", "price": px, "pnl": round(pnl, 2), "rsi": r})
                qty = 0.0

    # close open at end
    if qty > 0:
        px = closes[-1]
        proceeds = qty * px
        fee = proceeds * (fee_pct / 100)
        cash += proceeds - fee
        pnl = (px - entry) * qty - fee
        trades.append({"i": len(closes) - 1, "side": "sell", "price": px, "pnl": round(pnl, 2), "forced": True})
        qty = 0.0

    final = cash
    ret_pct = ((final / start_cash) - 1) * 100 if start_cash else 0
    sells = [t for t in trades if t["side"] == "sell"]
    wins = sum(1 for t in sells if float(t.get("pnl") or 0) > 0)
    peak = start_cash
    max_dd = 0.0
    for e in equity_curve:
        peak = max(peak, e)
        if peak > 0:
            max_dd = max(max_dd, (peak - e) / peak * 100)

    return {
        "ok": True,
        "symbol": symbol,
        "interval": interval,
        "strategy": strategy,
        "bars": len(closes),
        "start_cash": start_cash,
        "final_equity": round(final, 2),
        "return_pct": round(ret_pct, 2),
        "trades": len(trades),
        "round_trips": len(sells),
        "win_rate_pct": round((wins / len(sells) * 100) if sells else 0, 1),
        "max_drawdown_pct": round(max_dd, 2),
        "equity_curve": equity_curve[:: max(1, len(equity_curve) // 60)],
        "last_trades": trades[-8:],
        "note": "Paper simulation only. Fees simplified. Not financial advice.",
    }
