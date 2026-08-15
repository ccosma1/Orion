"""
Build trade / arb ideas sized to the connected wallet — always manual approve.
"""

from __future__ import annotations

import uuid
from typing import Any

from app.ai_strategy import propose_strategy
from app.arbitrage import scan_arbitrage
from app.broker import PaperBroker
from app.config import get_settings
from app.cycle import resolve_spot_action
from app.db import dumps, get_db, utcnow
from app.market import enrich_with_indicators, fetch_tickers
from app.research import run_research
from app.risk import validate_decision
from app.trade_card import enrich_candidate
from app.wallet import require_wallet, symbol_list_for_quote


def _wallet_scaled_size(equity: float, settings) -> float:
    """Suggest size as % of wallet: smaller wallets can still use 5%, larger cap at max."""
    # Always size relative to wallet; default 5% of equity, clipped to max
    base = 0.05
    if equity < 500:
        base = 0.08
    elif equity > 50_000:
        base = 0.03
    return min(settings.max_position_pct, base)


def build_money_ideas() -> dict[str, Any]:
    wallet = require_wallet()
    settings = get_settings()
    broker = PaperBroker()
    now = utcnow()

    symbols = symbol_list_for_quote()
    tickers = enrich_with_indicators(fetch_tickers(symbols))
    prices = {t["symbol"]: t["price"] for t in tickers}
    broker.mark_to_market(prices)
    research = run_research(tickers)
    arb = scan_arbitrage()

    portfolio = broker.get_portfolio()
    equity = float(portfolio["equity"])
    cash = float(portfolio["cash"])
    suggested = _wallet_scaled_size(equity, settings)

    portfolio_for_ai = {
        "cash": cash,
        "equity": equity,
        "mode": "paper",
        "suggested_size_pct": suggested,
        "max_position_pct": settings.max_position_pct,
        "wallet": {
            "provider": wallet.get("provider"),
            "address": wallet.get("address"),
            "kind": wallet.get("kind"),
            "balance_usdt": wallet.get("balance_usdt"),
        },
        "positions": [
            {
                "symbol": p["symbol"],
                "side": p["side"],
                "qty": p["qty"],
                "entry_price": p["entry_price"],
            }
            for p in portfolio["positions"]
        ],
        "instruction": (
            f"Wallet equity is {equity:.2f} USDT, cash {cash:.2f}. "
            f"Propose size_pct_equity around {suggested:.3f} (never above {settings.max_position_pct}). "
            "Always include stop_loss_pct and take_profit_pct."
        ),
    }

    research = {
        **research,
        "arb_top": (arb.get("opportunities") or [])[:5],
        "summary": (research.get("summary") or "")
        + " Arbitrage scan: "
        + arb.get("blurb", "")
        + f" Wallet-sized suggestions for equity={equity:.0f}.",
    }

    proposal_ai = propose_strategy(tickers, research, portfolio_for_ai)

    open_count = len(portfolio["positions"])
    holding_map = {p["symbol"]: p for p in portfolio["positions"]}
    holding = set(holding_map)
    ticker_map = {t["symbol"]: t for t in tickers}
    daily_pnl = (equity - settings.starting_equity) / settings.starting_equity if settings.starting_equity else 0
    src = proposal_ai.get("source")

    candidates: list[dict[str, Any]] = []
    idx = 0

    def add_cand(raw: dict[str, Any]) -> None:
        nonlocal idx
        raw.setdefault("source", src)
        raw["_ticker"] = ticker_map.get(raw.get("symbol"))
        candidates.append(enrich_candidate(raw, equity=equity, cash=cash, max_position_pct=settings.max_position_pct))
        idx += 1

    for decision in proposal_ai.get("decisions") or []:
        sym = decision.get("symbol")
        if not sym:
            continue
        if not decision.get("price"):
            decision["price"] = prices.get(sym)
        raw_action = (decision.get("action") or "hold").lower()
        action, skip_reason = resolve_spot_action(
            raw_action, (holding_map.get(sym) or {}).get("side")
        )
        rationale = decision.get("rationale") or ""
        if skip_reason:
            rationale = "No short — paper spot desk. Stay flat."
        elif action == "close" and raw_action in ("sell", "short"):
            rationale = "Exit long on opposing signal — " + rationale
        cand_id = f"t{idx}"
        # Force wallet-scaled size if model under/over sizes
        want = float(decision.get("size_pct_equity") or suggested)
        want = max(0.01, min(want, settings.max_position_pct))
        decision["size_pct_equity"] = want
        plan_keys = {
            "horizon": decision.get("horizon"),
            "signal_tf": decision.get("signal_tf"),
            "expected_hold": decision.get("expected_hold"),
            "invalidation_bars": decision.get("invalidation_bars"),
            "rsi_14": decision.get("rsi_14"),
            "trend": decision.get("trend"),
            "indicators_tf": decision.get("indicators_tf"),
            "source": src or decision.get("source"),
        }

        if skip_reason:
            add_cand(
                {
                    "id": cand_id,
                    "kind": "trade",
                    "symbol": sym,
                    "action": action,
                    "confidence": float(decision.get("confidence") or 0),
                    "size_pct_equity": 0,
                    "clipped_size_pct": 0,
                    "price": decision.get("price"),
                    "strategy": decision.get("strategy") or "grok_discretionary",
                    "rationale": rationale,
                    "stop_loss_pct": decision.get("stop_loss_pct"),
                    "take_profit_pct": decision.get("take_profit_pct"),
                    "selectable": False,
                    "selected_default": False,
                    "risk_ok": False,
                    "risk_reason": skip_reason,
                    "block_reason": "No short — paper spot desk. Stay flat.",
                    **plan_keys,
                }
            )
            continue

        if action == "hold" or not decision.get("price"):
            add_cand(
                {
                    "id": cand_id,
                    "kind": "trade",
                    "symbol": sym,
                    "action": action,
                    "confidence": float(decision.get("confidence") or 0),
                    "size_pct_equity": 0,
                    "clipped_size_pct": 0,
                    "price": decision.get("price"),
                    "strategy": decision.get("strategy") or "grok_discretionary",
                    "rationale": rationale,
                    "stop_loss_pct": decision.get("stop_loss_pct"),
                    "take_profit_pct": decision.get("take_profit_pct"),
                    "selectable": False,
                    "selected_default": False,
                    "risk_ok": False,
                    "risk_reason": "hold_or_no_price",
                    **plan_keys,
                }
            )
            continue

        verdict = validate_decision(
            {**decision, "action": action},
            equity=equity,
            cash=cash,
            open_positions=open_count,
            daily_pnl_pct=daily_pnl,
            already_holding=sym in holding,
        )
        add_cand(
            {
                "id": cand_id,
                "kind": "trade",
                "symbol": sym,
                "action": action,
                "confidence": float(decision.get("confidence") or 0),
                "size_pct_equity": want,
                "clipped_size_pct": verdict.clipped_size_pct if verdict.ok else 0,
                "price": decision.get("price"),
                "strategy": decision.get("strategy")
                or proposal_ai.get("preferred_method")
                or "grok_discretionary",
                "rationale": rationale,
                "stop_loss_pct": decision.get("stop_loss_pct"),
                "take_profit_pct": decision.get("take_profit_pct"),
                "slippage_pct": 0.001,
                "selectable": verdict.ok,
                "selected_default": verdict.ok,
                "risk_ok": verdict.ok,
                "risk_reason": verdict.reason,
                **plan_keys,
            }
        )

    if not any(c.get("selectable") for c in candidates) and tickers:
        t0 = tickers[0]
        size = suggested
        decision = {
            "action": "buy",
            "confidence": max(settings.min_confidence, 0.6),
            "size_pct_equity": size,
            "symbol": t0["symbol"],
        }
        verdict = validate_decision(
            decision,
            equity=equity,
            cash=cash,
            open_positions=open_count,
            daily_pnl_pct=daily_pnl,
            already_holding=t0["symbol"] in holding,
        )
        add_cand(
            {
                "id": f"t{idx}",
                "kind": "trade",
                "symbol": t0["symbol"],
                "action": "buy",
                "confidence": decision["confidence"],
                "size_pct_equity": size,
                "clipped_size_pct": verdict.clipped_size_pct if verdict.ok else 0,
                "price": t0["price"],
                "strategy": "momentum_trend",
                "rationale": (
                    f"Wallet-sized practice idea on {t0['symbol']} "
                    f"(~{size*100:.0f}% of {equity:.0f} USDT equity). Edit amount before starting."
                ),
                "stop_loss_pct": 0.02,
                "take_profit_pct": 0.04,
                "slippage_pct": 0.001,
                "selectable": verdict.ok,
                "selected_default": False,
                "risk_ok": verdict.ok,
                "risk_reason": verdict.reason,
            }
        )

    for opp in (arb.get("opportunities") or [])[:5]:
        if not opp.get("actionable"):
            continue
        size = min(settings.max_position_pct, 0.03)
        decision = {
            "action": "buy",
            "confidence": min(0.85, 0.55 + opp["est_net_pct_after_fees"] / 10),
            "size_pct_equity": size,
            "symbol": opp["symbol"],
        }
        verdict = validate_decision(
            decision,
            equity=equity,
            cash=cash,
            open_positions=open_count + sum(1 for c in candidates if c.get("selectable")),
            daily_pnl_pct=daily_pnl,
            already_holding=opp["symbol"] in holding,
        )
        add_cand(
            {
                "id": f"a{idx}",
                "kind": "arbitrage",
                "symbol": opp["symbol"],
                "action": "buy",
                "confidence": decision["confidence"],
                "size_pct_equity": size,
                "clipped_size_pct": verdict.clipped_size_pct if verdict.ok else 0,
                "price": opp["buy_price"],
                "strategy": "arbitrage_scan",
                "rationale": (
                    f"Arb: buy {opp['buy_venue']} @ {opp['buy_price']} / "
                    f"sell {opp['sell_venue']} @ {opp['sell_price']} "
                    f"(~{opp['est_net_pct_after_fees']}% net est). Sized to wallet."
                ),
                "arb": opp,
                "stop_loss_pct": 0.015,
                "take_profit_pct": max(0.02, float(opp["est_net_pct_after_fees"]) / 100),
                "slippage_pct": 0.0015,
                "selectable": verdict.ok,
                "selected_default": False,
                "risk_ok": verdict.ok,
                "risk_reason": verdict.reason,
            }
        )

    proposal_id = uuid.uuid4().hex[:12]
    body = {
        "id": proposal_id,
        "created_at": now,
        "status": "pending",
        "mode": "paper",
        "wallet": {
            "provider": wallet.get("provider"),
            "address": wallet.get("address"),
            "label": wallet.get("label"),
            "equity": equity,
            "cash": cash,
        },
        "sizing": {
            "equity": equity,
            "cash": cash,
            "suggested_size_pct": suggested,
            "max_position_pct": settings.max_position_pct,
            "note": "Every idea amount is computed from YOUR wallet equity. Edit USDT amount per row before start.",
        },
        "regime": research.get("regime"),
        "preferred_method": proposal_ai.get("preferred_method"),
        "market_view": proposal_ai.get("market_view"),
        "source": proposal_ai.get("source"),
        "research_summary": research.get("summary"),
        "arb": {
            "blurb": arb.get("blurb"),
            "offline_demo_prices": arb.get("offline_demo_prices"),
            "opportunities": arb.get("opportunities") or [],
        },
        "portfolio": portfolio,
        "prices": prices,
        "candidates": candidates,
        "howto": (
            "Review trade details (entry, SL, TP, size). Change amount / stop / target per idea, "
            "tick to start, or use Manual bet below."
        ),
    }

    with get_db() as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS proposals (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                status TEXT NOT NULL,
                regime TEXT,
                market_view TEXT,
                preferred_method TEXT,
                source TEXT,
                body_json TEXT NOT NULL
            )
            """
        )
        conn.execute("UPDATE proposals SET status = 'superseded' WHERE status = 'pending'")
        conn.execute(
            """
            INSERT INTO proposals (id, created_at, status, regime, market_view, preferred_method, source, body_json)
            VALUES (?, ?, 'pending', ?, ?, ?, ?, ?)
            """,
            (
                proposal_id,
                now,
                body.get("regime"),
                body.get("market_view"),
                body.get("preferred_method"),
                body.get("source"),
                dumps(body),
            ),
        )
        conn.execute(
            "INSERT INTO cycle_logs (created_at, status, message, decisions_json) VALUES (?, ?, ?, ?)",
            (
                now,
                "proposed",
                f"Money ideas {proposal_id}: {sum(1 for c in candidates if c['selectable'])} selectable",
                dumps({"proposal_id": proposal_id}),
            ),
        )

    return body
