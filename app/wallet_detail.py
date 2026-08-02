"""Full wallet view: total value, holdings, ledger history, equity curve, trade log."""

from __future__ import annotations

from typing import Any

from app.db import get_db, loads, row_to_dict, rows_to_list, utcnow
from app.positions_live import enrich_open_positions, portfolio_unrealized
from app.wallet import get_session, get_wallet


def full_wallet_view(history_limit: int = 100) -> dict[str, Any]:
    wallet = get_wallet()
    sess = get_session()
    if not wallet:
        return {
            "connected": False,
            "hint": "Connect a wallet to see full value, details, and history.",
        }

    with get_db() as conn:
        port = row_to_dict(conn.execute("SELECT * FROM portfolio WHERE id = 1").fetchone())
        positions = rows_to_list(conn.execute("SELECT * FROM positions ORDER BY opened_at DESC").fetchall())
        for p in positions:
            p["meta"] = loads(p.get("meta_json"), {})
        positions = enrich_open_positions(positions)
        u = portfolio_unrealized(positions)

        cash = float(port["cash"]) if port else 0
        holdings_value = sum(float(p.get("market_value") or 0) for p in positions)
        total_value = cash + holdings_value
        starting = float(wallet.get("balance_usdt") or 0) or 10_000.0
        # prefer first equity snapshot as start if available
        first_snap = row_to_dict(
            conn.execute("SELECT equity FROM equity_snapshots ORDER BY id ASC LIMIT 1").fetchone()
        )
        if first_snap:
            starting = float(first_snap["equity"])

        all_time_return = total_value - starting
        all_time_return_pct = ((total_value / starting) - 1) * 100 if starting else 0

        trades = rows_to_list(
            conn.execute(
                "SELECT * FROM bets ORDER BY id DESC LIMIT ?",
                (history_limit,),
            ).fetchall()
        )
        for t in trades:
            t["meta"] = loads(t.get("meta_json"), {})
            t["pnl"] = float(t.get("pnl") or 0)
            t["result"] = (
                "win" if t["pnl"] > 0 else "loss" if t["pnl"] < 0 else "open_or_flat"
            )

        cross = []
        has_cross = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='cross_trades'"
        ).fetchone()
        if has_cross:
            cross = rows_to_list(
                conn.execute("SELECT * FROM cross_trades ORDER BY id DESC LIMIT 50").fetchall()
            )

        equity_curve = rows_to_list(
            conn.execute(
                """
                SELECT created_at, equity, cash, open_positions
                FROM equity_snapshots ORDER BY id DESC LIMIT 120
                """
            ).fetchall()
        )
        equity_curve = list(reversed(equity_curve))

        realized = float(
            conn.execute("SELECT COALESCE(SUM(pnl),0) AS s FROM bets").fetchone()["s"]
        )
        wins = conn.execute("SELECT COUNT(*) AS c FROM bets WHERE pnl > 0").fetchone()["c"]
        losses = conn.execute("SELECT COUNT(*) AS c FROM bets WHERE pnl < 0").fetchone()["c"]
        n_trades = conn.execute("SELECT COUNT(*) AS c FROM bets").fetchone()["c"]

        # simple ledger: deposits (connect) + each trade
        ledger = []
        ledger.append(
            {
                "at": wallet.get("connected_at"),
                "type": "connect",
                "label": f"Connected {wallet.get('provider')} · start balance",
                "amount": float(wallet.get("balance_usdt") or starting),
                "balance_after": None,
            }
        )
        for t in reversed(trades):
            ledger.append(
                {
                    "at": t.get("created_at"),
                    "type": t.get("side") or "trade",
                    "label": f"{t.get('side')} {t.get('symbol')} · {t.get('strategy') or ''}",
                    "amount": float(t.get("notional") or 0),
                    "pnl": float(t.get("pnl") or 0),
                    "mode": (t.get("meta") or {}).get("mode") or t.get("mode"),
                }
            )

    holdings = []
    for p in positions:
        mv = float(p.get("market_value") or 0)
        holdings.append(
            {
                "symbol": p["symbol"],
                "qty": p["qty"],
                "entry_price": p["entry_price"],
                "mark_price": p.get("mark_price"),
                "market_value": mv,
                "cost_basis": p.get("cost_basis"),
                "unrealized_pnl": p.get("unrealized_pnl"),
                "unrealized_pnl_pct": p.get("unrealized_pnl_pct"),
                "result_label": p.get("result_label"),
                "allocation_pct": round((mv / total_value) * 100, 2) if total_value else 0,
                "stop_loss_price": p.get("stop_loss_price"),
                "take_profit_price": p.get("take_profit_price"),
                "mode": p.get("mode"),
            }
        )
    cash_alloc = round((cash / total_value) * 100, 2) if total_value else 100

    # On-chain asset breakdown (xPortal / watch wallets) — all coins with USD
    meta = wallet.get("meta") or {}
    onchain_breakdown = (
        meta.get("onchain_breakdown")
        or (meta.get("onchain_usd") or {}).get("breakdown")
        or []
    )
    onchain_assets = []
    onchain_total = 0.0
    for row in onchain_breakdown:
        val = float(row.get("usd_value") or 0)
        amt = float(row.get("amount") or 0)
        if amt <= 0 and val <= 0:
            continue
        onchain_total += val
        onchain_assets.append(
            {
                "asset": row.get("asset") or row.get("ticker"),
                "ticker": row.get("ticker") or str(row.get("asset") or "").split("-")[0],
                "amount": amt,
                "usd_price": row.get("usd_price"),
                "usd_value": val,
                "price_source": row.get("price_source"),
                "allocation_pct": 0,
            }
        )
    # Prefer live on-chain total for xPortal display when present
    if wallet.get("provider") == "xportal" and onchain_total > 0:
        total_value = onchain_total + holdings_value
        # free cash ≈ stables for display
        stables = float((meta.get("onchain_usd") or {}).get("stables_usd") or 0)
        if stables > 0:
            cash = stables
        all_time_return = total_value - starting
        all_time_return_pct = ((total_value / starting) - 1) * 100 if starting else 0
        cash_alloc = round((cash / total_value) * 100, 2) if total_value else 0
    for a in onchain_assets:
        a["allocation_pct"] = (
            round((float(a["usd_value"]) / total_value) * 100, 2) if total_value else 0
        )

    # Allocation slices for pie: prefer on-chain coins; else cash + open positions
    allocation = []
    if onchain_assets:
        for a in onchain_assets:
            if float(a.get("usd_value") or 0) > 0:
                allocation.append(
                    {
                        "label": a.get("ticker") or a.get("asset"),
                        "value": float(a["usd_value"]),
                        "kind": "onchain",
                    }
                )
        for h in holdings:
            if float(h.get("market_value") or 0) > 0:
                allocation.append(
                    {
                        "label": str(h.get("symbol") or "").split("/")[0],
                        "value": float(h["market_value"]),
                        "kind": "position",
                    }
                )
    else:
        if cash > 0:
            allocation.append({"label": "Cash", "value": cash, "kind": "cash"})
        for h in holdings:
            if float(h.get("market_value") or 0) > 0:
                allocation.append(
                    {
                        "label": str(h.get("symbol") or "").split("/")[0],
                        "value": float(h["market_value"]),
                        "kind": "position",
                    }
                )

    # Held tickers on MultiversX (for UI notes about missing BTC etc.)
    held_tickers = {
        str(a.get("ticker") or a.get("asset") or "").upper().split("-")[0]
        for a in onchain_assets
    }
    # BTC on MultiversX is usually WBTC
    has_btc = any(t in held_tickers for t in ("BTC", "WBTC", "HWBTC", "BTCB"))
    btc_note = None
    if wallet.get("provider") == "xportal" and not has_btc:
        btc_note = (
            "No BTC on this MultiversX erd1 address (and no linked Bitcoin address yet). "
            "xPortal is multi-chain: BTC usually lives on the Bitcoin network with a bc1… address. "
            "In xPortal: Receive → Bitcoin → copy address → paste in Orion (Link BTC + sync). "
            "MultiversX holdings below are EGLD/ESDT only."
        )

    # Markets you can trade (held coins ≠ tradable markets)
    # xPortal often has almost no stables but large EGLD — still allow buyable list from total
    buyable = []
    free = float(cash or 0)
    if wallet.get("provider") == "xportal" and free < 5 and total_value >= 5:
        free = float(total_value)  # buying power ≈ full wallet estimate (guided swaps)
    if free >= 5:
        for base in ("BTC", "ETH", "SOL", "EGLD", "BNB", "XRP"):
            buyable.append(
                {
                    "symbol": f"{base}/USDT",
                    "base": base,
                    "available_quote_usd": round(free, 2),
                    "note": "Can open idea/manual trade (not the same as already holding the coin)",
                }
            )

    return {
        "connected": True,
        "updated_at": utcnow(),
        "wallet": {
            "provider": wallet.get("provider"),
            "label": wallet.get("label"),
            "address": wallet.get("address"),
            "kind": wallet.get("kind"),
            "can_live": wallet.get("can_live"),
            "quote_asset": sess.get("quote_asset") or wallet.get("quote_asset"),
            "stables": wallet.get("stables"),
            "live_enabled": sess.get("live_enabled"),
            "connected_at": wallet.get("connected_at"),
            "synced_at": meta.get("synced_at"),
            "btc_address": meta.get("btc_address"),
            "btc_last": meta.get("btc_last"),
        },
        "value": {
            "total": round(total_value, 2),
            "cash": round(cash, 2),
            "holdings": round(holdings_value, 2),
            "onchain_total": round(onchain_total, 2),
            "unrealized_pnl": u["unrealized_total"],
            "realized_pnl": round(realized, 2),
            "starting": round(starting, 2),
            "all_time_return": round(all_time_return, 2),
            "all_time_return_pct": round(all_time_return_pct, 3),
            "cash_allocation_pct": cash_alloc,
        },
        "performance": {
            "trades": n_trades,
            "wins": wins,
            "losses": losses,
            "win_rate": round(wins / (wins + losses), 3) if (wins + losses) else 0,
            "open_winning": u["open_winning"],
            "open_losing": u["open_losing"],
        },
        "holdings": holdings,
        "onchain_assets": onchain_assets,
        "allocation": allocation,
        "buyable_markets": buyable,
        "has_btc_onchain": has_btc,
        "btc_note": btc_note,
        "open_positions": positions,
        "trade_history": trades,
        "cross_history": cross,
        "equity_curve": equity_curve,
        "ledger": list(reversed(ledger))[: history_limit],
    }


def export_trade_history_csv() -> str:
    view = full_wallet_view(500)
    lines = ["created_at,symbol,side,qty,price,notional,pnl,strategy,mode,status"]
    for t in view.get("trade_history") or []:
        mode = (t.get("meta") or {}).get("mode") or t.get("mode") or ""
        lines.append(
            ",".join(
                [
                    str(t.get("created_at") or ""),
                    str(t.get("symbol") or ""),
                    str(t.get("side") or ""),
                    str(t.get("qty") or ""),
                    str(t.get("price") or ""),
                    str(t.get("notional") or ""),
                    str(t.get("pnl") or ""),
                    str(t.get("strategy") or "").replace(",", " "),
                    str(mode),
                    str(t.get("status") or ""),
                ]
            )
        )
    return "\n".join(lines) + "\n"
