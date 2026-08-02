"""Research engine: score simple trading methods for the current market regime."""

from __future__ import annotations

from typing import Any

from app.db import dumps, get_db, utcnow
from app.market import market_regime


METHODS = {
    "momentum_trend": {
        "name": "Momentum / trend",
        "description": "Trade liquid pairs with short-term trend; use stops; best in directional markets.",
        "pros": ["Simple rules", "Works in strong trends", "Easy risk controls"],
        "cons": ["Whipsaws in ranges", "Needs discipline on stops"],
        "complexity": "low",
        "mvp_ready": True,
    },
    "mean_reversion": {
        "name": "Mean reversion",
        "description": "Fade RSI/BB extremes when market is ranging.",
        "pros": ["Good in sideways markets", "Defined entries"],
        "cons": ["Dangerous in trends", "Can catch falling knives"],
        "complexity": "low",
        "mvp_ready": True,
    },
    "grid_dca": {
        "name": "Grid / DCA ladder",
        "description": "Scale in/out around fair value; harvest volatility.",
        "pros": ["Hands-off in ranges", "Smooths entries"],
        "cons": ["Bleeds in strong one-way moves", "Capital intensive"],
        "complexity": "medium",
        "mvp_ready": True,
    },
    "arbitrage_scan": {
        "name": "Cross-exchange arbitrage",
        "description": "Buy low on venue A, sell high on venue B when gap > fees + transfer risk.",
        "pros": ["Market-neutral in theory", "Less directional risk"],
        "cons": ["Latency", "Fees/withdrawals", "Inventory on both venues", "Not simple for MVP live"],
        "complexity": "high",
        "mvp_ready": False,
    },
    "grok_discretionary": {
        "name": "Grok discretionary",
        "description": "LLM synthesizes regime + indicators into sized bets under hard risk caps.",
        "pros": ["Adaptive narrative", "Explains rationale", "Fast iteration"],
        "cons": ["Model can be wrong", "Needs strict risk engine"],
        "complexity": "medium",
        "mvp_ready": True,
    },
}


def score_methods(tickers: list[dict[str, Any]]) -> dict[str, Any]:
    regime = market_regime(tickers)
    scores: dict[str, float] = {
        "momentum_trend": 0.5,
        "mean_reversion": 0.5,
        "grid_dca": 0.45,
        "arbitrage_scan": 0.25,
        "grok_discretionary": 0.55,
    }

    if regime == "bull_momentum" or regime == "bear_momentum":
        scores["momentum_trend"] = 0.85
        scores["mean_reversion"] = 0.35
        scores["grid_dca"] = 0.40
        scores["grok_discretionary"] = 0.75
    elif regime == "range":
        scores["momentum_trend"] = 0.35
        scores["mean_reversion"] = 0.80
        scores["grid_dca"] = 0.78
        scores["grok_discretionary"] = 0.65
    else:
        scores["momentum_trend"] = 0.55
        scores["mean_reversion"] = 0.55
        scores["grid_dca"] = 0.55
        scores["grok_discretionary"] = 0.70

    # Liquidity / volatility hints
    avg_abs = sum(abs(t.get("change_24h_pct", 0)) for t in tickers) / max(len(tickers), 1)
    if avg_abs > 4:
        scores["momentum_trend"] = min(1.0, scores["momentum_trend"] + 0.05)
        scores["grid_dca"] = min(1.0, scores["grid_dca"] + 0.05)

    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    best = ranked[0][0]

    summary_lines = [
        f"Market regime detected: **{regime}**.",
        f"Top method for this regime: **{METHODS[best]['name']}** (score {scores[best]:.2f}).",
        "MVP recommendation: run Grok discretionary *on top of* the top rule-based method, "
        "with paper trading and hard daily loss limits.",
        "Cross-exchange arbitrage is researched but deferred for live execution (inventory + latency).",
    ]

    result = {
        "created_at": utcnow(),
        "regime": regime,
        "scores": scores,
        "ranked": [{"id": k, "score": v, **METHODS[k]} for k, v in ranked],
        "summary": " ".join(summary_lines),
        "methods_catalog": METHODS,
        "recommendation": {
            "primary": best,
            "secondary": ranked[1][0] if len(ranked) > 1 else best,
            "execution_mode": "paper",
            "why": METHODS[best]["description"],
        },
    }
    return result


def persist_research(result: dict[str, Any]) -> int:
    with get_db() as conn:
        cur = conn.execute(
            """
            INSERT INTO research_runs (created_at, regime, summary, scores_json, raw_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                result["created_at"],
                result["regime"],
                result["summary"],
                dumps(result["scores"]),
                dumps(result),
            ),
        )
        # Update strategy catalog scores
        for name, score in result["scores"].items():
            conn.execute(
                "UPDATE strategies SET score = ?, last_used_at = ? WHERE name = ?",
                (score, result["created_at"], name),
            )
        return int(cur.lastrowid)


def run_research(tickers: list[dict[str, Any]]) -> dict[str, Any]:
    result = score_methods(tickers)
    result["id"] = persist_research(result)
    return result
