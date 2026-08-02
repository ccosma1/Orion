"""
Multi-chain address book for xPortal-style wallets.

xPortal shows many chains in one app, but each chain has its own address:
  - MultiversX: erd1…   (auto from connect)
  - Bitcoin:    bc1…    (one-time link, then auto every sync)
  - Ethereum:   0x…     (optional one-time link)

Once an address is saved, every Connect / Sync reloads ALL linked chains.
New MultiversX ESDT tokens appear automatically (no address needed).
New BTC received on the same bc1… address appears on next Sync.
"""

from __future__ import annotations

from typing import Any

from app.db import dumps, get_db, loads
from app.http_util import get_client


def get_chain_book(meta: dict | None = None) -> dict[str, str]:
    """Return {chain: address} from wallet meta."""
    if meta is None:
        from app.wallet import get_wallet

        w = get_wallet()
        meta = (w or {}).get("meta") or {}
    book = dict(meta.get("chain_addresses") or {})
    # legacy single field
    if meta.get("btc_address") and "bitcoin" not in book:
        book["bitcoin"] = meta["btc_address"]
    return {k: v for k, v in book.items() if v}


def save_chain_address(chain: str, address: str) -> dict[str, Any]:
    chain = (chain or "").lower().strip()
    address = (address or "").strip()
    if chain not in ("bitcoin", "ethereum", "bsc", "polygon", "solana"):
        raise ValueError(f"Unsupported chain: {chain}")
    if not address:
        raise ValueError("Address required")

    if chain == "bitcoin":
        from app.onchain import fetch_btc_utxo_balance

        # validates shape + proves readable
        fetch_btc_utxo_balance(address)
    elif chain in ("ethereum", "bsc", "polygon"):
        if not (address.startswith("0x") and len(address) == 42):
            raise ValueError("EVM address must look like 0x… (40 hex chars)")
    elif chain == "solana":
        if len(address) < 32:
            raise ValueError("Solana address looks too short")

    with get_db() as conn:
        row = conn.execute("SELECT meta_json FROM wallet_session WHERE id = 1").fetchone()
        if not row:
            raise ValueError("Connect a wallet first")
        meta = loads(row["meta_json"], {}) or {}
        book = dict(meta.get("chain_addresses") or {})
        book[chain] = address
        meta["chain_addresses"] = book
        if chain == "bitcoin":
            meta["btc_address"] = address
        conn.execute(
            "UPDATE wallet_session SET meta_json = ? WHERE id = 1",
            (dumps(meta),),
        )
    return {"ok": True, "chain": chain, "address": address, "book": book}


def fetch_linked_chains(meta: dict | None = None) -> dict[str, Any]:
    """Fetch balances for every saved non-MultiversX address."""
    book = get_chain_book(meta)
    out: dict[str, Any] = {"chains": {}, "balances": {}, "tokens": [], "errors": {}}

    if book.get("bitcoin"):
        try:
            from app.onchain import fetch_btc_utxo_balance

            btc = fetch_btc_utxo_balance(book["bitcoin"])
            out["chains"]["bitcoin"] = btc
            out["balances"].update(btc.get("balances") or {})
            out["tokens"].extend(btc.get("tokens") or [])
        except Exception as exc:
            out["errors"]["bitcoin"] = str(exc)

    for chain in ("ethereum", "bsc", "polygon"):
        addr = book.get(chain)
        if not addr:
            continue
        try:
            from app.onchain import fetch_evm_balances

            net = "ethereum" if chain == "ethereum" else chain
            data = fetch_evm_balances(addr, net)
            out["chains"][chain] = data
            # prefix keys to avoid ETH clash with other things
            for k, v in (data.get("balances") or {}).items():
                key = k if k not in out["balances"] else f"{k}-{chain}"
                out["balances"][key] = v
            # convert to token rows with prices best-effort
            for k, v in (data.get("balances") or {}).items():
                if float(v or 0) <= 0:
                    continue
                px = _spot(k)
                val = float(v) * px if px else 0.0
                out["tokens"].append(
                    {
                        "ticker": k,
                        "identifier": f"{k}-{chain}",
                        "balance": float(v),
                        "name": f"{k} ({chain})",
                        "price": px,
                        "valueUsd": round(val, 2) if px else None,
                        "usd_price": px,
                        "usd_value": round(val, 2) if px else 0.0,
                        "price_source": "binance" if px else "unpriced",
                        "chain": chain,
                    }
                )
        except Exception as exc:
            out["errors"][chain] = str(exc)

    return out


def _spot(ticker: str) -> float | None:
    t = ticker.upper()
    if t in ("USDC", "USDT", "DAI", "BUSD", "FDUSD"):
        return 1.0
    aliases = {"WETH": "ETH", "WBTC": "BTC"}
    t = aliases.get(t, t)
    c = get_client(8.0)
    for sym in (f"{t}USDT", f"{t}USDC"):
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
