"""
xPortal / MultiversX live path.

Truth:
- We never take seed phrases or private keys.
- Full auto on-chain swaps need wallet signing (xPortal mobile).
- This module: (1) syncs real on-chain balances into the trading budget,
  (2) creates guided LIVE trade intents with xExchange links for the user to sign,
  (3) prices ALL tokens (not just EGLD) when the API / public markets allow.
"""

from __future__ import annotations

from typing import Any
from urllib.parse import quote

from app.alerts import add_alert
from app.db import dumps, get_db, loads, rows_to_list, utcnow
from app.http_util import get_client
from app.onchain import fetch_onchain_for_wallet
from app.wallet import get_wallet


def _ensure(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS xportal_intents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            symbol TEXT NOT NULL,
            side TEXT NOT NULL,
            amount_quote REAL NOT NULL,
            status TEXT NOT NULL,
            swap_url TEXT,
            meta_json TEXT
        )
        """
    )


def _egld_usd() -> float:
    c = get_client(10.0)
    try:
        r = c.get(
            "https://api.binance.com/api/v3/ticker/price",
            params={"symbol": "EGLDUSDT"},
            timeout=10.0,
        )
        if r.status_code == 200:
            return float(r.json()["price"])
    except Exception:
        pass
    try:
        r = c.get(
            "https://api.coingecko.com/api/v3/simple/price",
            params={"ids": "elrond-erd-2", "vs_currencies": "usd"},
            timeout=10.0,
        )
        if r.status_code == 200:
            return float(r.json().get("elrond-erd-2", {}).get("usd") or 0)
    except Exception:
        pass
    return 0.0


def _spot_usd(ticker: str) -> float | None:
    """Best-effort public USD price for a ticker (Binance then 0)."""
    t = ticker.upper().replace("WEGLD", "EGLD")
    # Wrapped / alias names → spot market
    aliases = {
        "WBTC": "BTC",
        "HWBTC": "BTC",
        "BTCB": "BTC",
        "WETH": "ETH",
        "WEGLD": "EGLD",
    }
    t = aliases.get(t, t)
    if t in ("USDC", "USDT", "BUSD", "DAI", "TUSD", "FDUSD", "USD"):
        return 1.0
    if t in ("EGLD", "WEGLD"):
        px = _egld_usd()
        return px if px > 0 else None
    c = get_client(8.0)
    for sym in (f"{t}USDT", f"{t}USDC", f"{t}BUSD"):
        try:
            r = c.get(
                "https://api.binance.com/api/v3/ticker/price",
                params={"symbol": sym},
                timeout=8.0,
            )
            if r.status_code == 200:
                return float(r.json()["price"])
        except Exception:
            continue
    return None


def estimate_usd_from_balances(
    balances: dict[str, float],
    *,
    priced: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """
    Price every coin we can:
    1) MultiversX API valueUsd/price when present
    2) stables = $1
    3) Binance public spot for known tickers
    Unknown tokens still listed with amount (usd may be 0).
    """
    egld_px = _egld_usd()
    # Map ticker -> price from chain payload
    api_price: dict[str, float] = {}
    api_value: dict[str, float] = {}
    for row in priced or []:
        tick = str(row.get("ticker") or row.get("asset") or "").upper()
        if not tick:
            continue
        if row.get("usd_price") is not None and float(row.get("usd_price") or 0) > 0:
            api_price[tick] = float(row["usd_price"])
        if row.get("usd_value") is not None and float(row.get("usd_value") or 0) > 0:
            api_value[tick] = float(row["usd_value"])
        # MultiversX raw fields
        if row.get("price") is not None and float(row.get("price") or 0) > 0:
            api_price[tick] = float(row["price"])
        if row.get("valueUsd") is not None and float(row.get("valueUsd") or 0) > 0:
            api_value[tick] = float(row["valueUsd"])

    usd = 0.0
    breakdown: list[dict[str, Any]] = []
    for asset, amt in (balances or {}).items():
        a = float(amt or 0)
        if a <= 0:
            continue
        u = asset.upper()
        px = 0.0
        val = 0.0
        source = "unknown"

        if u in api_value and api_value[u] > 0:
            val = api_value[u]
            px = api_price.get(u) or (val / a if a else 0)
            source = "multiversx_api"
        elif u in api_price and api_price[u] > 0:
            px = api_price[u]
            val = a * px
            source = "multiversx_price"
        elif u in ("USDC", "USDT", "BUSD", "DAI", "TUSD", "FDUSD", "USD"):
            px, val, source = 1.0, a, "stable"
        elif u in ("EGLD", "WEGLD") and egld_px > 0:
            px, val, source = egld_px, a * egld_px, "binance_egld"
        else:
            # strip MultiversX identifier suffix USDC-c76f1f -> try USDC
            base = u.split("-")[0]
            spot = _spot_usd(base)
            if spot and spot > 0:
                px, val, source = spot, a * spot, "binance"
            else:
                px, val, source = 0.0, 0.0, "unpriced"

        usd += val
        breakdown.append(
            {
                "asset": u,
                "ticker": u.split("-")[0],
                "amount": a,
                "usd_price": round(px, 8) if px else 0,
                "usd_value": round(val, 2),
                "price_source": source,
            }
        )

    breakdown.sort(key=lambda x: -float(x.get("usd_value") or 0))
    stables = sum(
        float(b["usd_value"])
        for b in breakdown
        if b["ticker"] in ("USDC", "USDT", "BUSD", "DAI", "TUSD", "FDUSD", "USD")
    )
    return {
        "total_usd": round(usd, 2),
        "stables_usd": round(stables, 2),
        "egld_usd": egld_px,
        "breakdown": breakdown,
        "priced_count": sum(1 for b in breakdown if float(b.get("usd_value") or 0) > 0),
        "unpriced_count": sum(1 for b in breakdown if float(b.get("usd_value") or 0) <= 0),
    }


def _snapshot_equity(equity: float, cash: float, open_positions: int = 0) -> None:
    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS equity_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                equity REAL NOT NULL,
                cash REAL NOT NULL,
                open_positions INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        conn.execute(
            "INSERT INTO equity_snapshots (created_at, equity, cash, open_positions) VALUES (?, ?, ?, ?)",
            (utcnow(), float(equity), float(cash), int(open_positions)),
        )


def set_btc_address(btc_address: str) -> dict[str, Any]:
    """Link a public Bitcoin address (from xPortal Receive → BTC) — one-time, then auto every sync."""
    w = get_wallet()
    if not w or w.get("provider") != "xportal":
        raise ValueError("Connect xPortal first")
    from app.multichain import save_chain_address
    from app.onchain import fetch_btc_utxo_balance

    btc = fetch_btc_utxo_balance(btc_address)
    save_chain_address("bitcoin", btc["address"])
    with get_db() as conn:
        row = conn.execute("SELECT meta_json FROM wallet_session WHERE id = 1").fetchone()
        meta = loads(row["meta_json"] if row else None, {}) or {}
        meta["btc_address"] = btc["address"]
        meta["btc_last"] = {
            "btc": btc.get("btc"),
            "usd_value": btc.get("usd_value"),
            "source": btc.get("source"),
        }
        # ensure chain book
        book = dict(meta.get("chain_addresses") or {})
        book["bitcoin"] = btc["address"]
        meta["chain_addresses"] = book
        conn.execute(
            "UPDATE wallet_session SET meta_json = ? WHERE id = 1",
            (dumps(meta),),
        )
    synced = sync_xportal_balances_to_wallet()
    return {
        "ok": True,
        "bitcoin": btc,
        "sync": synced,
        "auto": "Saved forever for this wallet — every Connect/Sync refreshes BTC automatically.",
    }


def sync_xportal_balances_to_wallet() -> dict[str, Any]:
    """Pull on-chain balances (all coins) and set portfolio to estimated USD."""
    w = get_wallet()
    if not w or w.get("provider") != "xportal":
        raise ValueError("Connect xPortal (erd1 address) first")
    chain = fetch_onchain_for_wallet()
    priced_rows = chain.get("tokens") or []
    # Include EGLD row for pricing
    balances = chain.get("balances") or {}
    if "EGLD" in balances and not any(
        str(t.get("ticker") or "").upper() == "EGLD" for t in priced_rows
    ):
        priced_rows = [
            {
                "ticker": "EGLD",
                "balance": balances.get("EGLD"),
                "price": chain.get("egld_price"),
                "valueUsd": chain.get("egld_value_usd"),
            },
            *priced_rows,
        ]
    # Native BTC from linked address already merged into balances/tokens by fetch_onchain
    est = estimate_usd_from_balances(balances, priced=priced_rows)
    total = float(est["total_usd"])
    stables = float(est.get("stables_usd") or 0)
    now = utcnow()
    with get_db() as conn:
        row = conn.execute("SELECT meta_json FROM wallet_session WHERE id = 1").fetchone()
        meta = loads(row["meta_json"] if row else None, {}) or {}
        # preserve multi-chain address book forever
        btc_addr = meta.get("btc_address")
        chain_book = dict(meta.get("chain_addresses") or {})
        if btc_addr:
            chain_book["bitcoin"] = btc_addr
        meta["onchain"] = balances
        meta["onchain_usd"] = est
        meta["onchain_breakdown"] = est.get("breakdown") or []
        meta["synced_at"] = now
        meta["live_path"] = "xportal_guided"
        meta["multichain_hint"] = chain.get("multichain_hint")
        meta["linked_chains"] = list((chain.get("linked_chains") or chain.get("linked_chains") or {}).keys()) if isinstance(chain.get("linked_chains"), dict) else meta.get("linked_chains")
        if chain.get("linked_chains"):
            meta["linked_chain_detail"] = {
                k: {
                    "address": (v.get("address") if isinstance(v, dict) else None),
                    "network": (v.get("network") if isinstance(v, dict) else k),
                }
                for k, v in (chain.get("linked_chains") or {}).items()
            }
        if btc_addr:
            meta["btc_address"] = btc_addr
        meta["chain_addresses"] = chain_book
        if chain.get("bitcoin"):
            meta["btc_last"] = {
                "btc": chain["bitcoin"].get("btc"),
                "usd_value": chain["bitcoin"].get("usd_value"),
                "address": chain["bitcoin"].get("address"),
                "source": chain["bitcoin"].get("source"),
            }
        conn.execute(
            "UPDATE wallet_session SET balance_usdt = ?, meta_json = ? WHERE id = 1",
            (total if total > 0 else float(w.get("balance_usdt") or 0), dumps(meta)),
        )
        # Trading budget = full estimated portfolio USD (all priced coins)
        # Cash free for new buys ≈ stables + (optional) leave rest as "holdings-like"
        if total > 0:
            positions = conn.execute("SELECT COUNT(*) AS c FROM positions").fetchone()["c"]
            # Free cash for trades: prefer stables; if no stables, use total so ideas still work
            free_cash = stables if stables > 0 else total
            if positions == 0:
                conn.execute(
                    "UPDATE portfolio SET cash = ?, equity = ?, updated_at = ? WHERE id = 1",
                    (free_cash, total, now),
                )
            else:
                # Keep open paper positions; set cash to free stables and equity to total+positions later marked
                conn.execute(
                    "UPDATE portfolio SET cash = ?, equity = ?, updated_at = ? WHERE id = 1",
                    (free_cash, total, now),
                )

    # Build equity history so "over time" chart works after each sync
    if total > 0:
        _snapshot_equity(total, stables if stables > 0 else total, 0)

    add_alert(
        "success" if total > 0 else "warn",
        "xPortal balances synced",
        f"Estimated ${total:.2f} across {len(est.get('breakdown') or [])} assets "
        f"({est.get('priced_count', 0)} priced)",
    )
    has_btc = any(
        str(b.get("ticker") or b.get("asset") or "").upper().startswith("BTC")
        for b in (est.get("breakdown") or [])
        if float(b.get("usd_value") or 0) > 0 or float(b.get("amount") or 0) > 0
    )
    note = (
        f"Wallet estimate ${total:.2f} includes all priced coins on MultiversX"
        + (" + native BTC" if has_btc else "")
        + f". Stables free for trades: ${stables:.2f}. "
        "LIVE trades create guided xExchange intents you sign in xPortal."
    )
    if not has_btc:
        note += (
            " No BTC on MultiversX for this erd1. "
            "If xPortal shows BTC, it is on the Bitcoin network — "
            "open xPortal → Receive → Bitcoin → copy bc1… address → paste in Orion."
        )
    return {
        "ok": True,
        "total_usd": total,
        "stables_usd": stables,
        "balances": balances,
        "estimate": est,
        "breakdown": est.get("breakdown") or [],
        "has_btc": has_btc,
        "bitcoin": chain.get("bitcoin"),
        "multichain_hint": chain.get("multichain_hint"),
        "note": note,
    }


def xexchange_url(symbol: str, side: str = "buy") -> str:
    """Best-effort link to MultiversX xExchange trade UI."""
    base = symbol.split("/")[0].upper() if "/" in symbol else symbol.upper()
    if base in ("BTC", "ETH", "SOL", "BNB", "XRP"):
        path = "https://xexchange.com/trade?firstToken=EGLD&secondToken=USDC-c76f1f"
    else:
        path = "https://xexchange.com/trade"
    return path


def create_trade_intent(
    *,
    symbol: str,
    side: str,
    amount_quote: float,
    meta: dict | None = None,
) -> dict[str, Any]:
    url = xexchange_url(symbol, side)
    now = utcnow()
    with get_db() as conn:
        _ensure(conn)
        cur = conn.execute(
            """
            INSERT INTO xportal_intents (created_at, symbol, side, amount_quote, status, swap_url, meta_json)
            VALUES (?, ?, ?, ?, 'pending_user_sign', ?, ?)
            """,
            (now, symbol, side, float(amount_quote), url, dumps(meta or {})),
        )
        intent_id = int(cur.lastrowid)
    add_alert(
        "info",
        f"xPortal LIVE intent #{intent_id}",
        f"{side.upper()} {amount_quote} {symbol} — open xExchange / xPortal to sign",
    )
    return {
        "id": intent_id,
        "symbol": symbol,
        "side": side,
        "amount_quote": amount_quote,
        "status": "pending_user_sign",
        "swap_url": url,
        "instructions": [
            "1. Keep this amount available in xPortal (USDC/USDT/EGLD).",
            "2. Open the swap URL (or xExchange in xPortal browser).",
            "3. Complete/sign the swap in xPortal.",
            "4. Return here and click Sync balances.",
            "5. Mark intent done if you finished the swap.",
        ],
    }


def list_intents(limit: int = 30) -> list[dict[str, Any]]:
    with get_db() as conn:
        _ensure(conn)
        rows = rows_to_list(
            conn.execute(
                "SELECT * FROM xportal_intents ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        )
    for r in rows:
        r["meta"] = loads(r.get("meta_json"), {})
    return rows


def complete_intent(intent_id: int) -> dict[str, Any]:
    with get_db() as conn:
        _ensure(conn)
        conn.execute(
            "UPDATE xportal_intents SET status = 'completed' WHERE id = ?",
            (intent_id,),
        )
    try:
        sync_xportal_balances_to_wallet()
    except Exception:
        pass
    return {"ok": True, "id": intent_id, "status": "completed"}


def xportal_live_status() -> dict[str, Any]:
    w = get_wallet()
    meta = (w or {}).get("meta") or {}
    return {
        "provider": (w or {}).get("provider"),
        "address": (w or {}).get("address"),
        "synced_at": meta.get("synced_at"),
        "onchain_total": (meta.get("onchain_usd") or {}).get("total_usd"),
        "breakdown": meta.get("onchain_breakdown") or (meta.get("onchain_usd") or {}).get("breakdown"),
        "can_live": bool(w and w.get("can_live")),
    }
