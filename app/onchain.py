"""
On-chain balance fetch for public addresses (read-only, no keys/seeds).

- MetaMask / Trust: Ethereum + BSC via public RPC
- xPortal: MultiversX account + ESDT tokens via public API
"""

from __future__ import annotations

from typing import Any

from app.http_util import get_client

TOKENS = {
    "ethereum": {
        "native": "ETH",
        "rpc": [
            "https://eth.llamarpc.com",
            "https://rpc.ankr.com/eth",
            "https://cloudflare-eth.com",
        ],
        "tokens": {
            "USDT": "0xdAC17F958D2ee523a2206206994597C13D831ec7",
            "USDC": "0xA0b86991c6218b36c1d19D4a2e9Eb0cE3606eB48",
            "DAI": "0x6B175474E89094C44Da98b954EedeAC495271d0F",
        },
        "decimals": {"ETH": 18, "USDT": 6, "USDC": 6, "DAI": 18},
    },
    "bsc": {
        "native": "BNB",
        "rpc": ["https://bsc-dataseed.binance.org", "https://rpc.ankr.com/bsc"],
        "tokens": {
            "USDT": "0x55d398326f99059fF775485246999027B3197955",
            "USDC": "0x8AC76a51cc950d9822D68b83fE1Ad97B32Cd580d",
        },
        "decimals": {"BNB": 18, "USDT": 18, "USDC": 18},
    },
    "polygon": {
        "native": "MATIC",
        "rpc": ["https://polygon-rpc.com", "https://rpc.ankr.com/polygon"],
        "tokens": {
            "USDT": "0xc2132D05D31c914a87C6611C10748AEb04B58e8F",
            "USDC": "0x2791Bca1f2de4661ED88A30C99A7a9449Aa84174",
        },
        "decimals": {"MATIC": 18, "USDT": 6, "USDC": 6},
    },
}


def _pad_address(addr: str) -> str:
    a = addr.lower().replace("0x", "")
    return a.rjust(64, "0")


def _rpc_call(rpcs: list[str], method: str, params: list) -> Any:
    last_err = None
    c = get_client(12.0)
    for url in rpcs:
        try:
            r = c.post(
                url,
                json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params},
                timeout=12.0,
            )
            r.raise_for_status()
            data = r.json()
            if "error" in data:
                last_err = data["error"]
                continue
            return data.get("result")
        except Exception as exc:
            last_err = str(exc)
            continue
    raise RuntimeError(f"RPC failed: {last_err}")


def _hex_to_int(h: str | None) -> int:
    if not h or h == "0x":
        return 0
    return int(h, 16)


def fetch_evm_balances(address: str, network: str = "ethereum") -> dict[str, Any]:
    if not address.lower().startswith("0x") or len(address) != 42:
        raise ValueError("EVM address must look like 0x… (40 hex chars)")
    net = TOKENS.get(network)
    if not net:
        raise ValueError(f"Unsupported network: {network}. Use ethereum, bsc, polygon.")

    native_wei = _hex_to_int(_rpc_call(net["rpc"], "eth_getBalance", [address, "latest"]))
    native_dec = net["decimals"][net["native"]]
    balances = {net["native"]: round(native_wei / (10**native_dec), 8)}

    for sym, contract in net["tokens"].items():
        data = "0x70a08231" + _pad_address(address)
        raw = _rpc_call(net["rpc"], "eth_call", [{"to": contract, "data": data}, "latest"])
        bal = _hex_to_int(raw)
        dec = net["decimals"].get(sym, 18)
        balances[sym] = round(bal / (10**dec), 6)

    return {
        "address": address,
        "network": network,
        "balances": balances,
        "source": "public_rpc",
        "note": "Read-only. No keys used.",
    }


def fetch_multiversx_balance(address: str) -> dict[str, Any]:
    """xPortal / MultiversX: EGLD + ESDT tokens (USDC, USDT, etc.)."""
    if not address.startswith("erd1") or len(address) < 20:
        raise ValueError("xPortal address must start with erd1…")

    balances: dict[str, float] = {}
    tokens_detail: list[dict[str, Any]] = []
    account: dict[str, Any] = {}

    c = get_client(20.0)
    # Account (EGLD)
    r = c.get(f"https://api.multiversx.com/accounts/{address}", timeout=20.0)
    if r.status_code == 404:
        raise ValueError("Address not found on MultiversX. Check the erd1… address.")
    r.raise_for_status()
    account = r.json()
    egld = int(account.get("balance") or 0) / 1e18
    balances["EGLD"] = round(egld, 8)

    # EGLD price / USD value when API provides it
    egld_price = None
    egld_value_usd = None
    try:
        # economics endpoint sometimes used; also account may not include price
        er = c.get("https://api.multiversx.com/economics", timeout=10.0)
        if er.status_code == 200:
            econ = er.json() or {}
            if econ.get("price"):
                egld_price = float(econ["price"])
                egld_value_usd = round(egld * egld_price, 2)
    except Exception:
        pass

    def _ingest_token_rows(rows: list) -> None:
        for t in rows or []:
            ident = t.get("identifier") or t.get("ticker") or "?"
            ticker = (t.get("ticker") or ident.split("-")[0]).upper()
            decimals = int(t.get("decimals") or 18)
            try:
                raw_bal = int(t.get("balance") or 0)
            except (TypeError, ValueError):
                continue
            amount = raw_bal / (10**decimals) if decimals >= 0 else float(raw_bal)
            if amount <= 0:
                continue
            key = ticker if ticker not in balances else ident
            # Prefer larger amount if duplicate keys
            if key in balances and balances[key] >= amount:
                pass
            else:
                balances[key] = round(amount, 8)
            price = t.get("price")
            value_usd = t.get("valueUsd")
            try:
                price_f = float(price) if price is not None else None
            except (TypeError, ValueError):
                price_f = None
            try:
                value_f = float(value_usd) if value_usd is not None else None
            except (TypeError, ValueError):
                value_f = None
            # Avoid duplicate detail rows
            if any(d.get("identifier") == ident for d in tokens_detail):
                continue
            tokens_detail.append(
                {
                    "identifier": ident,
                    "ticker": ticker,
                    "balance": round(amount, 8),
                    "name": t.get("name"),
                    "price": price_f,
                    "valueUsd": value_f,
                    "usd_price": price_f,
                    "usd_value": value_f,
                }
            )

    # ESDT tokens — page through all fungibles (BTC often is WBTC-… on MultiversX)
    try:
        from_ = 0
        size = 100
        while from_ < 500:
            tr = c.get(
                f"https://api.multiversx.com/accounts/{address}/tokens",
                params={"size": size, "from": from_},
                timeout=20.0,
            )
            if tr.status_code != 200:
                break
            batch = tr.json() or []
            if not batch:
                break
            _ingest_token_rows(batch)
            if len(batch) < size:
                break
            from_ += size
    except Exception:
        pass

    # Explicit check for common BTC wrappers on MultiversX
    for btc_id in ("WBTC-5349b3", "WBTC-e4c595", "HWBTC-49ca31", "BTC-37d9ef"):
        try:
            br = c.get(
                f"https://api.multiversx.com/accounts/{address}/tokens/{btc_id}",
                timeout=12.0,
            )
            if br.status_code == 200:
                _ingest_token_rows([br.json()])
        except Exception:
            continue

    # Meta-ESDT / NFTs not counted as trading cash — skip
    username = account.get("username") or account.get("herotag")

    return {
        "address": address,
        "network": "multiversx",
        "wallet_app": "xPortal",
        "balances": balances,
        "tokens": tokens_detail,
        "egld_price": egld_price,
        "egld_value_usd": egld_value_usd,
        "source": "api.multiversx.com",
        "raw": {
            "username": username,
            "nonce": account.get("nonce"),
            "shard": account.get("shard"),
        },
        "note": (
            "xPortal / MultiversX read-only balances (EGLD + all ESDT tokens with prices when available)."
        ),
        "supported": True,
    }


def fetch_btc_utxo_balance(btc_address: str) -> dict[str, Any]:
    """
    Read-only native Bitcoin balance for a public address (no keys).
    xPortal multi-chain: BTC lives on Bitcoin L1 with a bc1… / 1… / 3… address,
    separate from the MultiversX erd1… address.
    """
    addr = (btc_address or "").strip()
    if not addr or len(addr) < 14:
        raise ValueError("Paste a Bitcoin receive address (bc1… / 1… / 3…)")
    # basic shape check
    if not (
        addr.startswith("bc1")
        or addr.startswith("1")
        or addr.startswith("3")
        or addr.startswith("tb1")
    ):
        raise ValueError("That does not look like a Bitcoin address (expect bc1… / 1… / 3…)")

    c = get_client(20.0)
    sats = 0
    source = "mempool.space"
    try:
        r = c.get(f"https://mempool.space/api/address/{addr}", timeout=20.0)
        r.raise_for_status()
        data = r.json() or {}
        chain = data.get("chain_stats") or {}
        mempool = data.get("mempool_stats") or {}
        funded = int(chain.get("funded_txo_sum") or 0) + int(mempool.get("funded_txo_sum") or 0)
        spent = int(chain.get("spent_txo_sum") or 0) + int(mempool.get("spent_txo_sum") or 0)
        sats = max(0, funded - spent)
    except Exception:
        # fallback blockstream
        source = "blockstream.info"
        r = c.get(f"https://blockstream.info/api/address/{addr}", timeout=20.0)
        r.raise_for_status()
        data = r.json() or {}
        chain = data.get("chain_stats") or {}
        funded = int(chain.get("funded_txo_sum") or 0)
        spent = int(chain.get("spent_txo_sum") or 0)
        sats = max(0, funded - spent)

    btc = sats / 1e8
    # price
    btc_px = 0.0
    try:
        pr = c.get(
            "https://api.binance.com/api/v3/ticker/price",
            params={"symbol": "BTCUSDT"},
            timeout=10.0,
        )
        if pr.status_code == 200:
            btc_px = float(pr.json()["price"])
    except Exception:
        pass
    usd = round(btc * btc_px, 2) if btc_px else 0.0
    return {
        "address": addr,
        "network": "bitcoin",
        "balances": {"BTC": round(btc, 8)},
        "tokens": [
            {
                "ticker": "BTC",
                "identifier": "BTC-native",
                "balance": round(btc, 8),
                "name": "Bitcoin",
                "price": btc_px,
                "valueUsd": usd,
                "usd_price": btc_px,
                "usd_value": usd,
                "price_source": "binance" if btc_px else "unpriced",
            }
        ],
        "btc": round(btc, 8),
        "sats": sats,
        "usd_price": btc_px,
        "usd_value": usd,
        "source": source,
        "note": "Native Bitcoin (not MultiversX WBTC). Read-only public address.",
    }


def fetch_onchain_for_wallet() -> dict[str, Any]:
    """Use connected wallet address to pull on-chain balances."""
    from app.wallet import get_wallet

    w = get_wallet()
    if not w:
        raise ValueError("Connect a wallet first")
    addr = (w.get("address") or "").strip()
    provider = w.get("provider")
    if provider == "demo" or not addr or addr.startswith("demo"):
        raise ValueError(
            "Demo wallet has no chain address. Connect xPortal (erd1…) or MetaMask (0x…)."
        )

    if addr.startswith("erd1") or provider == "xportal":
        data = fetch_multiversx_balance(addr)
        data["multichain_hint"] = (
            "xPortal is multi-chain. erd1 = MultiversX (auto). "
            "BTC/ETH/etc. use other addresses — link once, then every Sync refreshes them."
        )
        # All saved chain addresses (BTC, ETH, …) — auto every connect/sync
        meta = w.get("meta") or {}
        try:
            from app.multichain import fetch_linked_chains

            linked = fetch_linked_chains(meta)
            data["linked_chains"] = linked.get("chains") or {}
            data["linked_errors"] = linked.get("errors") or {}
            if linked.get("balances"):
                data["balances"] = {**(data.get("balances") or {}), **linked["balances"]}
            if linked.get("tokens"):
                data["tokens"] = list(data.get("tokens") or []) + list(linked["tokens"])
            if linked.get("chains", {}).get("bitcoin"):
                data["bitcoin"] = linked["chains"]["bitcoin"]
            if linked.get("balances") or linked.get("tokens"):
                data["note"] = (
                    "MultiversX + linked chains (auto). "
                    "New MultiversX tokens appear on Sync; linked BTC/ETH update on Sync too."
                )
        except Exception as exc:
            data["linked_error"] = str(exc)
            # legacy single BTC field
            btc_addr = (meta.get("btc_address") or "").strip()
            if btc_addr:
                try:
                    btc = fetch_btc_utxo_balance(btc_addr)
                    data["bitcoin"] = btc
                    data["balances"] = {**(data.get("balances") or {}), **(btc.get("balances") or {})}
                    data["tokens"] = list(data.get("tokens") or []) + list(btc.get("tokens") or [])
                except Exception as exc2:
                    data["bitcoin_error"] = str(exc2)
    else:
        data = fetch_evm_balances(addr, "ethereum")
        multi: dict[str, Any] = {"ethereum": data.get("balances") or {}}
        for net in ("bsc", "polygon"):
            try:
                multi[net] = fetch_evm_balances(addr, net).get("balances") or {}
            except Exception as exc:
                multi[net] = {"error": str(exc)}
        data["also_bsc"] = multi.get("bsc") or {}
        data["multi_chain"] = multi
        data["note"] = (
            "Read-only multi-chain balances (Ethereum + BSC + Polygon) via public RPC. "
            "No keys used."
        )

    data["provider"] = provider
    data["wallet_label"] = w.get("label")
    return data


def xportal_support_info() -> dict[str, Any]:
    return {
        "supported": True,
        "connect": "Pick xPortal wallet → paste public erd1… address only (never seed)",
        "on_chain": "On-chain balance loads EGLD + ESDT tokens (USDC, USDT, …) from MultiversX API",
        "trading": {
            "paper": "Full practice trades, DCA, ideas with your practice balance",
            "live": (
                "On-chain LIVE swaps are not enabled yet (would need WalletConnect/signing). "
                "For LIVE market orders today use Binance/Bybit/Kraken trade-only API keys."
            ),
        },
        "stables": ["USDC", "USDT", "WEGLD"],
        "docs": "https://docs.multiversx.com/",
    }
