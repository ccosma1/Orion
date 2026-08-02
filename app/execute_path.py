"""Shared execute path: paper ledger + CEX live + xPortal guided live."""

from __future__ import annotations

from typing import Any

from app.alerts import add_alert
from app.broker import LiveBroker, PaperBroker
from app.live_orders import mark_ledger_failed, mark_ledger_synced, record_live_order
from app.notify import notify
from app.safety import assert_live_allowed, audit, clip_live_notional
from app.wallet import get_wallet, is_live_session


def run_buy(
    *,
    symbol: str,
    size_pct: float,
    price: float,
    confidence: float,
    strategy: str,
    rationale: str,
    meta: dict[str, Any] | None = None,
    force_paper: bool = False,
) -> dict[str, Any]:
    paper = PaperBroker()
    port = paper.get_portfolio()
    equity = float(port["equity"])
    size_pct = max(0.0, float(size_pct))
    notional = equity * size_pct
    meta = {**(meta or {}), "symbol": symbol}

    live_result = None
    mode = "paper"
    want_live = is_live_session() and not force_paper
    journal_id: int | None = None

    if want_live:
        w = assert_live_allowed("buy")
        notional = clip_live_notional(notional)
        if equity > 0:
            size_pct = min(size_pct, notional / equity)

        # ---- xPortal guided LIVE (user signs in xPortal / xExchange) ----
        if w.get("provider") == "xportal":
            from app.xportal_live import create_trade_intent

            intent = create_trade_intent(
                symbol=symbol,
                side="buy",
                amount_quote=notional,
                meta={"strategy": strategy, "rationale": rationale, "price": price},
            )
            mode = "xportal_guided"
            live_result = intent
            meta = {
                **meta,
                "xportal_intent_id": intent.get("id"),
                "swap_url": intent.get("swap_url"),
                "live_notional": notional,
            }
            audit("xportal_guided_buy", "info", f"{symbol} ${notional}", intent)
            fill = paper.execute(
                symbol=symbol,
                action="buy",
                size_pct=size_pct,
                price=price,
                confidence=confidence,
                strategy=strategy,
                rationale=rationale + " [xPortal guided — sign in xPortal/xExchange]",
                meta={**meta, "mode": mode},
            )
            fill["mode"] = mode
            fill["live"] = live_result
            fill["swap_url"] = intent.get("swap_url")
            fill["instructions"] = intent.get("instructions")
            return fill

        # ---- CEX LIVE ----
        try:
            live = LiveBroker(w["provider"])
            live_result = live.market_buy_notional(symbol, notional)
            mode = "live"
            try:
                price = float(live_result.get("price") or price)
            except (TypeError, ValueError):
                pass
            order = live_result.get("order") or {}
            order_id = order.get("id") or order.get("orderId") or order.get("clientOrderId")
            # Journal BEFORE local ledger so a failed write is still recoverable
            journal_id = record_live_order(
                provider=str(w["provider"]),
                symbol=symbol,
                side="buy",
                notional=notional,
                order_id=str(order_id) if order_id is not None else None,
                status="exchange_filled",
                meta={"raw": {k: order.get(k) for k in ("id", "orderId", "status", "symbol") if k in order}},
            )
            meta = {
                **meta,
                "live_order": order,
                "live_order_id": order_id,
                "live_journal_id": journal_id,
                "live_amount": live_result.get("amount"),
                "live_notional": notional,
            }
            audit(
                "live_buy_ok",
                "info",
                f"{symbol} notional={notional}",
                {"order_id": order_id, "provider": w["provider"], "journal_id": journal_id},
            )
            add_alert("success", f"LIVE buy {symbol}", f"${notional:.2f} · order {order_id}")
            notify(f"Orion LIVE buy {symbol}", f"${notional:.2f} · order {order_id}", level="success")
        except Exception as exc:
            audit("live_buy_fail", "error", str(exc), {"symbol": symbol, "notional": notional})
            add_alert("warn", f"LIVE buy failed {symbol}", str(exc))
            notify(f"Orion LIVE buy failed", f"{symbol}: {exc}", level="error")
            raise RuntimeError(f"LIVE buy failed (no paper fill applied): {exc}") from exc

    try:
        fill = paper.execute(
            symbol=symbol,
            action="buy",
            size_pct=size_pct,
            price=price,
            confidence=confidence,
            strategy=strategy,
            rationale=rationale,
            meta={**meta, "mode": mode},
        )
    except Exception as exc:
        if journal_id is not None:
            mark_ledger_failed(journal_id, str(exc))
            audit("live_paper_divergence", "error", str(exc), meta)
            add_alert("warn", "LIVE filled but local ledger error", f"{symbol}: {exc} — check exchange!")
            notify("Orion ledger gap", f"LIVE {symbol} on exchange; local write failed", level="error")
        raise

    if fill.get("status") != "filled" and mode == "live":
        reason = str(fill.get("reason") or "not filled")
        if journal_id is not None:
            mark_ledger_failed(journal_id, reason)
        audit(
            "live_paper_divergence",
            "error",
            f"Exchange filled but paper rejected: {reason}",
            meta,
        )
        add_alert(
            "warn",
            "LIVE filled but local ledger rejected",
            f"{symbol}: {reason} — check exchange!",
        )
        notify("Orion ledger gap", f"{symbol}: {reason}", level="error")
    elif journal_id is not None and fill.get("status") == "filled":
        mark_ledger_synced(journal_id, extra_meta={"fill_status": "filled"})

    fill["mode"] = mode
    fill["live"] = live_result
    if journal_id is not None:
        fill["live_journal_id"] = journal_id
    return fill


def run_close(
    *,
    symbol: str,
    price: float,
    confidence: float,
    strategy: str,
    rationale: str,
    meta: dict[str, Any] | None = None,
    force_paper: bool = False,
) -> dict[str, Any]:
    paper = PaperBroker()
    port = paper.get_portfolio()
    pos = next((p for p in port["positions"] if p["symbol"] == symbol), None)
    live_result = None
    mode = "paper"
    want_live = is_live_session() and not force_paper
    journal_id: int | None = None
    meta = dict(meta or {})

    if want_live and pos:
        w = assert_live_allowed("close")
        if w.get("provider") == "xportal":
            from app.xportal_live import create_trade_intent

            notional = float(pos["qty"]) * float(price or pos["entry_price"])
            intent = create_trade_intent(
                symbol=symbol,
                side="sell",
                amount_quote=notional,
                meta={"close": True},
            )
            mode = "xportal_guided"
            live_result = intent
            meta = {**meta, "xportal_intent_id": intent.get("id"), "swap_url": intent.get("swap_url")}
        else:
            try:
                live = LiveBroker(w["provider"])
                live_result = live.market_sell_all_base(symbol, float(pos["qty"]))
                mode = "live"
                order = (live_result or {}).get("order") or {}
                order_id = order.get("id") or order.get("orderId")
                journal_id = record_live_order(
                    provider=str(w["provider"]),
                    symbol=symbol,
                    side="sell",
                    notional=float(pos["qty"]) * float(price or pos["entry_price"]),
                    order_id=str(order_id) if order_id is not None else None,
                    meta={"close": True},
                )
                meta = {**meta, "live_order": order, "live_order_id": order_id, "live_journal_id": journal_id}
                audit("live_sell_ok", "info", f"{symbol}", {"order_id": order_id, "journal_id": journal_id})
                add_alert("success", f"LIVE sell {symbol}", f"order {order_id}")
                notify(f"Orion LIVE sell {symbol}", f"order {order_id}", level="success")
            except Exception as exc:
                audit("live_sell_fail", "error", str(exc), {"symbol": symbol})
                add_alert("warn", f"LIVE sell failed {symbol}", str(exc))
                notify(f"Orion LIVE sell failed", f"{symbol}: {exc}", level="error")
                raise RuntimeError(
                    f"LIVE sell failed (position still open on exchange): {exc}"
                ) from exc

    try:
        fill = paper.execute(
            symbol=symbol,
            action="close",
            size_pct=0,
            price=price,
            confidence=confidence,
            strategy=strategy,
            rationale=rationale,
            meta={**meta, "mode": mode},
        )
    except Exception as exc:
        if journal_id is not None:
            mark_ledger_failed(journal_id, str(exc))
        raise

    if journal_id is not None and fill.get("status") == "filled":
        mark_ledger_synced(journal_id)
    elif journal_id is not None:
        mark_ledger_failed(journal_id, str(fill.get("reason") or "not filled"))

    fill["mode"] = mode
    fill["live"] = live_result
    if isinstance(live_result, dict) and live_result.get("swap_url"):
        fill["swap_url"] = live_result.get("swap_url")
        fill["instructions"] = live_result.get("instructions")
    return fill
