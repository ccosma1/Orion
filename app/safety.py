"""
Central safety gates for LIVE trading.

Rules:
- LIVE only with exchange wallet + API keys + typed LIVE confirm (session flag).
- Hard max notional per order in LIVE.
- DCA is paper-only unless explicitly allowed (default: paper-only).
- All LIVE attempts are audit-logged.
"""

from __future__ import annotations

from typing import Any

from app.db import dumps, get_db, utcnow
from app.wallet import get_wallet, is_live_session

# Hard limits for LIVE readiness
LIVE_MAX_NOTIONAL_USD = 250.0  # per order cap until user raises intentionally
LIVE_MIN_NOTIONAL_USD = 5.0
DCA_FORCE_PAPER = True  # never let scheduled DCA go live by accident


def _ensure_audit(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS safety_audit (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            created_at TEXT NOT NULL,
            event TEXT NOT NULL,
            level TEXT NOT NULL,
            detail TEXT,
            meta_json TEXT
        )
        """
    )


def audit(event: str, level: str = "info", detail: str = "", meta: dict | None = None) -> None:
    with get_db() as conn:
        _ensure_audit(conn)
        conn.execute(
            "INSERT INTO safety_audit (created_at, event, level, detail, meta_json) VALUES (?, ?, ?, ?, ?)",
            (utcnow(), event, level, detail, dumps(meta or {})),
        )


def assert_live_allowed(context: str = "trade") -> dict[str, Any]:
    """Raise if LIVE path is not fully ready."""
    if not is_live_session():
        raise RuntimeError("LIVE session is off")
    w = get_wallet()
    if not w:
        raise RuntimeError("No wallet connected")
    if not w.get("can_live"):
        raise RuntimeError(
            f"Wallet {w.get('provider')} cannot place LIVE orders. Use Binance/Bybit/Kraken + API key, or xPortal with erd1 address."
        )
    # xPortal guided LIVE: no CEX key required
    if w.get("provider") == "xportal":
        audit("live_gate_ok_xportal", "info", context, {"provider": "xportal"})
        return w
    from app.broker import list_exchange_keys

    keys = {k["exchange_id"] for k in list_exchange_keys()}
    if w["provider"] not in keys:
        raise RuntimeError(f"No API key stored for {w['provider']}")
    audit("live_gate_ok", "info", context, {"provider": w["provider"]})
    return w


def clip_live_notional(notional: float) -> float:
    n = float(notional)
    if n < LIVE_MIN_NOTIONAL_USD:
        raise ValueError(
            f"LIVE order too small (${n:.2f}). Minimum ${LIVE_MIN_NOTIONAL_USD:.0f}."
        )
    if n > LIVE_MAX_NOTIONAL_USD:
        audit(
            "live_notional_clipped",
            "warn",
            f"Clipped ${n:.2f} to ${LIVE_MAX_NOTIONAL_USD:.0f}",
        )
        return LIVE_MAX_NOTIONAL_USD
    return n


def live_ready_report() -> dict[str, Any]:
    w = get_wallet()
    from app.broker import list_exchange_keys

    keys = {k["exchange_id"] for k in list_exchange_keys()}
    is_xportal = bool(w and w.get("provider") == "xportal")
    checks = {
        "wallet_connected": bool(w),
        "exchange_wallet": bool(w and w.get("can_live")),
        "api_key_present": bool(
            (w and w.get("provider") in keys)
            or (is_xportal and w.get("address") and str(w.get("address")).startswith("erd1"))
        ),
        "xportal_guided": is_xportal,
        "live_session_on": is_live_session(),
        "dca_forced_paper": DCA_FORCE_PAPER and not is_xportal,
        "live_max_notional": LIVE_MAX_NOTIONAL_USD,
        "live_min_notional": LIVE_MIN_NOTIONAL_USD,
    }
    checks["ready"] = all(
        [
            checks["wallet_connected"],
            checks["exchange_wallet"],
            checks["api_key_present"],
            checks["live_session_on"],
        ]
    )
    return checks
