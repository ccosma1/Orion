"""User-built manual bets with full control: amount, SL, TP, slippage."""

from __future__ import annotations

from typing import Any

from app.broker import PaperBroker
from app.config import get_settings
from app.execute_path import run_buy, run_close
from app.market import enrich_with_indicators, fetch_tickers
from app.risk import validate_decision
from app.timeframe_plan import attach_timeframe_plan, plan_slice
from app.trade_card import levels, size_from_wallet
from app.wallet import require_wallet, symbol_list_for_quote


def place_manual_trade(
    *,
    symbol: str,
    action: str,
    amount_usdt: float,
    stop_loss_pct: float = 0.02,
    take_profit_pct: float = 0.04,
    slippage_pct: float = 0.001,
    rationale: str = "Manual bet",
    force_paper: bool = False,
) -> dict[str, Any]:
    require_wallet()
    settings = get_settings()
    action = (action or "buy").lower()
    symbol = symbol.strip().upper()
    if "/" not in symbol:
        symbol = f"{symbol}/USDT"

    amount_usdt = float(amount_usdt)
    if amount_usdt <= 0 and action != "close":
        raise ValueError("Amount must be > 0")

    broker = PaperBroker()
    syms = list(dict.fromkeys(symbol_list_for_quote() + [symbol]))
    tickers = enrich_with_indicators(fetch_tickers(syms))
    prices = {t["symbol"]: t["price"] for t in tickers}
    if symbol not in prices and action != "close":
        raise ValueError(f"No price for {symbol}")

    broker.mark_to_market(prices)
    portfolio = broker.get_portfolio()
    equity = float(portfolio["equity"])
    cash = float(portfolio["cash"])
    holding = {p["symbol"] for p in portfolio["positions"]}
    price = float(prices.get(symbol) or 0)

    if action == "close":
        size_pct = 0.0
    else:
        if equity <= 0:
            raise ValueError("Wallet equity is zero")
        size_pct = min(amount_usdt / equity, settings.max_position_pct)
        sizing = size_from_wallet(equity, cash, size_pct, settings.max_position_pct)
        size_pct = sizing["size_pct"]
        amount_usdt = sizing["amount_usdt"]

    decision = {
        "action": action,
        "confidence": 1.0,
        "size_pct_equity": size_pct,
        "symbol": symbol,
    }
    verdict = validate_decision(
        decision,
        equity=equity,
        cash=cash,
        open_positions=len(portfolio["positions"]),
        daily_pnl_pct=0.0,
        already_holding=symbol in holding,
    )
    if not verdict.ok and action != "close":
        if not verdict.reason.startswith("confidence"):
            raise ValueError(verdict.reason)
    if action == "close" and symbol not in holding:
        raise ValueError("No open position to close for this symbol")

    detail = levels(
        action=action,
        entry=price or 1.0,
        stop_loss_pct=stop_loss_pct,
        take_profit_pct=take_profit_pct,
        slippage_pct=slippage_pct,
    )
    fill_price = detail["entry_price_est"] if action != "close" else price
    plan = attach_timeframe_plan(
        {
            "symbol": symbol,
            "action": action,
            "strategy": "manual",
            "stop_loss_pct": stop_loss_pct,
            "take_profit_pct": take_profit_pct,
        }
    )
    meta = {
        "stop_loss_pct": stop_loss_pct,
        "take_profit_pct": take_profit_pct,
        "slippage_pct": slippage_pct,
        "stop_loss_price": detail["stop_loss_price"],
        "take_profit_price": detail["take_profit_price"],
        "amount_usdt": amount_usdt,
        "manual": True,
        "force_paper": force_paper,
        "risk_reward": detail["risk_reward"],
        **plan_slice(plan),
    }
    if action == "close":
        fill = run_close(
            symbol=symbol,
            price=fill_price,
            confidence=1.0,
            strategy="manual",
            rationale=rationale or "Manual bet",
            meta=meta,
            force_paper=force_paper,
        )
    else:
        fill = run_buy(
            symbol=symbol,
            size_pct=verdict.clipped_size_pct if verdict.ok else size_pct,
            price=fill_price,
            confidence=1.0,
            strategy="manual",
            rationale=rationale or "Manual bet",
            meta=meta,
            force_paper=force_paper,
        )
    if fill.get("status") != "filled":
        raise ValueError(fill.get("reason") or "Order rejected")

    portfolio = broker.mark_to_market(prices)
    return {
        "ok": True,
        "fill": fill,
        "mode": fill.get("mode"),
        "trade_ticket": {
            "symbol": symbol,
            "action": action,
            "amount_usdt": amount_usdt,
            **detail,
            "trade_summary": (
                f"MANUAL {action.upper()} {amount_usdt} USDT {symbol} @ {detail['entry_price_est']} | "
                f"SL {detail['stop_loss_price']} | TP {detail['take_profit_price']} | "
                f"slip {slippage_pct*100:.2f}% | mode={fill.get('mode')}"
            ),
        },
        "portfolio": portfolio,
    }
