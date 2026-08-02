"""
Wallet hub — stables per provider, paper vs live session, no seeds/passwords.
"""

from __future__ import annotations

import re
from typing import Any

from app.db import dumps, get_db, loads, row_to_dict, rows_to_list, utcnow

# Bases we trade against the selected stable
BASES = ["BTC", "ETH", "SOL", "BNB", "XRP", "EGLD"]

PROVIDERS = [
    {
        "id": "demo",
        "name": "Demo (practice)",
        "kind": "demo",
        "can_live": False,
        "stables": ["USDT", "USDC", "DAI"],
        "default_stable": "USDT",
        "blurb": "Offline practice money. Safest way to learn.",
    },
    {
        "id": "metamask",
        "name": "MetaMask",
        "kind": "watch",
        "can_live": False,
        "stables": ["USDT", "USDC", "DAI"],
        "default_stable": "USDC",
        "blurb": "Public 0x address. Ideas/practice now; live needs exchange API key.",
    },
    {
        "id": "xportal",
        "name": "xPortal (MultiversX)",
        "kind": "xportal",
        "can_live": True,
        "stables": ["USDC", "USDT", "WEGLD"],
        "default_stable": "USDC",
        "blurb": "Paste erd1… address. Sync real balances. LIVE = guided xExchange swaps you sign in xPortal.",
    },
    {
        "id": "trust",
        "name": "Trust Wallet",
        "kind": "watch",
        "can_live": False,
        "stables": ["USDT", "USDC", "DAI"],
        "default_stable": "USDT",
        "blurb": "Public address only — never seed phrase.",
    },
    {
        "id": "binance",
        "name": "Binance",
        "kind": "exchange",
        "can_live": True,
        "stables": ["USDT", "USDC", "FDUSD", "BUSD", "TUSD"],
        "default_stable": "USDT",
        "blurb": "LIVE-ready with trade-only API key (withdraw OFF).",
    },
    {
        "id": "bybit",
        "name": "Bybit",
        "kind": "exchange",
        "can_live": True,
        "stables": ["USDT", "USDC"],
        "default_stable": "USDT",
        "blurb": "LIVE-ready with trade-only API key (withdraw OFF).",
    },
    {
        "id": "kraken",
        "name": "Kraken",
        "kind": "exchange",
        "can_live": True,
        "stables": ["USDT", "USDC", "USD", "EUR"],
        "default_stable": "USDT",
        "blurb": "LIVE-ready with trade-only API key.",
    },
]


def _ensure(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS wallet_session (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            provider TEXT NOT NULL,
            label TEXT,
            address TEXT,
            kind TEXT NOT NULL,
            balance_usdt REAL NOT NULL,
            connected_at TEXT NOT NULL,
            meta_json TEXT
        )
        """
    )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS app_session (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            live_enabled INTEGER NOT NULL DEFAULT 0,
            quote_asset TEXT NOT NULL DEFAULT 'USDT',
            updated_at TEXT NOT NULL
        )
        """
    )
    row = conn.execute("SELECT id FROM app_session WHERE id = 1").fetchone()
    if not row:
        conn.execute(
            "INSERT INTO app_session (id, live_enabled, quote_asset, updated_at) VALUES (1, 0, 'USDT', ?)",
            (utcnow(),),
        )


def list_providers() -> list[dict[str, Any]]:
    return PROVIDERS


def provider_info(provider_id: str) -> dict[str, Any] | None:
    return next((p for p in PROVIDERS if p["id"] == provider_id), None)


def get_session() -> dict[str, Any]:
    with get_db() as conn:
        _ensure(conn)
        row = row_to_dict(conn.execute("SELECT * FROM app_session WHERE id = 1").fetchone())
    return {
        "live_enabled": bool(row and row.get("live_enabled")),
        "quote_asset": (row or {}).get("quote_asset") or "USDT",
    }


def set_quote_asset(quote: str) -> dict[str, Any]:
    quote = (quote or "USDT").upper().strip()
    w = get_wallet()
    if w:
        allowed = (w.get("meta") or {}).get("stables") or ["USDT", "USDC"]
        if quote not in allowed:
            raise ValueError(f"{quote} not available for this wallet. Choose: {', '.join(allowed)}")
    with get_db() as conn:
        _ensure(conn)
        conn.execute(
            "UPDATE app_session SET quote_asset = ?, updated_at = ? WHERE id = 1",
            (quote, utcnow()),
        )
        if w:
            meta = loads(
                conn.execute("SELECT meta_json FROM wallet_session WHERE id = 1").fetchone()["meta_json"],
                {},
            )
            meta["quote_asset"] = quote
            conn.execute(
                "UPDATE wallet_session SET meta_json = ? WHERE id = 1",
                (dumps(meta),),
            )
    return get_session()


def set_live_enabled(enabled: bool, confirm_text: str | None = None) -> dict[str, Any]:
    if enabled:
        if (confirm_text or "").strip().upper() != "LIVE":
            raise ValueError('To enable LIVE, type LIVE exactly in the confirm field.')
        w = get_wallet()
        if not w:
            raise ValueError("Connect a wallet first.")
        if not w.get("can_live"):
            raise ValueError(
                "This wallet type cannot place live orders. "
                "Connect Binance / Bybit / Kraken with a trade-only API key for real trades."
            )
        # xPortal guided LIVE: address is enough (user signs in wallet)
        if w.get("provider") != "xportal":
            from app.broker import list_exchange_keys

            keys = {k["exchange_id"] for k in list_exchange_keys()}
            if w["provider"] not in keys:
                raise ValueError(
                    f"Save a {w['provider']} API key (trade ON, withdraw OFF) before LIVE."
                )
    now = utcnow()
    with get_db() as conn:
        _ensure(conn)
        conn.execute(
            "UPDATE app_session SET live_enabled = ?, updated_at = ? WHERE id = 1",
            (1 if enabled else 0, now),
        )
        # Keep portfolio.mode in sync so dashboard/UI never look "paper" while LIVE is on
        try:
            conn.execute(
                "UPDATE portfolio SET mode = ?, updated_at = ? WHERE id = 1",
                ("live" if enabled else "paper", now),
            )
        except Exception:
            pass
    return get_session()


def symbol_list_for_quote(quote: str | None = None) -> list[str]:
    q = (quote or get_session().get("quote_asset") or "USDT").upper()
    # WEGLD is not a quote for BTC pairs on binance style — map practice
    if q in ("WEGLD",):
        q = "USDT"
    if q == "USD":
        # use USDT pairs for public data
        q = "USDT"
    if q == "EUR":
        return [f"{b}/EUR" for b in BASES[:3]]  # limited
    return [f"{b}/{q}" for b in BASES]


def get_wallet() -> dict[str, Any] | None:
    with get_db() as conn:
        _ensure(conn)
        row = row_to_dict(conn.execute("SELECT * FROM wallet_session WHERE id = 1").fetchone())
    if not row:
        return None
    meta = loads(row.get("meta_json"), {})
    prov = provider_info(row["provider"]) or {}
    sess = get_session()
    return {
        **row,
        "meta": meta,
        "connected": True,
        "can_live": bool(prov.get("can_live")),
        "stables": meta.get("stables") or prov.get("stables") or ["USDT"],
        "quote_asset": sess.get("quote_asset") or meta.get("quote_asset") or "USDT",
        "live_enabled": sess.get("live_enabled"),
    }


def _looks_like_seed(text: str) -> bool:
    words = [w for w in re.split(r"\s+", (text or "").strip().lower()) if w]
    return len(words) >= 12 and all(re.fullmatch(r"[a-z]+", w) for w in words[:12])


def _valid_address(provider: str, address: str) -> bool:
    a = (address or "").strip()
    if not a:
        return False
    if provider in ("metamask", "trust", "walletconnect"):
        return bool(re.fullmatch(r"0x[a-fA-F0-9]{40}", a))
    if provider == "xportal":
        return a.startswith("erd1") and len(a) >= 20
    return len(a) >= 4


def connect_wallet(
    *,
    provider: str,
    address: str | None = None,
    label: str | None = None,
    starting_balance: float | None = None,
    quote_asset: str | None = None,
    api_key: str | None = None,
    api_secret: str | None = None,
    passphrase: str | None = None,
) -> dict[str, Any]:
    prov = provider_info(provider)
    if not prov:
        raise ValueError(f"Unknown provider: {provider}")

    raw = f"{address or ''} {label or ''} {api_key or ''}"
    if _looks_like_seed(raw):
        raise ValueError("Refusing seed phrases. Use Demo, public address, or exchange API keys only.")

    kind = prov["kind"]
    addr = (address or "").strip()
    stables = list(prov.get("stables") or ["USDT"])
    quote = (quote_asset or prov.get("default_stable") or "USDT").upper()
    if quote not in stables:
        quote = prov.get("default_stable") or stables[0]

    if kind == "demo":
        addr = addr or "demo-local-wallet"
        bal = float(starting_balance if starting_balance is not None else 10_000.0)
    elif kind in ("watch", "xportal"):
        if not _valid_address(provider, addr):
            raise ValueError("Invalid public address for this wallet (never paste a seed).")
        bal = float(starting_balance if starting_balance is not None else 10_000.0)
    else:
        addr = addr or f"{provider}-api"
        bal = float(starting_balance if starting_balance is not None else 10_000.0)
        if api_key and api_secret:
            from app.broker import save_exchange_keys

            save_exchange_keys(provider, api_key, api_secret, passphrase, label or provider)

    now = utcnow()
    prev = get_wallet()
    same_wallet = bool(
        prev
        and prev.get("provider") == provider
        and (prev.get("address") or "").strip().lower() == addr.lower()
    )
    meta = {
        "stables": stables,
        "quote_asset": quote,
        "can_live": prov.get("can_live"),
        "practice": True,
    }
    # Keep multi-chain links + last snapshot when re-confirming the same wallet
    # (btc_address etc. must survive connect so user never re-pastes)
    if same_wallet and isinstance(prev.get("meta"), dict):
        for k in (
            "onchain",
            "onchain_usd",
            "onchain_breakdown",
            "synced_at",
            "live_path",
            "cex_balances",
            "btc_address",
            "btc_last",
            "chain_addresses",
            "multichain_hint",
        ):
            if k in (prev.get("meta") or {}):
                meta[k] = prev["meta"][k]
        # keep real balance estimate if we already synced
        if float(prev.get("balance_usdt") or 0) > 0 and provider == "xportal":
            bal = float(prev["balance_usdt"])
    # Even when switching labels, if connecting same erd1, keep chain book from DB
    elif provider == "xportal" and prev and isinstance(prev.get("meta"), dict):
        for k in ("btc_address", "btc_last", "chain_addresses"):
            if k in (prev.get("meta") or {}):
                meta[k] = prev["meta"][k]

    with get_db() as conn:
        _ensure(conn)
        conn.execute(
            """
            INSERT INTO wallet_session (id, provider, label, address, kind, balance_usdt, connected_at, meta_json)
            VALUES (1, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
              provider=excluded.provider,
              label=excluded.label,
              address=excluded.address,
              kind=excluded.kind,
              balance_usdt=excluded.balance_usdt,
              connected_at=excluded.connected_at,
              meta_json=excluded.meta_json
            """,
            (provider, label or prov["name"], addr, kind, bal, now, dumps(meta)),
        )
        # Only reset portfolio cash when it's a new wallet identity
        if not same_wallet:
            conn.execute(
                "UPDATE portfolio SET cash = ?, equity = ?, mode = 'paper', updated_at = ? WHERE id = 1",
                (bal, bal, now),
            )
            # New wallet → force PAPER for safety
            conn.execute(
                "UPDATE app_session SET live_enabled = 0, quote_asset = ?, updated_at = ? WHERE id = 1",
                (quote, now),
            )
        else:
            # Same wallet re-confirm: keep LIVE flag, just refresh quote preference
            conn.execute(
                "UPDATE app_session SET quote_asset = ?, updated_at = ? WHERE id = 1",
                (quote, now),
            )
    # Auto-sync real balances for xPortal (does not clear LIVE anymore)
    if provider == "xportal":
        try:
            from app.xportal_live import sync_xportal_balances_to_wallet

            sync_xportal_balances_to_wallet()
        except Exception:
            pass
    return get_wallet()  # type: ignore


def disconnect_wallet() -> dict[str, Any]:
    with get_db() as conn:
        _ensure(conn)
        conn.execute("DELETE FROM wallet_session WHERE id = 1")
        conn.execute(
            "UPDATE app_session SET live_enabled = 0, updated_at = ? WHERE id = 1",
            (utcnow(),),
        )
    return {"ok": True, "connected": False}


def require_wallet() -> dict[str, Any]:
    w = get_wallet()
    if not w:
        raise ValueError("Connect a wallet first (Demo is one click).")
    return w


def is_live_session() -> bool:
    return bool(get_session().get("live_enabled"))


def dashboard_summary() -> dict[str, Any]:
    from app.positions_live import enrich_open_positions, portfolio_unrealized

    wallet = get_wallet()
    sess = get_session()
    with get_db() as conn:
        port = row_to_dict(conn.execute("SELECT * FROM portfolio WHERE id = 1").fetchone())
        positions = rows_to_list(conn.execute("SELECT * FROM positions ORDER BY opened_at DESC").fetchall())
        for p in positions:
            p["meta"] = loads(p.get("meta_json"), {})
        recent = rows_to_list(conn.execute("SELECT * FROM bets ORDER BY id DESC LIMIT 40").fetchall())
        for b in recent:
            b["meta"] = loads(b.get("meta_json"), {})
        total_bets = conn.execute("SELECT COUNT(*) AS c FROM bets").fetchone()["c"]
        realized = conn.execute("SELECT COALESCE(SUM(pnl),0) AS s FROM bets").fetchone()["s"]
        wins = conn.execute("SELECT COUNT(*) AS c FROM bets WHERE pnl > 0").fetchone()["c"]
        losses = conn.execute("SELECT COUNT(*) AS c FROM bets WHERE pnl < 0").fetchone()["c"]
        strategies = rows_to_list(
            conn.execute(
                "SELECT name, score, total_pnl, wins, losses FROM strategies ORDER BY total_pnl DESC"
            ).fetchall()
        )
    positions = enrich_open_positions(positions)
    u = portfolio_unrealized(positions)
    cash = float(port["cash"]) if port else 0
    # Paper path: equity = free cash + open position market value
    mtm_equity = cash + sum(float(p.get("market_value") or 0) for p in positions)
    # xPortal / multi-chain: portfolio.cash is often "free stables" only (~$0),
    # while true net worth is stored on portfolio.equity and wallet.balance_usdt
    # (and meta.onchain_usd.total_usd). Prefer the richest consistent total so
    # the UI never flickers between $0.01 cash and ~$7k full estimate.
    db_equity = float((port or {}).get("equity") or 0)
    wallet_bal = float((wallet or {}).get("balance_usdt") or 0)
    meta = (wallet or {}).get("meta") or {}
    onchain_total = float((meta.get("onchain_usd") or {}).get("total_usd") or 0)
    equity = max(mtm_equity, db_equity, wallet_bal, onchain_total)
    free_cash = cash
    # If free cash is basically dust but total is large, still report real free stables
    stables = float((meta.get("onchain_usd") or {}).get("stables_usd") or 0)
    if stables > 0:
        free_cash = stables
    return {
        "wallet": wallet,
        "session": sess,
        "portfolio": port,
        "equity": round(equity, 2),
        "cash": round(free_cash, 2),
        "equity_source": "onchain_total"
        if onchain_total >= mtm_equity and onchain_total > 0
        else "portfolio_mtm",
        "active_trades": positions,
        "active_count": len(positions),
        "open_pnl": u,
        "history": recent,
        "stats": {
            "total_trades": total_bets,
            "realized_pnl": float(realized or 0),
            "unrealized_pnl": u["unrealized_total"],
            "wins": wins,
            "losses": losses,
            "open_winning": u["open_winning"],
            "open_losing": u["open_losing"],
            "win_rate": round(wins / (wins + losses), 3) if (wins + losses) else 0,
        },
        "strategies": strategies,
        "symbols": symbol_list_for_quote(sess.get("quote_asset")),
        "practice_mode": not sess.get("live_enabled"),
    }
