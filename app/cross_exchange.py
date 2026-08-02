"""
Cross-exchange trades: buy on exchange A, sell on exchange B.

Paper: simulates the round-trip P&L with fees + slippage.
Live: requires API keys for BOTH venues and LIVE session on; places buy then sell.
"""

from __future__ import annotations

from typing import Any

from app.alerts import add_alert
from app.arbitrage import scan_arbitrage
from app.broker import LiveBroker, PaperBroker, list_exchange_keys
from app.db import dumps, get_db, rows_to_list, utcnow
from app.wallet import get_session, is_live_session, require_wallet

VENUES = ["binance", "bybit", "kraken", "coinbase", "demo_A", "demo_B", "demo_C"]


def _ensure(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS cross_trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            symbol TEXT NOT NULL,
            buy_venue TEXT NOT NULL,
            sell_venue TEXT NOT NULL,
            amount_quote REAL NOT NULL,
            buy_price REAL NOT NULL,
            sell_price REAL NOT NULL,
            qty REAL NOT NULL,
            gross_pnl REAL NOT NULL,
            fees REAL NOT NULL,
            net_pnl REAL NOT NULL,
            net_pnl_pct REAL NOT NULL,
            mode TEXT NOT NULL,
            status TEXT NOT NULL,
            meta_json TEXT
        )
        """
    )


def list_cross_venues() -> list[dict[str, Any]]:
    keys = {k["exchange_id"] for k in list_exchange_keys()}
    out = []
    for v in ["binance", "bybit", "kraken", "coinbase"]:
        out.append(
            {
                "id": v,
                "name": v.title(),
                "has_api_key": v in keys,
                "live_ready": v in keys,
            }
        )
    out.append({"id": "demo_A", "name": "Demo venue A", "has_api_key": False, "live_ready": False})
    out.append({"id": "demo_B", "name": "Demo venue B", "has_api_key": False, "live_ready": False})
    return out


def _prices_from_scan(symbol: str) -> dict[str, float]:
    scan = scan_arbitrage(min_spread_pct=0.0)
    # rebuild venue prices for symbol from opportunities + known structure
    # scan doesn't return full matrix; re-call internal by importing venues via scan blurb
    # Use opportunity matching or fetch via market
    from app.arbitrage import _binance, _coinbase, _demo_venues, _kraken

    venues: dict[str, dict[str, float]] = {}
    b = _binance()
    if b:
        venues["binance"] = b
    k = _kraken()
    if k:
        venues["kraken"] = k
    c = _coinbase()
    if c:
        venues["coinbase"] = c
    # bybit public
    try:
        from app.http_util import get_client

        client = get_client(10.0)
        r = client.get(
            "https://api.bybit.com/v5/market/tickers",
            params={"category": "spot"},
            timeout=10.0,
        )
        if r.status_code == 200:
            data = r.json().get("result", {}).get("list") or []
            bybit = {}
            for row in data:
                sym = row.get("symbol") or ""
                if sym.endswith("USDT"):
                    base = sym[:-4]
                    bybit[f"{base}/USDT"] = float(row["lastPrice"])
            if bybit:
                venues["bybit"] = bybit
    except Exception:
        pass
    if len(venues) < 2:
        venues = _demo_venues()
    out = {}
    for v, prices in venues.items():
        if symbol in prices:
            out[v] = prices[symbol]
        # try USDT form if EUR pair missing
        elif symbol.replace("/USDC", "/USDT") in prices:
            out[v] = prices[symbol.replace("/USDC", "/USDT")]
    return out


def preview_cross_trade(
    *,
    symbol: str,
    buy_venue: str,
    sell_venue: str,
    amount_quote: float,
    fee_pct_each: float = 0.1,
    slippage_pct: float = 0.05,
) -> dict[str, Any]:
    if buy_venue == sell_venue:
        raise ValueError("Buy and sell exchange must be different")
    amount_quote = float(amount_quote)
    if amount_quote <= 0:
        raise ValueError("Amount must be > 0")

    symbol = symbol if "/" in symbol else f"{symbol}/USDT"
    prices = _prices_from_scan(symbol)
    if buy_venue not in prices or sell_venue not in prices:
        # fallback demo spread
        from app.market import fetch_tickers

        t = fetch_tickers([symbol])
        mid = float(t[0]["price"]) if t else 100.0
        prices.setdefault(buy_venue, mid * 0.998)
        prices.setdefault(sell_venue, mid * 1.002)

    buy_px = float(prices[buy_venue]) * (1 + slippage_pct / 100)
    sell_px = float(prices[sell_venue]) * (1 - slippage_pct / 100)
    qty = amount_quote / buy_px
    buy_cost = amount_quote
    sell_proceeds = qty * sell_px
    fees = (buy_cost + sell_proceeds) * (fee_pct_each / 100)
    gross = sell_proceeds - buy_cost
    net = gross - fees
    net_pct = (net / buy_cost) * 100 if buy_cost else 0

    return {
        "symbol": symbol,
        "buy_venue": buy_venue,
        "sell_venue": sell_venue,
        "amount_quote": round(amount_quote, 2),
        "buy_price": round(buy_px, 8),
        "sell_price": round(sell_px, 8),
        "qty": round(qty, 8),
        "gross_pnl": round(gross, 4),
        "fees": round(fees, 4),
        "net_pnl": round(net, 4),
        "net_pnl_pct": round(net_pct, 4),
        "spread_pct": round((sell_px / buy_px - 1) * 100, 4),
        "worth_it": net > 0,
        "residual_risk": (
            "LIVE cross-exchange is NOT atomic: if buy succeeds and sell fails, "
            "inventory stays on the buy venue. Transfer risk is yours."
        ),
        "summary": (
            f"BUY {qty:.6f} {symbol} on {buy_venue} @ {buy_px:.4f} "
            f"→ SELL on {sell_venue} @ {sell_px:.4f} | "
            f"net {net:+.2f} ({net_pct:+.3f}%) after fees"
        ),
    }


def execute_cross_trade(
    *,
    symbol: str,
    buy_venue: str,
    sell_venue: str,
    amount_quote: float,
    fee_pct_each: float = 0.1,
    slippage_pct: float = 0.05,
) -> dict[str, Any]:
    require_wallet()
    preview = preview_cross_trade(
        symbol=symbol,
        buy_venue=buy_venue,
        sell_venue=sell_venue,
        amount_quote=amount_quote,
        fee_pct_each=fee_pct_each,
        slippage_pct=slippage_pct,
    )
    mode = "paper"
    live_meta: dict[str, Any] = {}

    if is_live_session():
        # Both venues need real API keys (not demo_*)
        if buy_venue.startswith("demo") or sell_venue.startswith("demo"):
            raise ValueError("LIVE cross-exchange needs real venues (binance/bybit/kraken), not demo venues")
        keys = {k["exchange_id"] for k in list_exchange_keys()}
        if buy_venue not in keys or sell_venue not in keys:
            raise ValueError(
                f"Save API keys for BOTH {buy_venue} and {sell_venue} (trade-only) before LIVE arb."
            )
        from app.safety import audit, clip_live_notional

        amount_quote = clip_live_notional(amount_quote)
        from app.live_orders import record_live_order, mark_ledger_synced
        from app.notify import notify

        buy_broker = LiveBroker(buy_venue)
        buy_res = buy_broker.market_buy_notional(preview["symbol"], amount_quote)
        qty = float(buy_res.get("amount") or preview["qty"])
        buy_order = (buy_res or {}).get("order") or {}
        buy_oid = buy_order.get("id") or buy_order.get("orderId")
        j_buy = record_live_order(
            provider=buy_venue,
            symbol=preview["symbol"],
            side="buy",
            notional=amount_quote,
            order_id=str(buy_oid) if buy_oid is not None else None,
            meta={"cross": True, "sell_venue": sell_venue},
        )
        sell_res = None
        sell_error = None
        sell_retries = 0
        # One automatic retry on sell — still NOT atomic across venues
        for attempt in range(2):
            try:
                sell_broker = LiveBroker(sell_venue)
                sell_res = sell_broker.market_sell_all_base(preview["symbol"], qty)
                sell_error = None
                break
            except Exception as exc:
                sell_error = str(exc)
                sell_retries = attempt + 1
                audit(
                    "live_cross_sell_retry" if attempt == 0 else "live_cross_sell_fail",
                    "warn" if attempt == 0 else "error",
                    sell_error,
                    {
                        "buy_venue": buy_venue,
                        "sell_venue": sell_venue,
                        "qty": qty,
                        "attempt": attempt + 1,
                        "buy_journal_id": j_buy,
                    },
                )
        if sell_error:
            add_alert(
                "warn",
                "LIVE cross-exchange SELL FAILED",
                f"Bought on {buy_venue} but sell on {sell_venue} failed after {sell_retries} try(s): {sell_error}. "
                f"Inventory may remain on {buy_venue}!",
            )
            notify(
                "Orion cross-sell FAILED",
                f"Bought on {buy_venue}; sell on {sell_venue} failed. Check inventory!",
                level="error",
            )
            raise RuntimeError(
                f"LIVE buy on {buy_venue} OK but sell on {sell_venue} failed after {sell_retries} attempt(s): {sell_error}. "
                f"Check {buy_venue} for leftover {preview['symbol']}. Residual risk is NOT atomic."
            )
        sell_order = (sell_res or {}).get("order") or {}
        sell_oid = sell_order.get("id") or sell_order.get("orderId")
        j_sell = record_live_order(
            provider=sell_venue,
            symbol=preview["symbol"],
            side="sell",
            notional=amount_quote,
            order_id=str(sell_oid) if sell_oid is not None else None,
            meta={"cross": True, "buy_venue": buy_venue, "buy_journal_id": j_buy},
        )
        mark_ledger_synced(j_buy, extra_meta={"paired_sell_journal": j_sell})
        mark_ledger_synced(j_sell)
        mode = "live"
        live_meta = {
            "buy_order": buy_res,
            "sell_order": sell_res,
            "sell_retries": sell_retries,
            "buy_journal_id": j_buy,
            "sell_journal_id": j_sell,
            "residual_risk": (
                "Buy and sell are NOT atomic. Auto-retry once on sell. "
                "If sell still fails, inventory may remain on the buy venue."
            ),
        }
        preview["qty"] = qty
        preview["mode_note"] = "Live orders sent to both exchanges (non-atomic)"
        audit("live_cross_ok", "info", f"{buy_venue}->{sell_venue}", {"symbol": preview["symbol"]})
        add_alert(
            "warn",
            "LIVE cross-exchange executed",
            f"{buy_venue}→{sell_venue} {preview['symbol']} — verify both venues",
        )

    # Paper ledger: apply net P&L to cash (simulates locked capital then profit)
    paper = PaperBroker()
    port = paper.get_portfolio()
    cash = float(port["cash"])
    # Capital used temporarily
    if cash < amount_quote and mode == "paper":
        raise ValueError(f"Not enough practice cash ({cash:.2f}) for {amount_quote:.2f}")

    now = utcnow()
    # Adjust cash: spend amount, receive amount + net
    new_cash = cash - amount_quote + amount_quote + float(preview["net_pnl"])
    # simpler: cash += net_pnl (capital returns + profit)
    if mode == "paper":
        new_cash = cash + float(preview["net_pnl"])
    else:
        # live: still track net on paper ledger as estimate
        new_cash = cash + float(preview["net_pnl"])

    with get_db() as conn:
        _ensure(conn)
        conn.execute(
            "UPDATE portfolio SET cash = ?, equity = ?, updated_at = ? WHERE id = 1",
            (new_cash, new_cash, now),  # simplified: flat after arb (no inventory held)
        )
        # clear inventory assumption — arb is flat
        # Log as bet
        conn.execute(
            """
            INSERT INTO bets (created_at, symbol, side, qty, price, notional, confidence,
                              strategy, rationale, mode, status, pnl, meta_json)
            VALUES (?, ?, 'cross_arb', ?, ?, ?, 0.8, 'cross_exchange_arb', ?, ?, 'filled', ?, ?)
            """,
            (
                now,
                preview["symbol"],
                preview["qty"],
                preview["buy_price"],
                amount_quote,
                preview["summary"],
                mode,
                preview["net_pnl"],
                dumps({**preview, **live_meta, "buy_venue": buy_venue, "sell_venue": sell_venue}),
            ),
        )
        conn.execute(
            """
            INSERT INTO cross_trades (
                created_at, symbol, buy_venue, sell_venue, amount_quote,
                buy_price, sell_price, qty, gross_pnl, fees, net_pnl, net_pnl_pct,
                mode, status, meta_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'filled', ?)
            """,
            (
                now,
                preview["symbol"],
                buy_venue,
                sell_venue,
                amount_quote,
                preview["buy_price"],
                preview["sell_price"],
                preview["qty"],
                preview["gross_pnl"],
                preview["fees"],
                preview["net_pnl"],
                preview["net_pnl_pct"],
                mode,
                dumps(live_meta),
            ),
        )
        # strategy stats
        if preview["net_pnl"] >= 0:
            conn.execute(
                "UPDATE strategies SET wins = wins + 1, total_pnl = total_pnl + ?, last_used_at = ? WHERE name = 'arbitrage_scan'",
                (preview["net_pnl"], now),
            )
        else:
            conn.execute(
                "UPDATE strategies SET losses = losses + 1, total_pnl = total_pnl + ?, last_used_at = ? WHERE name = 'arbitrage_scan'",
                (preview["net_pnl"], now),
            )

    return {
        "ok": True,
        "mode": mode,
        "trade": preview,
        "live": live_meta or None,
        "result_label": (
            f"WIN +{preview['net_pnl']:.2f}" if preview["net_pnl"] >= 0 else f"LOSS {preview['net_pnl']:.2f}"
        ),
    }


def list_cross_trades(limit: int = 30) -> list[dict[str, Any]]:
    with get_db() as conn:
        _ensure(conn)
        return rows_to_list(
            conn.execute(
                "SELECT * FROM cross_trades ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        )
