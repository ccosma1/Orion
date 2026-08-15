"""Paper broker (default) + optional live CCXT broker (API keys only, no passwords)."""

from __future__ import annotations

from typing import Any

from app.config import get_settings
from app.db import dumps, get_db, loads, row_to_dict, rows_to_list, utcnow
from app.security import decrypt_secret, encrypt_secret


class PaperBroker:
    """Simulated spot-style long positions with market fills at last price."""

    def get_portfolio(self) -> dict[str, Any]:
        with get_db() as conn:
            port = row_to_dict(conn.execute("SELECT * FROM portfolio WHERE id = 1").fetchone())
            positions = rows_to_list(
                conn.execute("SELECT * FROM positions ORDER BY opened_at DESC").fetchall()
            )
        return {
            "cash": port["cash"] if port else 0,
            "equity": port["equity"] if port else 0,
            "mode": port["mode"] if port else "paper",
            "positions": positions,
            "updated_at": port["updated_at"] if port else None,
        }

    def mark_to_market(self, prices: dict[str, float]) -> dict[str, Any]:
        with get_db() as conn:
            port = row_to_dict(conn.execute("SELECT * FROM portfolio WHERE id = 1").fetchone())
            positions = rows_to_list(conn.execute("SELECT * FROM positions").fetchall())
            cash = float(port["cash"])
            pos_value = 0.0
            for p in positions:
                px = prices.get(p["symbol"], p["entry_price"])
                pos_value += float(p["qty"]) * float(px)
            equity = cash + pos_value
            now = utcnow()
            conn.execute(
                "UPDATE portfolio SET equity = ?, updated_at = ? WHERE id = 1",
                (equity, now),
            )
            conn.execute(
                """
                INSERT INTO equity_snapshots (created_at, equity, cash, open_positions)
                VALUES (?, ?, ?, ?)
                """,
                (now, equity, cash, len(positions)),
            )
        return self.get_portfolio()

    def execute(
        self,
        *,
        symbol: str,
        action: str,
        size_pct: float,
        price: float,
        confidence: float,
        strategy: str,
        rationale: str,
        meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        action = action.lower()
        now = utcnow()
        with get_db() as conn:
            port = row_to_dict(conn.execute("SELECT * FROM portfolio WHERE id = 1").fetchone())
            cash = float(port["cash"])
            equity = float(port["equity"])
            existing = row_to_dict(
                conn.execute("SELECT * FROM positions WHERE symbol = ?", (symbol,)).fetchone()
            )

            if action == "close":
                if not existing:
                    return {"status": "rejected", "reason": "no_position"}
                qty = float(existing["qty"])
                entry = float(existing["entry_price"])
                proceeds = qty * price
                pnl = proceeds - qty * entry
                cash += proceeds
                conn.execute("DELETE FROM positions WHERE symbol = ?", (symbol,))
                conn.execute(
                    """
                    INSERT INTO bets (created_at, symbol, side, qty, price, notional, confidence,
                                      strategy, rationale, mode, status, pnl, meta_json)
                    VALUES (?, ?, 'close', ?, ?, ?, ?, ?, ?, 'paper', 'filled', ?, ?)
                    """,
                    (
                        now,
                        symbol,
                        qty,
                        price,
                        proceeds,
                        confidence,
                        strategy,
                        rationale,
                        pnl,
                        dumps(meta or {}),
                    ),
                )
                # strategy stats
                if strategy:
                    if pnl >= 0:
                        conn.execute(
                            "UPDATE strategies SET wins = wins + 1, total_pnl = total_pnl + ?, last_used_at = ? WHERE name = ?",
                            (pnl, now, strategy),
                        )
                    else:
                        conn.execute(
                            "UPDATE strategies SET losses = losses + 1, total_pnl = total_pnl + ?, last_used_at = ? WHERE name = ?",
                            (pnl, now, strategy),
                        )
                # recompute equity roughly
                positions = rows_to_list(conn.execute("SELECT * FROM positions").fetchall())
                pos_val = sum(float(p["qty"]) * float(p["entry_price"]) for p in positions)
                # better: leave equity to mark_to_market; use cash + rough
                equity = cash + pos_val
                conn.execute(
                    "UPDATE portfolio SET cash = ?, equity = ?, updated_at = ? WHERE id = 1",
                    (cash, equity, now),
                )
                return {"status": "filled", "action": "close", "pnl": pnl, "symbol": symbol}

            if action == "buy":
                notional = equity * size_pct
                if notional <= 0 or notional > cash:
                    return {"status": "rejected", "reason": "insufficient_cash"}
                qty = notional / price
                old_meta = loads(existing.get("meta_json"), {}) if existing else {}
                if not isinstance(old_meta, dict):
                    old_meta = {}
                pos_meta = {
                    **old_meta,
                    **(meta or {}),
                    "entry_price": price,
                    "amount_usdt": notional,
                }
                if existing:
                    # average up — keep earlier timeframe plan if the new ticket omitted it
                    new_qty = float(existing["qty"]) + qty
                    new_entry = (
                        float(existing["qty"]) * float(existing["entry_price"]) + notional
                    ) / new_qty
                    pos_meta["entry_price"] = new_entry
                    for k in (
                        "horizon",
                        "horizon_label",
                        "signal_tf",
                        "chart_tf",
                        "chart_range",
                        "expected_hold",
                        "invalidation_bars",
                        "invalidation_at",
                        "invalidation_rule",
                    ):
                        if old_meta.get(k) and not (meta or {}).get(k):
                            pos_meta[k] = old_meta[k]
                    conn.execute(
                        "UPDATE positions SET qty = ?, entry_price = ?, strategy = ?, meta_json = ? WHERE symbol = ?",
                        (new_qty, new_entry, strategy, dumps(pos_meta), symbol),
                    )
                else:
                    conn.execute(
                        """
                        INSERT INTO positions (symbol, side, qty, entry_price, opened_at, strategy, meta_json)
                        VALUES (?, 'long', ?, ?, ?, ?, ?)
                        """,
                        (symbol, qty, price, now, strategy, dumps(pos_meta)),
                    )
                cash -= notional
                conn.execute(
                    """
                    INSERT INTO bets (created_at, symbol, side, qty, price, notional, confidence,
                                      strategy, rationale, mode, status, pnl, meta_json)
                    VALUES (?, ?, 'buy', ?, ?, ?, ?, ?, ?, 'paper', 'filled', 0, ?)
                    """,
                    (
                        now,
                        symbol,
                        qty,
                        price,
                        notional,
                        confidence,
                        strategy,
                        rationale,
                        dumps(meta or {}),
                    ),
                )
                if strategy:
                    conn.execute(
                        "UPDATE strategies SET last_used_at = ? WHERE name = ?",
                        (now, strategy),
                    )
                positions = rows_to_list(conn.execute("SELECT * FROM positions").fetchall())
                pos_val = sum(float(p["qty"]) * price if p["symbol"] == symbol else float(p["qty"]) * float(p["entry_price"]) for p in positions)
                equity = cash + pos_val
                conn.execute(
                    "UPDATE portfolio SET cash = ?, equity = ?, updated_at = ? WHERE id = 1",
                    (cash, equity, now),
                )
                return {
                    "status": "filled",
                    "action": "buy",
                    "symbol": symbol,
                    "qty": qty,
                    "notional": notional,
                }

            if action == "sell":
                # MVP: open short is not fully supported; treat as close if long else reject
                if existing and existing["side"] == "long":
                    return self.execute(
                        symbol=symbol,
                        action="close",
                        size_pct=size_pct,
                        price=price,
                        confidence=confidence,
                        strategy=strategy,
                        rationale=rationale + " (sell mapped to close long)",
                        meta=meta,
                    )
                return {
                    "status": "rejected",
                    "reason": "shorting_not_enabled_in_mvp_use_close_or_buy",
                }

            return {"status": "rejected", "reason": f"unknown_action:{action}"}


class LiveBroker:
    """CCXT live trading — requires encrypted API keys. Withdrawals must be disabled on key."""

    def __init__(self, exchange_id: str = "binance"):
        self.exchange_id = exchange_id

    def _load_client(self):
        import ccxt

        with get_db() as conn:
            row = row_to_dict(
                conn.execute(
                    "SELECT * FROM exchange_keys WHERE exchange_id = ? AND active = 1",
                    (self.exchange_id,),
                ).fetchone()
            )
        if not row:
            raise RuntimeError(
                f"No API keys stored for {self.exchange_id}. "
                "Add keys (trade-only, no withdraw)."
            )
        api_key = decrypt_secret(row["api_key_enc"])
        secret = decrypt_secret(row["api_secret_enc"])
        passphrase = decrypt_secret(row["passphrase_enc"]) if row.get("passphrase_enc") else None
        if not hasattr(ccxt, self.exchange_id):
            raise RuntimeError(f"Exchange {self.exchange_id} not supported by ccxt")
        klass = getattr(ccxt, self.exchange_id)
        params: dict[str, Any] = {"apiKey": api_key, "secret": secret, "enableRateLimit": True}
        if passphrase:
            params["password"] = passphrase
        # Binance often needs defaultType spot
        if self.exchange_id == "binance":
            params["options"] = {"defaultType": "spot"}
        return klass(params)

    def place_market_order(self, symbol: str, side: str, amount: float) -> dict[str, Any]:
        from app.wallet import is_live_session

        if not is_live_session() and not get_settings().is_live:
            raise RuntimeError("LIVE is not enabled in the app")
        ex = self._load_client()
        ex.load_markets()
        order = ex.create_order(symbol, "market", side, amount)
        return order

    def market_buy_notional(self, symbol: str, notional_quote: float) -> dict[str, Any]:
        """Buy roughly notional_quote worth of base at market."""
        from app.wallet import is_live_session

        if not is_live_session() and not get_settings().is_live:
            raise RuntimeError("LIVE is not enabled")
        ex = self._load_client()
        ex.load_markets()
        ticker = ex.fetch_ticker(symbol)
        price = float(ticker.get("last") or ticker.get("close") or 0)
        if price <= 0:
            raise RuntimeError(f"No price for {symbol}")
        amount = float(notional_quote) / price
        market = ex.market(symbol)
        amount = float(ex.amount_to_precision(symbol, amount))
        if amount <= 0:
            raise RuntimeError("Amount too small for exchange minimums")
        order = ex.create_order(symbol, "market", "buy", amount)
        return {"order": order, "amount": amount, "price": price, "notional": notional_quote, "market": market.get("id")}

    def market_sell_all_base(self, symbol: str, amount: float) -> dict[str, Any]:
        from app.wallet import is_live_session

        if not is_live_session() and not get_settings().is_live:
            raise RuntimeError("LIVE is not enabled")
        ex = self._load_client()
        ex.load_markets()
        amount = float(ex.amount_to_precision(symbol, amount))
        order = ex.create_order(symbol, "market", "sell", amount)
        return {"order": order, "amount": amount}


def save_exchange_keys(
    exchange_id: str,
    api_key: str,
    api_secret: str,
    passphrase: str | None = None,
    label: str | None = None,
) -> None:
    if not api_key or not api_secret:
        raise ValueError("api_key and api_secret required")
    # Explicitly refuse anything that looks like a seed phrase
    blob = f"{api_key} {api_secret} {passphrase or ''}".lower()
    words = blob.split()
    if len(words) >= 12 and all(w.isalpha() for w in words[:12]):
        raise ValueError("Refusing to store what looks like a seed phrase. Use exchange API keys only.")
    now = utcnow()
    with get_db() as conn:
        conn.execute(
            """
            INSERT INTO exchange_keys (exchange_id, api_key_enc, api_secret_enc, passphrase_enc, label, created_at, active)
            VALUES (?, ?, ?, ?, ?, ?, 1)
            ON CONFLICT(exchange_id) DO UPDATE SET
              api_key_enc=excluded.api_key_enc,
              api_secret_enc=excluded.api_secret_enc,
              passphrase_enc=excluded.passphrase_enc,
              label=excluded.label,
              active=1
            """,
            (
                exchange_id.lower(),
                encrypt_secret(api_key),
                encrypt_secret(api_secret),
                encrypt_secret(passphrase) if passphrase else None,
                label or exchange_id,
                now,
            ),
        )


def list_exchange_keys() -> list[dict[str, Any]]:
    with get_db() as conn:
        rows = rows_to_list(
            conn.execute(
                "SELECT id, exchange_id, label, created_at, active FROM exchange_keys ORDER BY exchange_id"
            ).fetchall()
        )
    return rows


def get_broker():
    settings = get_settings()
    if settings.is_live:
        return LiveBroker()
    return PaperBroker()
