"""Grok (SpaceXAI) strategy client — proposes sized trades under a strict JSON schema."""

from __future__ import annotations

import json
import re
from typing import Any

from app.config import get_settings


DECISION_SCHEMA = {
    "decisions": [
        {
            "symbol": "BTC/USDT",
            "action": "buy|sell|hold|close",
            "confidence": 0.0,
            "size_pct_equity": 0.0,
            "strategy": "momentum_trend|mean_reversion|grid_dca|grok_discretionary",
            "rationale": "short reason",
            "stop_loss_pct": 0.02,
            "take_profit_pct": 0.04,
        }
    ],
    "market_view": "one paragraph",
    "preferred_method": "momentum_trend",
}


SYSTEM_PROMPT = """You are a cautious crypto trading strategist for an automated desk.
You MUST maximize long-term survival first, edge second.
Rules:
- Prefer liquid majors (BTC, ETH, SOL, etc.).
- Never risk more than the provided max position size.
- If uncertain, HOLD.
- Prefer fewer high-quality bets over many weak ones.
- Paper or live — same discipline.
- Output ONLY valid JSON matching the schema. No markdown fences.
"""


def _rule_based_fallback(
    tickers: list[dict[str, Any]],
    research: dict[str, Any],
    portfolio: dict[str, Any],
) -> dict[str, Any]:
    """Deterministic decisions when XAI_API_KEY is missing or Grok fails."""
    primary = research.get("recommendation", {}).get("primary", "momentum_trend")
    regime = research.get("regime", "mixed")
    decisions = []

    for t in tickers[:3]:
        rsi = t.get("rsi_14", 50)
        trend = t.get("trend", "flat")
        change = t.get("change_24h_pct", 0)
        action = "hold"
        confidence = 0.5
        strategy = primary
        rationale = "No clear edge"

        if primary == "momentum_trend" or regime in ("bull_momentum", "bear_momentum"):
            if trend == "up" and change > 1 and rsi < 70:
                action, confidence = "buy", 0.62
                strategy = "momentum_trend"
                rationale = f"Uptrend + positive 24h ({change:.1f}%), RSI {rsi:.0f}"
            elif trend == "down" and change < -1 and rsi > 30:
                action, confidence = "sell", 0.58
                strategy = "momentum_trend"
                rationale = f"Downtrend + negative 24h ({change:.1f}%), RSI {rsi:.0f}"
        if primary == "mean_reversion" or (regime == "range" and action == "hold"):
            if rsi <= 30:
                action, confidence = "buy", 0.64
                strategy = "mean_reversion"
                rationale = f"RSI oversold ({rsi:.0f}) in range-like conditions"
            elif rsi >= 70:
                action, confidence = "sell", 0.64
                strategy = "mean_reversion"
                rationale = f"RSI overbought ({rsi:.0f}) in range-like conditions"

        # If we already hold this symbol and signal reverses, prefer close
        open_syms = {p["symbol"]: p for p in portfolio.get("positions", [])}
        if t["symbol"] in open_syms and action in ("sell", "buy"):
            pos = open_syms[t["symbol"]]
            if pos["side"] == "long" and action == "sell":
                action = "close"
                rationale = "Exit long on opposing signal — " + rationale
            elif pos["side"] == "short" and action == "buy":
                action = "close"
                rationale = "Exit short on opposing signal — " + rationale

        decisions.append(
            {
                "symbol": t["symbol"],
                "action": action,
                "confidence": confidence,
                "size_pct_equity": 0.05 if action in ("buy", "sell") else 0.0,
                "strategy": strategy,
                "rationale": rationale,
                "stop_loss_pct": 0.02,
                "take_profit_pct": 0.04,
                "price": t["price"],
            }
        )

    # Keep only non-hold for execution interest, but return all for audit
    return {
        "decisions": decisions,
        "market_view": f"Rule-based fallback. Regime={regime}, primary={primary}. "
        "Set XAI_API_KEY for full Grok strategy synthesis.",
        "preferred_method": primary,
        "source": "rule_based_fallback",
    }


def _extract_json(text: str) -> dict[str, Any]:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{[\s\S]*\}", text)
        if m:
            return json.loads(m.group(0))
        raise


def call_grok(payload: dict[str, Any]) -> dict[str, Any]:
    settings = get_settings()
    if not settings.has_xai:
        return _rule_based_fallback(
            payload["tickers"], payload["research"], payload["portfolio"]
        )

    from openai import OpenAI

    client = OpenAI(api_key=settings.xai_api_key, base_url=settings.xai_base_url)
    user = {
        "task": "Propose 0-3 trades for the next cycle.",
        "risk_limits": {
            "max_position_pct": settings.max_position_pct,
            "max_open_positions": settings.max_open_positions,
            "min_confidence": settings.min_confidence,
            "daily_loss_limit_pct": settings.daily_loss_limit_pct,
        },
        "portfolio": payload["portfolio"],
        "research": {
            "regime": payload["research"].get("regime"),
            "scores": payload["research"].get("scores"),
            "recommendation": payload["research"].get("recommendation"),
            "summary": payload["research"].get("summary"),
        },
        "market": payload["tickers"],
        "output_schema": DECISION_SCHEMA,
    }
    try:
        resp = client.responses.create(
            model=settings.xai_model,
            input=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": json.dumps(user)},
            ],
        )
        text = getattr(resp, "output_text", None) or ""
        if not text and getattr(resp, "output", None):
            # Fallback parse for responses API shape
            parts = []
            for item in resp.output:
                for c in getattr(item, "content", []) or []:
                    if getattr(c, "text", None):
                        parts.append(c.text)
            text = "".join(parts)
        data = _extract_json(text)
        data["source"] = "grok"
        # Attach live prices for executor
        price_map = {t["symbol"]: t["price"] for t in payload["tickers"]}
        for d in data.get("decisions", []):
            d.setdefault("price", price_map.get(d.get("symbol")))
        return data
    except Exception as exc:
        fb = _rule_based_fallback(
            payload["tickers"], payload["research"], payload["portfolio"]
        )
        fb["grok_error"] = str(exc)
        return fb


def propose_strategy(
    tickers: list[dict[str, Any]],
    research: dict[str, Any],
    portfolio: dict[str, Any],
) -> dict[str, Any]:
    return call_grok(
        {"tickers": tickers, "research": research, "portfolio": portfolio}
    )
