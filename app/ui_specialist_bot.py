"""
UI specialist bot — reviews the product UI against modern trading/fintech apps
and produces a redesign brief for the writing/implementer bots.

Run: python -m app.ui_specialist_bot
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from app.db import utcnow

ROOT = Path(__file__).resolve().parent.parent


# Reference UX patterns (static competitive knowledge)
REFERENCES = {
    "Coinbase": ["Huge balance hero", "Few primary CTAs", "Progressive disclosure", "Soft cards"],
    "Revolut": ["Clean density", "Segmented modes", "Strong typography hierarchy"],
    "Binance Lite": ["Hide pro tools", "One buy button path", "Status chips not walls of text"],
    "3Commas": ["Bot cards", "Risk fields grouped", "Clear paper vs live"],
    "Apple/Fintech": ["8pt spacing", "Limited accent colors", "Empty states with CTA"],
}


def analyze_current_ui() -> dict[str, Any]:
    html = (ROOT / "app" / "static" / "index.html").read_text(encoding="utf-8", errors="replace")
    css = (ROOT / "app" / "static" / "style.css").read_text(encoding="utf-8", errors="replace")
    js = (ROOT / "app" / "static" / "app.js").read_text(encoding="utf-8", errors="replace")

    issues = []
    score = 6.0

    # Heuristics
    if html.count("<section") > 8:
        issues.append(
            {
                "severity": "major",
                "area": "layout",
                "title": "Too many stacked sections",
                "detail": f"Found many sections; feels like a control panel not a product.",
                "proposal": "Hero + 2 columns + one More drawer. Hide advanced by default.",
            }
        )
        score -= 0.8
    if "font-family" in css and "Segoe UI" in css and "Inter" not in css:
        issues.append(
            {
                "severity": "minor",
                "area": "typography",
                "title": "Default system font only",
                "detail": "Looks basic vs modern fintech (Inter/SF).",
                "proposal": "Use Inter via Google Fonts + tighter type scale.",
            }
        )
        score -= 0.3
    if html.count("class=\"btn") > 15 or html.count("btn ") > 20:
        issues.append(
            {
                "severity": "major",
                "area": "actions",
                "title": "Button overload",
                "detail": "Too many equal-weight buttons compete for attention.",
                "proposal": "1 primary, 1 secondary, rest in overflow/More.",
            }
        )
        score -= 0.6
    if "grid-2" in html or "grid-2" in css:
        issues.append(
            {
                "severity": "info",
                "area": "layout",
                "title": "Two-column exists but density high",
                "detail": "Keep 2-col on desktop but reduce card chrome.",
                "proposal": "Softer glass cards, larger balance, less borders.",
            }
        )
    if "Stop Grok" in html or html.count("btn") > 25:
        pass
    if "pre id=" in html and html.count("<pre") >= 3:
        issues.append(
            {
                "severity": "major",
                "area": "feedback",
                "title": "Raw <pre> dumps feel developer-y",
                "detail": "On-chain/live check as monospaced logs look unfinished.",
                "proposal": "Styled result panels / chips instead of raw pre where possible.",
            }
        )
        score -= 0.4
    if "wallet-panel" in html:
        issues.append(
            {
                "severity": "minor",
                "area": "wallet",
                "title": "Wallet details behind extra click",
                "detail": "Coinbase shows net worth always.",
                "proposal": "Always-visible balance hero; details expand in place.",
            }
        )
        score -= 0.2

    issues.append(
        {
            "severity": "major",
            "area": "desktop",
            "title": "Two desktop shortcuts confuse users",
            "detail": "Open + Stop icons look like two apps.",
            "proposal": "ONE Desktop shortcut only; Stop lives inside the app header.",
        }
    )

    proposals = [
        {
            "id": "U1",
            "priority": "P0",
            "change": "Single Desktop shortcut; remove Stop from Desktop",
            "owner": "install.ps1",
        },
        {
            "id": "U2",
            "priority": "P0",
            "change": "Redesign shell: balance hero, 2 primary CTAs, glass cards, Inter font",
            "owner": "index.html + style.css",
        },
        {
            "id": "U3",
            "priority": "P0",
            "change": "Collapse connect form when wallet connected; show chip + change link",
            "owner": "app.js + index.html",
        },
        {
            "id": "U4",
            "priority": "P1",
            "change": "Group Ideas | Trade as main stage; put DCA/Cross/Advanced in tabs/accordion",
            "owner": "index.html + app.js",
        },
        {
            "id": "U5",
            "priority": "P1",
            "change": "Replace raw pre dumps with soft panels; keep one activity log in More",
            "owner": "index.html + style.css",
        },
        {
            "id": "U6",
            "priority": "P1",
            "change": "Idea cards: clearer hierarchy, primary Start on top idea only",
            "owner": "app.js",
        },
        {
            "id": "U7",
            "priority": "P2",
            "change": "Empty states with illustration text and single CTA",
            "owner": "app.js",
        },
    ]

    audits = [
        "Visual: contrast AA on badges and muted text",
        "Click path: Connect → Best ideas → Start top ≤ 3 clicks when wallet saved",
        "No second Desktop Stop shortcut after install",
        "Responsive: single column under 900px",
        "LIVE badge never same color as PAPER",
        "Keyboard: primary buttons reachable; forms labeled",
    ]

    score = max(1.0, min(10.0, round(score, 1)))
    return {
        "created_at": utcnow(),
        "role": "UI specialist bot (fintech/trading apps)",
        "ux_score_current": score,
        "references": REFERENCES,
        "file_stats": {
            "html_chars": len(html),
            "css_chars": len(css),
            "js_chars": len(js),
            "sections": html.count("<section"),
        },
        "issues": issues,
        "redesign_proposals": proposals,
        "audits_required": audits,
        "target_ux_score": 8.5,
        "narrative": (
            f"Current UI scores ~{score}/10 — functional but basic. "
            "Competitors win with hierarchy (big money number), fewer buttons, "
            "and progressive disclosure. Implement U1–U6 then re-audit."
        ),
    }


def write_reports(result: dict[str, Any]) -> None:
    md = ROOT / "UI_SPECIALIST_REPORT.md"
    lines = [
        f"# UI specialist report — {result['created_at']}",
        "",
        f"**Current UX score:** {result['ux_score_current']}/10 → target {result['target_ux_score']}",
        "",
        result["narrative"],
        "",
        "## References",
        "",
    ]
    for k, v in (result.get("references") or {}).items():
        lines.append(f"- **{k}:** {', '.join(v)}")
    lines += ["", "## Issues", ""]
    for i in result.get("issues") or []:
        lines.append(f"### [{i['severity']}] {i['title']}\n- {i['detail']}\n- **Do:** {i['proposal']}\n")
    lines += ["", "## Redesign proposals (for writing bot)", ""]
    for p in result.get("redesign_proposals") or []:
        lines.append(f"- **{p['id']} {p['priority']}** — {p['change']} (`{p['owner']}`)")
    lines += ["", "## Audits after implement", ""]
    for a in result.get("audits_required") or []:
        lines.append(f"- [ ] {a}")
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    (ROOT / "UI_SPECIALIST_REPORT.json").write_text(json.dumps(result, indent=2), encoding="utf-8")


def run() -> dict[str, Any]:
    result = analyze_current_ui()
    write_reports(result)
    return result


if __name__ == "__main__":
    out = run()
    print(json.dumps({"score": out["ux_score_current"], "proposals": len(out["redesign_proposals"])}, indent=2))
