"""Daily performance reports + optional Grok narrative."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.ai_strategy import call_grok
from app.config import get_settings
from app.db import dumps, get_db, loads, row_to_dict, rows_to_list, utcnow


def _today() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def collect_metrics(report_date: str | None = None) -> dict[str, Any]:
    day = report_date or _today()
    with get_db() as conn:
        port = row_to_dict(conn.execute("SELECT * FROM portfolio WHERE id = 1").fetchone())
        bets = rows_to_list(
            conn.execute(
                "SELECT * FROM bets WHERE created_at LIKE ? ORDER BY id DESC",
                (f"{day}%",),
            ).fetchall()
        )
        all_bets = rows_to_list(conn.execute("SELECT * FROM bets ORDER BY id DESC LIMIT 200").fetchall())
        strategies = rows_to_list(
            conn.execute("SELECT * FROM strategies ORDER BY total_pnl DESC").fetchall()
        )
        snapshots = rows_to_list(
            conn.execute(
                "SELECT * FROM equity_snapshots WHERE created_at LIKE ? ORDER BY id",
                (f"{day}%",),
            ).fetchall()
        )
        positions = rows_to_list(conn.execute("SELECT * FROM positions").fetchall())
        research = row_to_dict(
            conn.execute("SELECT * FROM research_runs ORDER BY id DESC LIMIT 1").fetchone()
        )

    starting = get_settings().starting_equity
    equity = float(port["equity"]) if port else starting
    total_return_pct = ((equity / starting) - 1) * 100 if starting else 0
    day_pnls = [float(b.get("pnl") or 0) for b in bets]
    day_pnl = sum(day_pnls)
    wins = sum(1 for b in bets if (b.get("pnl") or 0) > 0)
    losses = sum(1 for b in bets if (b.get("pnl") or 0) < 0)
    filled = [b for b in bets if b.get("status") == "filled"]

    best_s = strategies[0]["name"] if strategies else None
    worst_s = strategies[-1]["name"] if strategies else None
    # Prefer by total_pnl extremes that were used
    used = [s for s in strategies if (s.get("wins") or 0) + (s.get("losses") or 0) > 0]
    if used:
        used_sorted = sorted(used, key=lambda s: float(s.get("total_pnl") or 0), reverse=True)
        best_s = used_sorted[0]["name"]
        worst_s = used_sorted[-1]["name"]

    return {
        "report_date": day,
        "equity": equity,
        "cash": float(port["cash"]) if port else 0,
        "starting_equity": starting,
        "total_return_pct": round(total_return_pct, 3),
        "day_pnl": round(day_pnl, 4),
        "day_bets": len(filled),
        "day_wins": wins,
        "day_losses": losses,
        "open_positions": len(positions),
        "positions": positions,
        "strategies": strategies,
        "best_strategy": best_s,
        "worst_strategy": worst_s,
        "bets_today": bets,
        "recent_bets": all_bets[:20],
        "equity_snapshots_today": snapshots,
        "latest_research": research,
        "mode": port["mode"] if port else "paper",
    }


def _narrative_rule_based(m: dict[str, Any]) -> str:
    lines = [
        f"# Daily Report — {m['report_date']}",
        "",
        f"**Mode:** {m['mode']}  ",
        f"**Equity:** ${m['equity']:,.2f} (start ${m['starting_equity']:,.2f}, return {m['total_return_pct']:.2f}%)  ",
        f"**Day P&L:** ${m['day_pnl']:,.2f}  ",
        f"**Bets today:** {m['day_bets']} (wins {m['day_wins']} / losses {m['day_losses']})  ",
        f"**Open positions:** {m['open_positions']}  ",
        f"**Best strategy:** {m['best_strategy'] or 'n/a'}  ",
        f"**Weakest strategy:** {m['worst_strategy'] or 'n/a'}  ",
        "",
        "## Summary",
        "",
    ]
    if m["day_bets"] == 0:
        lines.append("No filled bets today. Consider running a research + trading cycle.")
    elif m["day_pnl"] >= 0:
        lines.append(
            f"Net positive day. Keep position sizes capped and respect the daily loss limit."
        )
    else:
        lines.append(
            "Net negative day. Risk engine and daily loss kill-switch are more important than chase recovery."
        )
    lines += ["", "## Strategy leaderboard", ""]
    for s in m["strategies"]:
        lines.append(
            f"- **{s['name']}**: score={s.get('score')}, pnl={float(s.get('total_pnl') or 0):.2f}, "
            f"W/L={s.get('wins')}/{s.get('losses')}"
        )
    lines += ["", "## Open positions", ""]
    if not m["positions"]:
        lines.append("_None_")
    else:
        for p in m["positions"]:
            lines.append(
                f"- {p['symbol']} {p['side']} qty={p['qty']:.6f} entry={p['entry_price']} strategy={p.get('strategy')}"
            )
    lines += [
        "",
        "## Notes",
        "",
        "- Never store exchange passwords — API keys with trading only.",
        "- Live mode is opt-in; paper is the default learning loop.",
        "",
    ]
    return "\n".join(lines)


def generate_daily_report(report_date: str | None = None, use_grok: bool = True) -> dict[str, Any]:
    metrics = collect_metrics(report_date)
    body = _narrative_rule_based(metrics)
    title = f"Daily report {metrics['report_date']}"

    if use_grok and get_settings().has_xai:
        try:
            from openai import OpenAI

            settings = get_settings()
            client = OpenAI(api_key=settings.xai_api_key, base_url=settings.xai_base_url)
            prompt = (
                "Write a concise crypto trading desk daily report in markdown. "
                "Be honest about risk. Use these metrics JSON:\n"
                + dumps({k: v for k, v in metrics.items() if k not in ("bets_today", "recent_bets", "positions")})
            )
            resp = client.responses.create(
                model=settings.xai_model,
                input=prompt,
            )
            text = getattr(resp, "output_text", None) or ""
            if text.strip():
                body = text.strip()
                title = f"Grok daily report {metrics['report_date']}"
        except Exception:
            pass

    now = utcnow()
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO daily_reports (report_date, created_at, title, body_md, metrics_json, best_strategy, worst_strategy)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(report_date) DO UPDATE SET
              created_at=excluded.created_at,
              title=excluded.title,
              body_md=excluded.body_md,
              metrics_json=excluded.metrics_json,
              best_strategy=excluded.best_strategy,
              worst_strategy=excluded.worst_strategy
            """,
            (
                metrics["report_date"],
                now,
                title,
                body,
                dumps(metrics),
                metrics.get("best_strategy"),
                metrics.get("worst_strategy"),
            ),
        )
        row = row_to_dict(
            conn.execute(
                "SELECT * FROM daily_reports WHERE report_date = ?",
                (metrics["report_date"],),
            ).fetchone()
        )
    return row or {"report_date": metrics["report_date"], "body_md": body, "title": title}


def list_reports(limit: int = 30) -> list[dict[str, Any]]:
    with get_db() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT id, report_date, created_at, title, best_strategy, worst_strategy FROM daily_reports ORDER BY report_date DESC LIMIT ?",
                (limit,),
            ).fetchall()
        )


def get_report(report_date: str) -> dict[str, Any] | None:
    with get_db() as conn:
        row = row_to_dict(
            conn.execute("SELECT * FROM daily_reports WHERE report_date = ?", (report_date,)).fetchone()
        )
    if row:
        row["metrics"] = loads(row.get("metrics_json"), {})
    return row
