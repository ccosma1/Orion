"""
Simple cross-venue price gap scanner (public data only).

MVP: detect spread ideas between public spot prices. Execution is always paper
against the connected practice wallet unless live is explicitly enabled later.
"""

from __future__ import annotations

from typing import Any

from app.db import dumps, get_db, utcnow
from app.http_util import get_client

# Liquid pairs we can compare across free public endpoints
PAIRS = [
    ("BTC", "USDT"),
    ("ETH", "USDT"),
    ("SOL", "USDT"),
]


def _binance() -> dict[str, float]:
    out: dict[str, float] = {}
    try:
        c = get_client(12.0)
        r = c.get("https://api.binance.com/api/v3/ticker/price", timeout=12.0)
        r.raise_for_status()
        for row in r.json():
            sym = row["symbol"]
            for base, quote in PAIRS:
                if sym == f"{base}{quote}":
                    out[f"{base}/{quote}"] = float(row["price"])
    except Exception:
        pass
    return out


def _kraken() -> dict[str, float]:
    # Kraken uses XBT for BTC
    map_pair = {"XXBTZUSD": "BTC/USDT", "XETHZUSD": "ETH/USDT", "SOLUSD": "SOL/USDT"}
    out: dict[str, float] = {}
    try:
        c = get_client(12.0)
        r = c.get(
            "https://api.kraken.com/0/public/Ticker",
            params={"pair": "XBTUSD,ETHUSD,SOLUSD"},
            timeout=12.0,
        )
        r.raise_for_status()
        result = r.json().get("result") or {}
        for k, v in result.items():
            pair = map_pair.get(k)
            if not pair:
                # try fuzzy
                if "XBT" in k:
                    pair = "BTC/USDT"
                elif "ETH" in k and "ETH" == k[:3] or "XETH" in k:
                    pair = "ETH/USDT"
                elif "SOL" in k:
                    pair = "SOL/USDT"
            if pair and v.get("c"):
                out[pair] = float(v["c"][0])
    except Exception:
        pass
    return out


def _coinbase() -> dict[str, float]:
    out: dict[str, float] = {}
    for base, _ in PAIRS:
        product = f"{base}-USD"
        try:
            c = get_client(10.0)
            r = c.get(f"https://api.exchange.coinbase.com/products/{product}/ticker", timeout=10.0)
            if r.status_code == 200:
                out[f"{base}/USDT"] = float(r.json()["price"])
        except Exception:
            continue
    return out


def _demo_venues() -> dict[str, dict[str, float]]:
    """Offline-friendly synthetic venues so arb always demos."""
    base = {"BTC/USDT": 95000.0, "ETH/USDT": 3400.0, "SOL/USDT": 180.0}
    return {
        "demo_A": {k: v * 1.000 for k, v in base.items()},
        "demo_B": {k: v * 1.004 for k, v in base.items()},  # ~0.4% higher
        "demo_C": {k: v * 0.997 for k, v in base.items()},
    }


def scan_arbitrage(min_spread_pct: float = 0.15) -> dict[str, Any]:
    """
    Find buy-low / sell-high gaps across venues.
    Fees+slippage haircut applied (~0.20% round-trip default).
    """
    venues: dict[str, dict[str, float]] = {}
    b = _binance()
    if b:
        venues["binance"] = b
    k = _kraken()
    if k:
        venues["kraken"] = k
    cb = _coinbase()
    if cb:
        venues["coinbase"] = cb

    offline = False
    if len(venues) < 2:
        venues = _demo_venues()
        offline = True

    fee_rt = 0.20  # % round-trip estimate
    opportunities: list[dict[str, Any]] = []

    symbols = set()
    for prices in venues.values():
        symbols |= set(prices.keys())

    for sym in sorted(symbols):
        quotes = []
        for venue, prices in venues.items():
            if sym in prices:
                quotes.append((venue, prices[sym]))
        if len(quotes) < 2:
            continue
        quotes.sort(key=lambda x: x[1])
        low_v, low_p = quotes[0]
        high_v, high_p = quotes[-1]
        if low_p <= 0:
            continue
        spread = (high_p - low_p) / low_p * 100
        net = spread - fee_rt
        if spread < min_spread_pct:
            continue
        opportunities.append(
            {
                "id": f"{sym}:{low_v}->{high_v}",
                "symbol": sym,
                "buy_venue": low_v,
                "sell_venue": high_v,
                "buy_price": round(low_p, 6),
                "sell_price": round(high_p, 6),
                "spread_pct": round(spread, 4),
                "est_net_pct_after_fees": round(net, 4),
                "actionable": net > 0.05,
                "type": "cross_venue_spot",
                "note": "Paper simulation. Real arb needs balances on both venues + fast transfer.",
            }
        )

    opportunities.sort(key=lambda x: x["est_net_pct_after_fees"], reverse=True)

    summary = {
        "created_at": utcnow(),
        "offline_demo_prices": offline,
        "venues": list(venues.keys()),
        "fee_round_trip_pct": fee_rt,
        "opportunities": opportunities[:20],
        "count_actionable": sum(1 for o in opportunities if o["actionable"]),
        "blurb": (
            "Offline demo spreads" if offline else "Live public prices"
        )
        + f" · {len(opportunities)} gaps · {sum(1 for o in opportunities if o['actionable'])} maybe profitable after fees",
    }

    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS arb_scans (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                body_json TEXT NOT NULL
            )
            """
        )
        conn.execute(
            "INSERT INTO arb_scans (created_at, body_json) VALUES (?, ?)",
            (summary["created_at"], dumps(summary)),
        )

    return summary
