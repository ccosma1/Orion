"""
Offline customer-bot trial: connect demo wallet, scan arb, get ideas, approve one, report feedback.
Run: python -m app.trial_customer
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.customer_bot import run_customer_review
from app.cycle import execute_selected
from app.db import init_db
from app.ideas import build_money_ideas
from app.wallet import connect_wallet, dashboard_summary, disconnect_wallet


def run_trial() -> dict:
    init_db()
    disconnect_wallet()
    wallet = connect_wallet(provider="demo", label="Alex Demo", starting_balance=10_000)
    ideas = build_money_ideas()
    selectable = [c for c in ideas.get("candidates") or [] if c.get("selectable")]
    executed = None
    if selectable:
        # customer picks first trade idea, skips arb by default unless only arb
        pick = next((c for c in selectable if c.get("kind") == "trade"), selectable[0])
        executed = execute_selected(ideas["id"], [pick["id"]])
    dash = dashboard_summary()
    feedback = run_customer_review(use_grok=False)
    result = {
        "wallet": {"provider": wallet.get("provider"), "balance": wallet.get("balance_usdt")},
        "ideas": {
            "id": ideas.get("id"),
            "n_candidates": len(ideas.get("candidates") or []),
            "n_selectable": len(selectable),
            "arb_count": len((ideas.get("arb") or {}).get("opportunities") or []),
        },
        "executed": bool(executed),
        "dashboard_active": dash.get("active_count"),
        "dashboard_trades": dash.get("stats", {}).get("total_trades"),
        "feedback_score": feedback.get("ux_score"),
        "must_fix": feedback.get("must_fix"),
        "narrative": feedback.get("narrative"),
    }
    out = ROOT / "CUSTOMER_TRIAL_REPORT.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(json.dumps(result, indent=2))
    return result


if __name__ == "__main__":
    run_trial()
