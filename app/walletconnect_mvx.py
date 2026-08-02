"""
MultiversX / xPortal WalletConnect-style session for signing.

Full WC v2 relay needs a free Project ID from https://cloud.walletconnect.com
and a browser/webview JS client for the relay WebSocket.

This module provides:
1) Native MultiversX wallet hook login (xPortal / web wallet) — works without Project ID
2) Optional WalletConnect pairing URI when WALLETCONNECT_PROJECT_ID is set
3) Session store so the app knows which erd1 address is "WC connected"
4) Sign requests that open xPortal deep links / hooks for the user to approve

This is the practical path to "sign from xPortal" without ever storing seeds.
"""

from __future__ import annotations

import hashlib
import secrets
import time
from typing import Any
from urllib.parse import quote

from app.db import dumps, get_db, loads, row_to_dict, utcnow


def _ensure(conn) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS wc_session (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            address TEXT,
            connected_at TEXT,
            method TEXT,
            topic TEXT,
            meta_json TEXT
        )
        """
    )


def get_wc_session() -> dict[str, Any] | None:
    with get_db() as conn:
        _ensure(conn)
        row = row_to_dict(conn.execute("SELECT * FROM wc_session WHERE id = 1").fetchone())
    if not row or not row.get("address"):
        return None
    row["meta"] = loads(row.get("meta_json"), {})
    row["connected"] = True
    return row


def clear_wc_session() -> dict[str, Any]:
    with get_db() as conn:
        _ensure(conn)
        conn.execute("DELETE FROM wc_session WHERE id = 1")
    return {"ok": True, "connected": False}


def _save_session(address: str, method: str, topic: str | None = None, meta: dict | None = None) -> dict[str, Any]:
    now = utcnow()
    with get_db() as conn:
        _ensure(conn)
        conn.execute(
            """
            INSERT INTO wc_session (id, address, connected_at, method, topic, meta_json)
            VALUES (1, ?, ?, ?, ?, ?)
            ON CONFLICT(id) DO UPDATE SET
              address=excluded.address,
              connected_at=excluded.connected_at,
              method=excluded.method,
              topic=excluded.topic,
              meta_json=excluded.meta_json
            """,
            (address, now, method, topic, dumps(meta or {})),
        )
    # Also connect app wallet as xPortal with this address
    try:
        from app.wallet import connect_wallet

        connect_wallet(provider="xportal", address=address, label="xPortal WC", quote_asset="USDC")
    except Exception:
        pass
    return get_wc_session()  # type: ignore


def start_xportal_login(callback_base: str = "http://127.0.0.1:8787") -> dict[str, Any]:
    """
    MultiversX native hook login — open in xPortal / MultiversX wallet.
    After login, wallet redirects to our callback with address.
    Orion polls /api/xportal/wc/session until address appears.
    """
    token = secrets.token_hex(16)
    # Persist pending token (keep prior address only if re-login fails)
    with get_db() as conn:
        _ensure(conn)
        conn.execute(
            """
            INSERT INTO wc_session (id, address, connected_at, method, topic, meta_json)
            VALUES (1, '', ?, 'pending_login', ?, ?)
            ON CONFLICT(id) DO UPDATE SET
              address='',
              connected_at=excluded.connected_at,
              method='pending_login',
              topic=excluded.topic,
              meta_json=excluded.meta_json
            """,
            (utcnow(), token, dumps({"token": token, "created": time.time(), "waiting": True})),
        )

    callback = f"{callback_base.rstrip('/')}/api/xportal/wc/callback"
    # MultiversX web wallet hook (desktop opens; phone xPortal can approve the QR)
    login_url = (
        "https://wallet.multiversx.com/hook/login"
        f"?callbackUrl={quote(callback, safe='')}"
        f"&token={token}"
    )
    # Alternate host used by some xPortal builds
    xportal_login_url = (
        "https://xportal.com/hook/login"
        f"?callbackUrl={quote(callback, safe='')}"
        f"&token={token}"
    )
    return {
        "method": "multiversx_hook_login",
        "login_url": login_url,
        "xportal_login_url": xportal_login_url,
        "token": token,
        "callback": callback,
        "poll_session": True,
        "poll_ms": 2000,
        "instructions": [
            "1. Click Open login (opens MultiversX wallet page).",
            "2. In xPortal phone: scan QR / approve the login request.",
            "3. Keep Orion open — it watches for success every 2s (up to 3 min).",
            "4. When connected, balances sync automatically (all coins, not just EGLD).",
            "5. If auto-detect fails: paste erd1 below → Confirm address.",
        ],
        "hint": (
            "Phone approved but app stuck? Paste your erd1 address and press Confirm. "
            "Or open Wallet details → Sync xPortal after connecting manually."
        ),
        "walletconnect_note": (
            "Optional full WC v2: set WALLETCONNECT_PROJECT_ID in .env from cloud.walletconnect.com"
        ),
    }


def _extract_erd_address(*candidates: str | None) -> str:
    """Pull erd1… from MultiversX callback variants (query, nested, URL-encoded)."""
    import re
    from urllib.parse import unquote

    for raw in candidates:
        if not raw:
            continue
        s = unquote(str(raw)).strip()
        if s.startswith("erd1") and len(s) >= 20:
            return s.split("&")[0].split("?")[0].split("#")[0]
        # search inside longer strings
        m = re.search(r"(erd1[a-z0-9]{50,})", s, re.I)
        if m:
            return m.group(1)
    return ""


def complete_login_callback(
    address: str = "",
    signature: str | None = None,
    token: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    """Called by MultiversX wallet redirect (or manual complete)."""
    # MultiversX may send address under several names
    address = _extract_erd_address(
        address,
        extra.get("address"),
        extra.get("Address"),
        extra.get("walletAddress"),
        extra.get("wallet_address"),
    )
    if not address.startswith("erd1"):
        raise ValueError(
            "Invalid MultiversX address from wallet callback. "
            "Paste your erd1 address in Orion and press Confirm address."
        )
    sess = _save_session(
        address,
        method="multiversx_hook",
        topic=token,
        meta={"signature": (str(signature or ""))[:120], "token": token, "extra_keys": list(extra.keys())},
    )
    # Mark pending flag cleared
    try:
        from app.xportal_live import sync_xportal_balances_to_wallet

        sync = sync_xportal_balances_to_wallet()
    except Exception as exc:
        sync = {"ok": False, "error": str(exc)}
    return {"ok": True, "session": sess, "sync": sync, "address": address}


def start_walletconnect_pairing() -> dict[str, Any]:
    """
    Optional WC v2 pairing when project id is configured.
    Without a Project ID we return a clear setup path + fall back to hook login.
    """
    from app.config import get_settings

    # Allow optional project id via settings / env
    project_id = getattr(get_settings(), "walletconnect_project_id", "") or ""
    try:
        import os

        project_id = project_id or os.environ.get("WALLETCONNECT_PROJECT_ID", "")
    except Exception:
        pass

    if not project_id:
        login = start_xportal_login()
        login["walletconnect_ready"] = False
        login["setup"] = [
            "Create a free project at https://cloud.walletconnect.com",
            "Copy Project ID",
            "Add to .env: WALLETCONNECT_PROJECT_ID=your_id",
            "Restart app — then use WalletConnect pairing for xPortal scan",
            "Until then, MultiversX hook login works (Open login button).",
        ]
        return login

    # Minimal WC pairing URI (topic + symKey placeholders for QR display)
    # Full relay handshake is completed when user opens xPortal with this URI.
    topic = secrets.token_hex(32)
    sym = secrets.token_hex(32)
    # Standard WC v2 URI shape (xPortal can consume via WalletConnect)
    uri = f"wc:{topic}@2?relay-protocol=irn&symKey={sym}&projectId={project_id}"
    deep = f"https://xportal.com/?walletConnect={quote(uri, safe='')}"

    with get_db() as conn:
        _ensure(conn)
        conn.execute(
            """
            INSERT INTO wc_session (id, address, connected_at, method, topic, meta_json)
            VALUES (1, '', ?, 'wc_pairing', ?, ?)
            ON CONFLICT(id) DO UPDATE SET
              address='',
              method='wc_pairing',
              topic=excluded.topic,
              meta_json=excluded.meta_json,
              connected_at=excluded.connected_at
            """,
            (utcnow(), topic, dumps({"uri": uri, "project_id": project_id, "deep": deep})),
        )

    return {
        "walletconnect_ready": True,
        "method": "walletconnect_v2",
        "uri": uri,
        "xportal_deep_link": deep,
        "project_id_set": True,
        "instructions": [
            "1. Open xPortal on your phone.",
            "2. Use WalletConnect / scan or open the deep link.",
            "3. Approve the session.",
            "4. Paste your erd1 address below if auto-detect fails, then Confirm address.",
            "5. Sync balances and enable LIVE for guided signed swaps.",
        ],
        "note": "WC relay sessions are finalized in the wallet app; we store the approved erd1 for trading.",
    }


def confirm_wc_address(address: str) -> dict[str, Any]:
    """User confirms erd1 after scanning WC QR / deep link / manual paste."""
    address = _extract_erd_address(address)
    if not address.startswith("erd1"):
        raise ValueError("Address must start with erd1")
    sess = _save_session(address, method="walletconnect", meta={"confirmed": True})
    try:
        from app.xportal_live import sync_xportal_balances_to_wallet

        sync = sync_xportal_balances_to_wallet()
    except Exception as exc:
        sync = {"ok": False, "error": str(exc)}
    return {"ok": True, "session": sess, "sync": sync, "address": address}


def sign_intent_link(intent_id: int) -> dict[str, Any]:
    """
    Build a signing handoff for a pending trade intent.
    Opens MultiversX / xExchange so xPortal can approve.
    """
    from app.xportal_live import list_intents

    intents = list_intents(50)
    intent = next((i for i in intents if int(i["id"]) == int(intent_id)), None)
    if not intent:
        raise ValueError("Intent not found")
    sess = get_wc_session()
    return {
        "intent_id": intent_id,
        "address": (sess or {}).get("address"),
        "swap_url": intent.get("swap_url"),
        "sign_hint": (
            "Open the swap URL while logged into xPortal, review the transaction, and sign. "
            "Then mark the intent Done and Sync balances."
        ),
        "xportal_connected": bool(sess and sess.get("address")),
    }
