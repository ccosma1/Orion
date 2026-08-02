"""
Three brand/mission proposals (Orion + Lumen inspired).
Customer persona bot picks the best fit for a careful retail user.
Run: python -m app.mission_select
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent

# Orion = hunter / constellation / navigation
# Lumen = light / clarity / illumination
PROPOSALS: list[dict[str, Any]] = [
    {
        "id": "A",
        "product_name": "Orion",
        "product_full": "Orion — Guided Crypto Desk",
        "tagline": "Hunt with light, not haste",
        "mission": (
            "Orion is your fixed star for careful crypto: practice in paper light first, "
            "approve every trade, and only step into LIVE when the path is clear."
        ),
        "ui_promise": "Navigation over noise — approve-first desk for people who refuse black-box bots.",
        "tone": "hunter / navigator",
        "lumen_angle": "Light = paper practice before dark LIVE markets",
    },
    {
        "id": "B",
        "product_name": "Orion",
        "product_full": "Orion Lumen",
        "tagline": "Clarity before capital",
        "mission": (
            "Named for the hunter's constellation and lumen — clear light. "
            "Orion Lumen shows full wallet truth, Grok ideas, and risk in plain view "
            "before any capital moves. You stay in control."
        ),
        "ui_promise": "See everything. Move nothing until you say so.",
        "tone": "clarity / trust",
        "lumen_angle": "Lumen = transparency of balances, risk, and LIVE gates",
    },
    {
        "id": "C",
        "product_name": "Orion",
        "product_full": "Orion — Northern Star Desk",
        "tagline": "Your northern star for careful crypto",
        "mission": (
            "When markets spin, Orion holds true north: multi-chain portfolio on one screen, "
            "manual approve on every idea, and a paper-first path that only becomes LIVE "
            "when you type it yourself."
        ),
        "ui_promise": "Orientation and discipline — not more buttons than Binance.",
        "tone": "north star / stability",
        "lumen_angle": "Starlight = guidance without custody of seeds",
    },
]


def customer_choose() -> dict[str, Any]:
    """
    Alex (careful retail) scoring:
    - clarity / trust language
    - paper-first safety
    - short memorable full name
    - not marketing fluff
    """
    scores: list[dict[str, Any]] = []
    for p in PROPOSALS:
        score = 7.0
        reasons: list[str] = []
        full = p["product_full"].lower()
        mission = p["mission"].lower()
        tag = p["tagline"].lower()

        if "clarity" in tag or "lumen" in full:
            score += 1.2
            reasons.append("Clarity/lumen matches trust-first buyers")
        if "paper" in mission or "practice" in mission:
            score += 0.8
            reasons.append("Paper/practice called out in mission")
        if "approve" in mission or "you stay in control" in mission or "you say so" in mission:
            score += 0.9
            reasons.append("User control explicit")
        if "live" in mission:
            score += 0.4
            reasons.append("LIVE path acknowledged honestly")
        if len(p["product_full"]) <= 18:
            score += 0.5
            reasons.append("Short product name is easier on Desktop shortcut")
        if "northern star" in full or "guided crypto desk" in full:
            score += 0.2
        if "black-box" in p["ui_promise"].lower():
            score += 0.3
            reasons.append("Anti-black-box resonates vs 3Commas anxiety")
        # Prefer Lumen brand for differentiation vs generic "desk"
        if "lumen" in full:
            score += 0.6
            reasons.append("Orion Lumen is distinctive and mission-aligned")

        scores.append(
            {
                "id": p["id"],
                "product_full": p["product_full"],
                "score": round(min(10.0, score), 2),
                "reasons": reasons,
            }
        )

    scores.sort(key=lambda x: -x["score"])
    winner_id = scores[0]["id"]
    winner = next(p for p in PROPOSALS if p["id"] == winner_id)

    # Optional Grok refine
    try:
        from app.config import get_settings

        settings = get_settings()
        if settings.has_xai:
            from openai import OpenAI

            client = OpenAI(api_key=settings.xai_api_key, base_url=settings.xai_base_url)
            resp = client.responses.create(
                model=settings.xai_model,
                input=[
                    {
                        "role": "system",
                        "content": (
                            "You are Alex, careful retail crypto user. "
                            "Pick ONE proposal A/B/C for a paper-first desktop app. "
                            "Reply ONLY JSON: {\"winner_id\":\"B\",\"why\":\"...\"}"
                        ),
                    },
                    {
                        "role": "user",
                        "content": json.dumps({"proposals": PROPOSALS, "heuristic_scores": scores}),
                    },
                ],
            )
            text = getattr(resp, "output_text", None) or ""
            raw = text.strip()
            if raw.startswith("```"):
                raw = raw.strip("`")
                if raw.startswith("json"):
                    raw = raw[4:]
            data = json.loads(raw)
            wid = str(data.get("winner_id") or winner_id).upper()
            if wid in ("A", "B", "C"):
                winner = next(p for p in PROPOSALS if p["id"] == wid)
                scores[0]["grok_why"] = data.get("why")
    except Exception as exc:
        scores[0]["grok_error"] = str(exc)

    result = {
        "chosen": winner,
        "all_proposals": PROPOSALS,
        "scores": scores,
        "persona": "Alex — careful retail (customer bot)",
        "version_target": "1.8.0",
    }
    out = ROOT / "MISSION_CHOICE.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")
    md = ROOT / "MISSION.md"
    c = winner
    md.write_text(
        "\n".join(
            [
                f"# Mission — {c['product_full']}",
                "",
                f"**Tagline:** {c['tagline']}",
                "",
                f"**Mission statement:** {c['mission']}",
                "",
                f"**UI promise:** {c['ui_promise']}",
                "",
                f"**Tone:** {c['tone']}",
                "",
                "## Why the customer bot chose this",
                "",
                *[f"- {s['product_full']}: **{s['score']}/10** — {', '.join(s.get('reasons') or [])}" for s in scores],
                "",
                f"Winner: **{c['id']} — {c['product_full']}**",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return result


def apply_to_brand(choice: dict[str, Any] | None = None) -> Path:
    """Write app/brand.py from chosen mission."""
    if choice is None:
        data = json.loads((ROOT / "MISSION_CHOICE.json").read_text(encoding="utf-8"))
        choice = data["chosen"]
    c = choice
    content = f'''"""Product identity — single source of truth for name, mission, version."""

from __future__ import annotations

# Orion (constellation / hunter) + Lumen (clarity / light)
PRODUCT_NAME = {c["product_name"]!r}
PRODUCT_FULL = {c["product_full"]!r}
TAGLINE = {c["tagline"]!r}
MISSION = {c["mission"]!r}
UI_PROMISE = {c["ui_promise"]!r}
VERSION = "1.8.0"
SHORTCUT_NAME = {c["product_name"]!r}
PACKAGE_SHARE = "Orion-SHARE"
PACKAGE_ZIP = "Orion-for-friends.zip"
OLD_SHORTCUT_NAMES = (
    "Grok Crypto Trader",
    "Stop Grok Crypto Trader",
    "Stop Orion",
    "Orion Lumen",
)
'''
    path = ROOT / "app" / "brand.py"
    path.write_text(content, encoding="utf-8")
    return path


if __name__ == "__main__":
    result = customer_choose()
    apply_to_brand(result["chosen"])
    print(
        json.dumps(
            {
                "winner": result["chosen"]["product_full"],
                "tagline": result["chosen"]["tagline"],
                "scores": result["scores"],
            },
            indent=2,
        )
    )
