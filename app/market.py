"""Public market data + simple indicators (no exchange keys required)."""

from __future__ import annotations

import math
from typing import Any

import time

from app.http_util import get_client

BINANCE_TICKER = "https://api.binance.com/api/v3/ticker/24hr"
BINANCE_KLINES = "https://api.binance.com/api/v3/klines"

_ticker_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_TICKER_TTL = 20.0  # seconds


def _to_binance_symbol(symbol: str) -> str:
    # BTC/USDT -> BTCUSDT
    return symbol.replace("/", "").upper()


def fetch_tickers(symbols: list[str], timeout: float = 15.0) -> list[dict[str, Any]]:
    """Fetch 24h tickers from Binance public API (short TTL cache)."""
    cache_key = ",".join(sorted(symbols))
    hit = _ticker_cache.get(cache_key)
    if hit and time.time() < hit[0]:
        return hit[1]

    wanted = {_to_binance_symbol(s): s for s in symbols}
    out: list[dict[str, Any]] = []
    try:
        client = get_client(timeout)
        resp = client.get(BINANCE_TICKER, timeout=timeout)
        resp.raise_for_status()
        data = resp.json()
    except Exception as exc:
        # Offline / blocked network fallback for demo
        return _demo_tickers(symbols, error=str(exc))

    for row in data:
        sym = row.get("symbol")
        if sym not in wanted:
            continue
        price = float(row["lastPrice"])
        change = float(row["priceChangePercent"])
        high = float(row["highPrice"])
        low = float(row["lowPrice"])
        volume = float(row["quoteVolume"])
        out.append(
            {
                "symbol": wanted[sym],
                "price": price,
                "change_24h_pct": change,
                "high_24h": high,
                "low_24h": low,
                "volume_quote_24h": volume,
                "range_pos": _range_position(price, low, high),
                "source": "binance_public",
            }
        )
    # Preserve requested order; fill missing with demo
    by_sym = {t["symbol"]: t for t in out}
    ordered = []
    for s in symbols:
        if s in by_sym:
            ordered.append(by_sym[s])
        else:
            ordered.extend(_demo_tickers([s], error="symbol_not_found"))
    _ticker_cache[cache_key] = (time.time() + _TICKER_TTL, ordered)
    return ordered


# Chart ranges → Binance interval + candle count (API max 1000 per request)
CHART_RANGES = {
    "1d": {"interval": "15m", "limit": 96, "label": "1 day"},
    "1w": {"interval": "1h", "limit": 168, "label": "1 week"},
    "1m": {"interval": "4h", "limit": 180, "label": "1 month"},
    "3m": {"interval": "12h", "limit": 180, "label": "3 months"},  # ~90 days
    "6m": {"interval": "1d", "limit": 183, "label": "6 months"},
    "1y": {"interval": "1d", "limit": 365, "label": "1 year"},
    "all": {"interval": "1w", "limit": 1000, "label": "All history"},  # ~19y weekly max window
}


def fetch_klines(
    symbol: str,
    interval: str = "1h",
    limit: int = 48,
    timeout: float = 20.0,
) -> list[dict[str, float]]:
    bn = _to_binance_symbol(symbol)
    limit = max(1, min(int(limit), 1000))
    try:
        client = get_client(timeout)
        resp = client.get(
            BINANCE_KLINES,
            params={"symbol": bn, "interval": interval, "limit": limit},
            timeout=timeout,
        )
        resp.raise_for_status()
        raw = resp.json()
        return [
            {
                "time": int(k[0]),
                "open": float(k[1]),
                "high": float(k[2]),
                "low": float(k[3]),
                "close": float(k[4]),
                "volume": float(k[5]),
            }
            for k in raw
        ]
    except Exception:
        return _demo_klines(symbol, limit)


def fetch_klines_paginated(
    symbol: str,
    interval: str = "1d",
    max_candles: int = 3000,
    timeout: float = 25.0,
) -> list[dict[str, float]]:
    """Pull as much history as Binance allows by paging backward (endTime)."""
    bn = _to_binance_symbol(symbol)
    out: list[dict[str, float]] = []
    end_time: int | None = None
    try:
        client = get_client(timeout)
        while len(out) < max_candles:
            params: dict[str, Any] = {"symbol": bn, "interval": interval, "limit": 1000}
            if end_time is not None:
                params["endTime"] = end_time
            resp = client.get(BINANCE_KLINES, params=params, timeout=timeout)
            resp.raise_for_status()
            raw = resp.json()
            if not raw:
                break
            batch = [
                {
                    "time": int(k[0]),
                    "open": float(k[1]),
                    "high": float(k[2]),
                    "low": float(k[3]),
                    "close": float(k[4]),
                    "volume": float(k[5]),
                }
                for k in raw
            ]
            # older batch first when paging back
            out = batch + out
            first_t = int(raw[0][0])
            if end_time is not None and first_t >= end_time:
                break
            end_time = first_t - 1
            if len(raw) < 1000:
                break
        # de-dupe by time
        seen = set()
        uniq = []
        for k in out:
            t = k["time"]
            if t in seen:
                continue
            seen.add(t)
            uniq.append(k)
        uniq.sort(key=lambda x: x["time"])
        return uniq[-max_candles:]
    except Exception:
        return _demo_klines(symbol, min(max_candles, 365))


def fetch_chart(
    symbol: str,
    range_key: str = "1w",
) -> dict[str, Any]:
    """Interactive history: 1d / 1w / 1m / 3m / 6m / 1y / all."""
    rk = (range_key or "1w").lower()
    if rk not in CHART_RANGES:
        rk = "1w"
    conf = CHART_RANGES[rk]
    if "/" not in symbol:
        symbol = f"{symbol}/USDT"
    if rk == "all":
        # Full available daily history (paged)
        klines = fetch_klines_paginated(symbol, interval="1d", max_candles=4000)
        interval_used = "1d"
    else:
        klines = fetch_klines(symbol, interval=conf["interval"], limit=conf["limit"])
        interval_used = conf["interval"]
    closes = [k["close"] for k in klines]
    highs = [k["high"] for k in klines]
    lows = [k["low"] for k in klines]
    volumes = [float(k.get("volume") or 0) for k in klines]
    times = [k.get("time") for k in klines]
    last = closes[-1] if closes else None
    first = closes[0] if closes else None
    change_pct = round((last / first - 1) * 100, 3) if first and last else 0.0
    # RSI(14) for chart overlay
    rsi: list[float | None] = [None] * len(closes)
    if len(closes) > 15:
        period = 14
        gains = losses = 0.0
        for i in range(1, period + 1):
            d = closes[i] - closes[i - 1]
            if d >= 0:
                gains += d
            else:
                losses -= d
        avg_g, avg_l = gains / period, losses / period
        rs = avg_g / avg_l if avg_l > 0 else 100.0
        rsi[period] = 100 - (100 / (1 + rs))
        for i in range(period + 1, len(closes)):
            d = closes[i] - closes[i - 1]
            g, l = max(d, 0.0), max(-d, 0.0)
            avg_g = (avg_g * (period - 1) + g) / period
            avg_l = (avg_l * (period - 1) + l) / period
            rs = avg_g / avg_l if avg_l > 0 else 100.0
            rsi[i] = round(100 - (100 / (1 + rs)), 2)
    return {
        "symbol": symbol,
        "range": rk,
        "range_label": conf["label"],
        "interval": interval_used,
        "count": len(closes),
        "closes": closes,
        "highs": highs,
        "lows": lows,
        "volumes": volumes,
        "rsi": rsi,
        "times": times,
        "last": last,
        "high": max(highs) if highs else None,
        "low": min(lows) if lows else None,
        "change_pct": change_pct,
        "ranges": {k: v["label"] for k, v in CHART_RANGES.items()},
    }


def _demo_klines(symbol: str, limit: int) -> list[dict[str, float]]:
    base = {
        "BTC/USDT": 95000.0,
        "ETH/USDT": 3400.0,
        "SOL/USDT": 180.0,
        "BNB/USDT": 620.0,
        "XRP/USDT": 2.4,
        "EGLD/USDT": 35.0,
    }
    p = base.get(symbol, 100.0)
    import time

    now = int(time.time() * 1000)
    step = 3600_000
    out = []
    for i in range(limit):
        # mild wave
        t = now - (limit - i) * step
        c = p * (1 + 0.02 * math.sin(i / 7) + (i % 11 - 5) * 0.0005)
        out.append(
            {
                "time": t,
                "open": c * 0.999,
                "high": c * 1.005,
                "low": c * 0.995,
                "close": c,
                "volume": 1000 + i,
            }
        )
    return out


def indicators_for_interval(symbol: str, interval: str = "1h", limit: int = 48) -> dict[str, Any]:
    """RSI(14) + SMA trend on a stated candle TF."""
    klines = fetch_klines(symbol, interval=interval, limit=limit)
    closes = [k["close"] for k in klines] if klines else []
    price = closes[-1] if closes else 0.0
    rsi = compute_rsi(closes) if len(closes) >= 15 else 50.0
    sma_fast = _sma(closes, 8) if len(closes) >= 8 else price
    sma_slow = _sma(closes, 21) if len(closes) >= 21 else price
    trend = "up" if sma_fast > sma_slow else "down" if sma_fast < sma_slow else "flat"
    momentum = (closes[-1] / closes[-6] - 1) * 100 if len(closes) >= 6 else 0.0
    return {
        "rsi_14": round(rsi, 2),
        "sma_fast": round(sma_fast, 6) if sma_fast else 0,
        "sma_slow": round(sma_slow, 6) if sma_slow else 0,
        "trend": trend,
        "momentum_6bar_pct": round(momentum, 3),
        "indicators_tf": interval,
    }


def enrich_with_indicators(
    tickers: list[dict[str, Any]],
    interval: str = "1h",
    limit: int = 48,
) -> list[dict[str, Any]]:
    enriched = []
    for t in tickers:
        ind = indicators_for_interval(t["symbol"], interval=interval, limit=limit)
        if not ind.get("sma_fast") and t.get("price"):
            ind["sma_fast"] = t["price"]
            ind["sma_slow"] = t["price"]
        enriched.append({**t, **ind})
    return enriched


def compute_rsi(closes: list[float], period: int = 14) -> float:
    if len(closes) < period + 1:
        return 50.0
    gains, losses = [], []
    for i in range(1, len(closes)):
        diff = closes[i] - closes[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))
    avg_gain = sum(gains[-period:]) / period
    avg_loss = sum(losses[-period:]) / period
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100 - (100 / (1 + rs))


def _sma(values: list[float], n: int) -> float:
    window = values[-n:]
    return sum(window) / len(window)


def _range_position(price: float, low: float, high: float) -> float:
    if high <= low:
        return 0.5
    return max(0.0, min(1.0, (price - low) / (high - low)))


def _demo_tickers(symbols: list[str], error: str = "") -> list[dict[str, Any]]:
    """Deterministic demo prices so the app works offline."""
    base = {
        "BTC/USDT": 95000.0,
        "ETH/USDT": 3400.0,
        "SOL/USDT": 180.0,
        "BNB/USDT": 620.0,
        "XRP/USDT": 2.4,
        "EGLD/USDT": 35.0,
        "EGLD/USDC": 35.0,
    }
    out = []
    for i, s in enumerate(symbols):
        price = base.get(s, 100.0 + i * 10)
        # mild synthetic variation from symbol hash
        jitter = (sum(ord(c) for c in s) % 17 - 8) / 100
        p = price * (1 + jitter * 0.01)
        change = (sum(ord(c) for c in s) % 11) - 5
        out.append(
            {
                "symbol": s,
                "price": round(p, 6),
                "change_24h_pct": float(change),
                "high_24h": round(p * 1.02, 6),
                "low_24h": round(p * 0.98, 6),
                "volume_quote_24h": 1e8 / (i + 1),
                "range_pos": 0.5 + jitter * 0.05,
                "source": "demo_fallback",
                "fallback_error": error,
            }
        )
    return out


def market_regime(tickers: list[dict[str, Any]]) -> str:
    if not tickers:
        return "unknown"
    avg_change = sum(t.get("change_24h_pct", 0) for t in tickers) / len(tickers)
    up = sum(1 for t in tickers if t.get("trend") == "up")
    down = sum(1 for t in tickers if t.get("trend") == "down")
    if abs(avg_change) < 1 and abs(up - down) <= 1:
        return "range"
    if avg_change > 2 or up > down + 1:
        return "bull_momentum"
    if avg_change < -2 or down > up + 1:
        return "bear_momentum"
    return "mixed"
