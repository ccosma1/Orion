"""Research → propose bets → (you choose) → execute selected."""

from __future__ import annotations

import uuid
from typing import Any

from app.ai_strategy import propose_strategy
from app.broker import PaperBroker
from app.config import get_settings
from app.db import dumps, get_db, loads, row_to_dict, rows_to_list, utcnow
from app.market import enrich_with_indicators, fetch_tickers
from app.research import run_research
from app.risk import validate_decision
from app.timeframe_plan import attach_timeframe_plan, plan_slice


def resolve_spot_action(action: str, holding_side: str | None) -> tuple[str, str | None]:
    """Paper spot: sell/short closes a long; otherwise refuse (never silent buy)."""
    act = (action or "hold").lower()
    if act in ("sell", "short"):
        if holding_side == "long":
            return "close", None
        return act, "no_short_paper_spot"
    return act, None


def _daily_pnl_pct(broker: PaperBroker) -> float:
    settings = get_settings()
    port = broker.get_portfolio()
    start = settings.starting_equity
    if start <= 0:
        return 0.0
    return (float(port["equity"]) - start) / start


def _ensure_proposals_table(conn) -> None:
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


def propose_cycle() -> dict[str, Any]:
    """Build a proposal of candidate bets. Does NOT place trades until you approve."""
    settings = get_settings()
    broker = PaperBroker()
    now = utcnow()

    tickers = enrich_with_indicators(fetch_tickers(settings.symbol_list))
    prices = {t["symbol"]: t["price"] for t in tickers}
    broker.mark_to_market(prices)

    research = run_research(tickers)
    portfolio = broker.get_portfolio()
    portfolio_for_ai = {
        "cash": portfolio["cash"],
        "equity": portfolio["equity"],
        "mode": settings.trading_mode,
        "positions": [
            {
                "symbol": p["symbol"],
                "side": p["side"],
                "qty": p["qty"],
                "entry_price": p["entry_price"],
                "strategy": p.get("strategy"),
            }
            for p in portfolio["positions"]
        ],
    }

    proposal_ai = propose_strategy(tickers, research, portfolio_for_ai)

    open_count = len(portfolio["positions"])
    holding_map = {p["symbol"]: p for p in portfolio["positions"]}
    holding = set(holding_map)
    ticker_map = {t["symbol"]: t for t in tickers}
    daily_pnl = _daily_pnl_pct(broker)
    equity = float(portfolio_for_ai["equity"])
    cash = float(portfolio_for_ai["cash"])
    src = proposal_ai.get("source")

    candidates: list[dict[str, Any]] = []
    for i, decision in enumerate(proposal_ai.get("decisions") or []):
        sym = decision.get("symbol")
        if not sym:
            continue
        if not decision.get("price"):
            decision["price"] = prices.get(sym)

        raw_action = (decision.get("action") or "hold").lower()
        action, skip_reason = resolve_spot_action(
            raw_action, (holding_map.get(sym) or {}).get("side")
        )
        if skip_reason and raw_action in ("sell", "short"):
            decision["rationale"] = "No short — paper spot desk. Stay flat."
        elif action == "close" and raw_action in ("sell", "short"):
            decision["rationale"] = "Exit long on opposing signal — " + (decision.get("rationale") or "")

        cand_id = f"c{i}"
        base = attach_timeframe_plan(
            {
                "id": cand_id,
                "index": i,
                "symbol": sym,
                "action": action,
                "confidence": float(decision.get("confidence") or 0),
                "size_pct_equity": float(decision.get("size_pct_equity") or 0),
                "strategy": decision.get("strategy") or proposal_ai.get("preferred_method") or "grok_discretionary",
                "rationale": decision.get("rationale") or "",
                "stop_loss_pct": decision.get("stop_loss_pct"),
                "take_profit_pct": decision.get("take_profit_pct"),
                "price": decision.get("price"),
                "selected_default": False,
                "source": src or decision.get("source"),
                "horizon": decision.get("horizon"),
                "signal_tf": decision.get("signal_tf"),
                "expected_hold": decision.get("expected_hold"),
                "invalidation_bars": decision.get("invalidation_bars"),
            },
            ticker=ticker_map.get(sym),
            source=src or decision.get("source"),
        )
        if skip_reason:
            candidates.append(
                {
                    **base,
                    "risk_ok": False,
                    "risk_reason": skip_reason,
                    "clipped_size_pct": 0,
                    "est_notional": 0,
                    "selectable": False,
                    "selected_default": False,
                    "block_reason": "No short — paper spot desk. Stay flat.",
                }
            )
            continue

        if not base["price"]:
            candidates.append(
                {
                    **base,
                    "risk_ok": False,
                    "risk_reason": "no_price",
                    "clipped_size_pct": 0,
                    "est_notional": 0,
                    "selectable": False,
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

        clipped = verdict.clipped_size_pct if verdict.ok else 0.0
        # HOLD is never selectable as a trade
        selectable = verdict.ok and base["action"] != "hold"
        # Pre-check holds as info-only
        if base["action"] == "hold":
            candidates.append(
                {
                    **base,
                    "risk_ok": False,
                    "risk_reason": "hold_info_only",
                    "clipped_size_pct": 0,
                    "est_notional": 0,
                    "selectable": False,
                    "selected_default": False,
                }
            )
            continue

        candidates.append(
            {
                **base,
                "risk_ok": verdict.ok,
                "risk_reason": verdict.reason,
                "clipped_size_pct": clipped,
                "est_notional": round(equity * clipped, 2) if clipped else 0,
                "selectable": selectable,
                "selected_default": selectable and float(decision.get("confidence") or 0) >= settings.min_confidence,
            }
        )

    proposal_id = uuid.uuid4().hex[:12]
    body = {
        "id": proposal_id,
        "created_at": now,
        "status": "pending",
        "mode": settings.trading_mode,
        "regime": research.get("regime"),
        "preferred_method": proposal_ai.get("preferred_method"),
        "market_view": proposal_ai.get("market_view"),
        "source": proposal_ai.get("source"),
        "research_id": research.get("id"),
        "research_summary": research.get("summary"),
        "portfolio": portfolio,
        "tickers": tickers,
        "prices": prices,
        "candidates": candidates,
        "howto": "Tick the bets you want, then press Start selected bets. Unticked bets are skipped.",
    }

    with get_db() as conn:
        _ensure_proposals_table(conn)
        # Expire older pending
        conn.execute(
            "UPDATE proposals SET status = 'superseded' WHERE status = 'pending'"
        )
        conn.execute(
            """
            INSERT INTO proposals (id, created_at, status, regime, market_view, preferred_method, source, body_json)
            VALUES (?, ?, 'pending', ?, ?, ?, ?, ?)
            """,
            (
                proposal_id,
                now,
                body["regime"],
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
                f"Proposal {proposal_id}: {sum(1 for c in candidates if c['selectable'])} selectable bets",
                dumps({"proposal_id": proposal_id, "n": len(candidates)}),
            ),
        )

    return body


def get_proposal(proposal_id: str) -> dict[str, Any] | None:
    with get_db() as conn:
        _ensure_proposals_table(conn)
        row = row_to_dict(
            conn.execute("SELECT * FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
        )
    if not row:
        return None
    body = loads(row["body_json"], {})
    body["status"] = row["status"]
    return body


def get_pending_proposal() -> dict[str, Any] | None:
    with get_db() as conn:
        _ensure_proposals_table(conn)
        row = row_to_dict(
            conn.execute(
                "SELECT * FROM proposals WHERE status = 'pending' ORDER BY created_at DESC LIMIT 1"
            ).fetchone()
        )
    if not row:
        return None
    body = loads(row["body_json"], {})
    body["status"] = row["status"]
    return body


def list_proposals(limit: int = 10) -> list[dict[str, Any]]:
    with get_db() as conn:
        _ensure_proposals_table(conn)
        return rows_to_list(
            conn.execute(
                """
                SELECT id, created_at, status, regime, preferred_method, source
                FROM proposals ORDER BY created_at DESC LIMIT ?
                """,
                (limit,),
            ).fetchall()
        )


def reject_proposal(proposal_id: str) -> dict[str, Any]:
    with get_db() as conn:
        _ensure_proposals_table(conn)
        row = row_to_dict(
            conn.execute("SELECT * FROM proposals WHERE id = ?", (proposal_id,)).fetchone()
        )
        if not row:
            raise ValueError("Proposal not found")
        if row["status"] != "pending":
            raise ValueError(f"Proposal already {row['status']}")
        conn.execute(
            "UPDATE proposals SET status = 'rejected' WHERE id = ?", (proposal_id,)
        )
        conn.execute(
            "INSERT INTO cycle_logs (created_at, status, message, decisions_json) VALUES (?, ?, ?, ?)",
            (utcnow(), "rejected", f"Proposal {proposal_id} rejected by user", dumps({"proposal_id": proposal_id})),
        )
    return {"ok": True, "proposal_id": proposal_id, "status": "rejected"}


def execute_selected(
    proposal_id: str,
    selected_ids: list[str] | None = None,
    overrides: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Execute approved candidates. overrides: [{id, amount_usdt, stop_loss_pct, take_profit_pct, slippage_pct}]."""
    from app.trade_card import levels, size_from_wallet

    proposal = get_proposal(proposal_id)
    if not proposal:
        raise ValueError("Proposal not found")
    if proposal.get("status") != "pending":
        raise ValueError(f"Proposal is {proposal.get('status')}, not pending")

    ov_map: dict[str, dict[str, Any]] = {}
    for o in overrides or []:
        if o.get("id"):
            ov_map[str(o["id"])] = o
    selected_set = set(selected_ids or []) | set(ov_map.keys())
    if not selected_set:
        raise ValueError("No bets selected")

    broker = PaperBroker()
    prices = proposal.get("prices") or {}
    settings = get_settings()
    try:
        tickers = enrich_with_indicators(fetch_tickers(settings.symbol_list))
        prices = {t["symbol"]: t["price"] for t in tickers}
        broker.mark_to_market(prices)
    except Exception:
        pass

    portfolio = broker.get_portfolio()
    open_count = len(portfolio["positions"])
    holding = {p["symbol"] for p in portfolio["positions"]}
    daily_pnl = _daily_pnl_pct(broker)
    results: list[dict[str, Any]] = []
    equity = float(portfolio["equity"])
    cash = float(portfolio["cash"])

    for cand in proposal.get("candidates") or []:
        cid = cand.get("id")
        if cid not in selected_set:
            results.append({"candidate": cand, "status": "user_skipped", "reason": "not_selected"})
            continue
        if not cand.get("selectable") and cid not in ov_map:
            results.append(
                {"candidate": cand, "status": "skipped", "reason": cand.get("risk_reason") or "not_selectable"}
            )
            continue

        ov = ov_map.get(cid, {})
        sym = cand["symbol"]
        price = float(prices.get(sym) or cand.get("price") or 0)
        if not price:
            results.append({"candidate": cand, "status": "rejected", "reason": "no_price"})
            continue

        pos = next((p for p in portfolio["positions"] if p["symbol"] == sym), None)
        holding_side = (pos or {}).get("side")
        action, skip_reason = resolve_spot_action(cand.get("action"), holding_side)
        if skip_reason:
            results.append({"candidate": cand, "status": "skipped", "reason": skip_reason})
            continue

        sl = float(ov.get("stop_loss_pct") if ov.get("stop_loss_pct") is not None else cand.get("stop_loss_pct") or 0.02)
        tp = float(ov.get("take_profit_pct") if ov.get("take_profit_pct") is not None else cand.get("take_profit_pct") or 0.04)
        slip = float(ov.get("slippage_pct") if ov.get("slippage_pct") is not None else cand.get("slippage_pct") or 0.001)

        if ov.get("amount_usdt") is not None:
            amt = float(ov["amount_usdt"])
            size_pct = min(amt / equity, settings.max_position_pct) if equity > 0 else 0
        elif ov.get("size_pct") is not None:
            size_pct = float(ov["size_pct"])
        else:
            size_pct = float(cand.get("clipped_size_pct") or cand.get("size_pct_equity") or 0.05)

        sizing = size_from_wallet(equity, cash, size_pct, settings.max_position_pct)
        size_pct = sizing["size_pct"]
        detail = levels(action=action, entry=price, stop_loss_pct=sl, take_profit_pct=tp, slippage_pct=slip)

        decision = {
            "action": action,
            "confidence": max(float(cand.get("confidence") or 0), settings.min_confidence),
            "size_pct_equity": size_pct,
            "symbol": sym,
        }
        # User-approved overrides: treat confidence as OK if they explicitly selected
        decision["confidence"] = max(decision["confidence"], settings.min_confidence)
        verdict = validate_decision(
            decision,
            equity=equity,
            cash=cash,
            open_positions=open_count,
            daily_pnl_pct=daily_pnl,
            already_holding=sym in holding,
        )
        if not verdict.ok:
            results.append({"candidate": cand, "status": "skipped", "reason": verdict.reason})
            continue

        from app.execute_path import run_buy, run_close

        meta = {
            "stop_loss_pct": sl,
            "take_profit_pct": tp,
            "slippage_pct": slip,
            "stop_loss_price": detail["stop_loss_price"],
            "take_profit_price": detail["take_profit_price"],
            "amount_usdt": sizing["amount_usdt"],
            "risk_reward": detail["risk_reward"],
            "source": proposal.get("source"),
            "proposal_id": proposal_id,
            "approved_by": "user",
            "user_override": bool(ov),
            **plan_slice(cand),
        }
        if action == "close":
            fill = run_close(
                symbol=sym,
                price=detail["entry_price_est"],
                confidence=float(cand.get("confidence") or 0),
                strategy=cand.get("strategy") or "grok_discretionary",
                rationale=cand.get("rationale") or "",
                meta=meta,
            )
        else:
            fill = run_buy(
                symbol=sym,
                size_pct=verdict.clipped_size_pct,
                price=detail["entry_price_est"],
                confidence=float(cand.get("confidence") or 0),
                strategy=cand.get("strategy") or "grok_discretionary",
                rationale=cand.get("rationale") or "",
                meta=meta,
            )
        if fill.get("status") == "filled":
            portfolio = broker.get_portfolio()
            open_count = len(portfolio["positions"])
            holding = {p["symbol"] for p in portfolio["positions"]}
            equity = float(portfolio["equity"])
            cash = float(portfolio["cash"])
        results.append(
            {
                "candidate": cand,
                "fill": fill,
                "ticket": {**detail, "amount_usdt": sizing["amount_usdt"], "size_pct": size_pct},
                "risk": verdict.reason,
                "status": fill.get("status"),
            }
        )

    portfolio = broker.mark_to_market(prices)
    now = utcnow()
    summary = {
        "proposal_id": proposal_id,
        "created_at": now,
        "status": "executed",
        "selected_ids": list(selected_set),
        "results": results,
        "portfolio": portfolio,
        "regime": proposal.get("regime"),
        "source": proposal.get("source"),
    }

    # Update stored proposal
    proposal["status"] = "executed"
    proposal["execution"] = summary
    with get_db() as conn:
        _ensure_proposals_table(conn)
        conn.execute(
            "UPDATE proposals SET status = 'executed', body_json = ? WHERE id = ?",
            (dumps(proposal), proposal_id),
        )
        filled_n = sum(1 for r in results if r.get("fill", {}).get("status") == "filled")
        conn.execute(
            "INSERT INTO cycle_logs (created_at, status, message, decisions_json) VALUES (?, ?, ?, ?)",
            (
                now,
                "executed",
                f"Proposal {proposal_id}: {filled_n} bets started by user",
                dumps(summary),
            ),
        )

    return summary


def run_trading_cycle(auto_execute: bool = False) -> dict[str, Any]:
    """
    Default: propose only (manual approval).
    auto_execute=True keeps old behaviour for tests/scripts.
    """
    proposal = propose_cycle()
    if not auto_execute:
        return proposal

    selected = [c["id"] for c in proposal.get("candidates") or [] if c.get("selected_default")]
    if not selected:
        # nothing auto-selected — return proposal
        return proposal
    return execute_selected(proposal["id"], selected)
