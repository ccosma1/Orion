"""Orion API + dashboard."""

from __future__ import annotations

import os
import threading
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from app.alerts import list_alerts
from app.arbitrage import scan_arbitrage
from app.brand import (
    MISSION,
    MISSION_DETAIL,
    PRODUCT_FULL,
    PRODUCT_NAME,
    TAGLINE,
    UI_PROMISE,
    VERSION,
)
from app.broker import list_exchange_keys, save_exchange_keys
from app.config import get_settings
from app.cross_exchange import (
    execute_cross_trade,
    list_cross_trades,
    list_cross_venues,
    preview_cross_trade,
)
from app.customer_bot import latest_feedback, list_feedback, run_customer_review
from app.cycle import (
    execute_selected,
    get_pending_proposal,
    get_proposal,
    list_proposals,
    reject_proposal,
)
from app.code_review_bot import run as run_code_review
from app.ui_specialist_bot import run as run_ui_specialist
from app.dca_bot import (
    create_dca_bot,
    delete_dca_bot,
    list_dca_bots,
    run_due_dca_bots,
    schedule_presets,
    set_dca_active,
)
from app.db import get_db, init_db, row_to_dict, rows_to_list
from app.ideas import build_money_ideas
from app.manual_trade import place_manual_trade
from app.market import enrich_with_indicators, fetch_tickers
from app.onchain import fetch_onchain_for_wallet, xportal_support_info
from app.reports import generate_daily_report, get_report, list_reports
from app.research import run_research
from app.settings_store import mask_key, save_xai_api_key
from app.sl_tp_engine import check_and_close_levels
from app.trade_card import levels, size_from_wallet
from app.trailing_stop import enable_trailing_on_position
from app.export_reports import export_csv, export_excel, export_pdf
from app.wallet_detail import export_trade_history_csv, full_wallet_view
from app.xportal_live import (
    complete_intent,
    list_intents,
    sync_xportal_balances_to_wallet,
    xportal_live_status,
)
from app.wallet import (
    connect_wallet,
    dashboard_summary,
    disconnect_wallet,
    get_session,
    get_wallet,
    list_providers,
    set_live_enabled,
    set_quote_asset,
    symbol_list_for_quote,
)

STATIC = Path(__file__).resolve().parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(
    title=PRODUCT_FULL,
    version=VERSION,
    description=f"{TAGLINE}. {MISSION}",
    lifespan=lifespan,
)

if STATIC.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


class KeyIn(BaseModel):
    exchange_id: str = Field(..., examples=["binance"])
    api_key: str
    api_secret: str
    passphrase: str | None = None
    label: str | None = None


class ReportIn(BaseModel):
    report_date: str | None = None
    use_grok: bool = True


class FeedbackIn(BaseModel):
    use_grok: bool = True


class XaiKeyIn(BaseModel):
    api_key: str


class ExecuteOverride(BaseModel):
    id: str
    amount_usdt: float | None = None
    size_pct: float | None = None
    stop_loss_pct: float | None = None
    take_profit_pct: float | None = None
    slippage_pct: float | None = None


class ExecuteIn(BaseModel):
    selected_ids: list[str] = Field(default_factory=list)
    overrides: list[ExecuteOverride] = Field(default_factory=list)


class ManualTradeIn(BaseModel):
    symbol: str = Field(..., examples=["BTC/USDT", "ETH"])
    action: str = Field("buy", examples=["buy", "close"])
    amount_usdt: float = Field(100, ge=0)
    stop_loss_pct: float = Field(0.02, ge=0.001, le=0.5)
    take_profit_pct: float = Field(0.04, ge=0.001, le=2.0)
    slippage_pct: float = Field(0.001, ge=0, le=0.05)
    rationale: str = "Manual bet"


class PreviewIn(BaseModel):
    symbol: str = "BTC/USDT"
    action: str = "buy"
    amount_usdt: float = 100
    stop_loss_pct: float = 0.02
    take_profit_pct: float = 0.04
    slippage_pct: float = 0.001
    price: float | None = None


class WalletConnectIn(BaseModel):
    provider: str = Field(..., examples=["demo", "metamask", "xportal", "binance"])
    address: str | None = None
    label: str | None = None
    starting_balance: float | None = 10_000
    quote_asset: str | None = "USDT"
    api_key: str | None = None
    api_secret: str | None = None
    passphrase: str | None = None


class QuoteIn(BaseModel):
    quote_asset: str = "USDT"


class LiveIn(BaseModel):
    enabled: bool
    confirm_text: str | None = None


class CrossTradeIn(BaseModel):
    symbol: str = "BTC/USDT"
    buy_venue: str = "binance"
    sell_venue: str = "kraken"
    amount_quote: float = Field(100, gt=0)
    fee_pct_each: float = Field(0.1, ge=0, le=1)
    slippage_pct: float = Field(0.05, ge=0, le=2)


class DcaCreateIn(BaseModel):
    symbol: str = "BTC/USDT"
    amount_quote: float = Field(50, gt=0, le=100_000)
    schedule: str = Field("daily", examples=["daily", "weekly", "monthly", "hourly", "custom"])
    interval_hours: float | None = Field(24, description="Used when schedule=custom")
    stop_loss_pct: float = Field(0.05, ge=0.001, le=0.5)
    take_profit_pct: float = Field(0.1, ge=0.001, le=2.0)
    run_immediately: bool = True
    max_allocation_usdt: float | None = Field(None, gt=0, le=1_000_000, description="Default: amount × 8")
    skip_if_rsi_above: float | None = Field(70, ge=1, le=100)
    condition_tf: str | None = Field("1d", pattern="^(1d|4h|1h)$")
    pause_drawdown_pct: float | None = Field(15, ge=0, le=90)
    tp_on: str | None = Field("whole_bag", examples=["whole_bag", "each_buy"])
    sl_on: str | None = Field("whole_bag", examples=["whole_bag", "each_buy"])


class TrailIn(BaseModel):
    symbol: str
    trail_pct: float = Field(0.02, ge=0.005, le=0.25)


class BacktestIn(BaseModel):
    symbol: str = "BTC/USDT"
    interval: str = "1h"
    limit: int = Field(240, ge=60, le=1000)
    strategy: str = Field("rsi_mean_reversion", examples=["rsi_mean_reversion", "sma_cross"])
    start_cash: float = Field(10_000, gt=0)


@app.get("/")
def index():
    index_path = STATIC / "index.html"
    if not index_path.exists():
        return {"message": "Dashboard missing", "docs": "/docs"}
    return FileResponse(index_path)


@app.get("/api/health")
def health():
    s = get_settings()
    w = get_wallet()
    return {
        "ok": True,
        "product": PRODUCT_NAME,
        "product_full": PRODUCT_FULL,
        "version": VERSION,
        "mode": s.trading_mode,
        "has_xai": s.has_xai,
        "wallet_connected": bool(w),
        "wallet_provider": (w or {}).get("provider"),
        "session": get_session(),
        "manual_approval": True,
        "desktop_app": True,
        "tagline": TAGLINE,
        "mission": MISSION,
        "mission_detail": MISSION_DETAIL,
        "ui_promise": UI_PROMISE,
    }


# ---------- Wallet ----------
@app.get("/api/wallets/providers")
def wallet_providers():
    return list_providers()


@app.get("/api/wallet")
def wallet_get():
    w = get_wallet()
    if not w:
        return {"connected": False, "hint": "Connect Demo wallet to start (offline, free)."}
    return w


@app.post("/api/wallet/connect")
def wallet_connect(body: WalletConnectIn):
    try:
        return connect_wallet(
            provider=body.provider,
            address=body.address,
            label=body.label,
            starting_balance=body.starting_balance,
            quote_asset=body.quote_asset,
            api_key=body.api_key,
            api_secret=body.api_secret,
            passphrase=body.passphrase,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/wallet/disconnect")
def wallet_disconnect():
    return disconnect_wallet()


@app.get("/api/wallet/full")
def wallet_full(history_limit: int = 100):
    """Full wallet value, holdings, trade history, equity curve, ledger."""
    return full_wallet_view(history_limit=max(10, min(history_limit, 500)))


@app.get("/api/wallet/export.csv")
def wallet_export_csv():
    data = export_csv()
    return Response(
        content=data,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=wallet_report.csv"},
    )


@app.get("/api/wallet/export.xlsx")
def wallet_export_xlsx():
    data = export_excel()
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": "attachment; filename=wallet_report.xlsx"},
    )


@app.get("/api/wallet/export.pdf")
def wallet_export_pdf():
    data = export_pdf()
    return Response(
        content=data,
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=wallet_report.pdf"},
    )


class BtcAddressIn(BaseModel):
    btc_address: str = Field(..., min_length=14, description="Bitcoin receive address bc1… / 1… / 3…")


@app.post("/api/xportal/btc-address")
def xportal_set_btc_address(body: BtcAddressIn):
    """Link native Bitcoin address from xPortal (multi-chain) for watch-only balance."""
    from app.xportal_live import set_btc_address

    try:
        return set_btc_address(body.btc_address)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


class ChainAddressIn(BaseModel):
    chain: str = Field(..., examples=["bitcoin", "ethereum", "bsc", "polygon"])
    address: str = Field(..., min_length=14)


@app.post("/api/xportal/chain-address")
def xportal_set_chain_address(body: ChainAddressIn):
    """Link any chain address once; every future Sync/Connect auto-refreshes it."""
    from app.multichain import save_chain_address
    from app.xportal_live import sync_xportal_balances_to_wallet

    try:
        saved = save_chain_address(body.chain, body.address)
        sync = sync_xportal_balances_to_wallet()
        return {**saved, "sync": sync, "auto": True}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/api/xportal/chains")
def xportal_chain_book():
    from app.multichain import get_chain_book
    from app.wallet import get_wallet

    w = get_wallet()
    meta = (w or {}).get("meta") or {}
    return {
        "book": get_chain_book(meta),
        "btc_last": meta.get("btc_last"),
        "synced_at": meta.get("synced_at"),
        "note": "Addresses saved here refresh automatically on every Connect/Sync.",
    }


@app.post("/api/xportal/sync")
def xportal_sync():
    try:
        return sync_xportal_balances_to_wallet()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/api/xportal/status")
def xportal_status():
    return xportal_live_status()


@app.get("/api/xportal/intents")
def xportal_intents():
    return list_intents()


@app.post("/api/xportal/intents/{intent_id}/complete")
def xportal_intent_complete(intent_id: int):
    return complete_intent(intent_id)


@app.post("/api/xportal/wc/start")
def xportal_wc_start():
    """Start MultiversX / xPortal connect (hook login or WalletConnect pairing)."""
    from app.walletconnect_mvx import start_walletconnect_pairing, start_xportal_login

    # Prefer WC if project id set; always include hook login fallback
    wc = start_walletconnect_pairing()
    if not wc.get("walletconnect_ready"):
        return start_xportal_login()
    return wc


@app.api_route("/api/xportal/wc/callback", methods=["GET", "POST"])
async def xportal_wc_callback(request: Any):
    """MultiversX / xPortal redirect after approve — accept any param shape."""
    from fastapi.responses import HTMLResponse
    from app.walletconnect_mvx import complete_login_callback

    params: dict = {}
    try:
        params = dict(getattr(request, "query_params", {}) or {})
        method = str(getattr(request, "method", "GET") or "GET").upper()
        if method == "POST":
            try:
                body = await request.json()
                if isinstance(body, dict):
                    params.update(body)
            except Exception:
                try:
                    form = await request.form()
                    params.update({k: form.get(k) for k in form.keys()})
                except Exception:
                    pass
    except Exception:
        params = {}

    address = (
        params.get("address")
        or params.get("Address")
        or params.get("walletAddress")
        or ""
    )
    signature = params.get("signature") or params.get("Signature") or ""
    token = params.get("token") or params.get("loginToken") or params.get("login_token") or ""

    try:
        result = complete_login_callback(
            address=str(address or ""),
            signature=str(signature) if signature else None,
            token=str(token) if token else None,
            **{k: v for k, v in params.items() if k.lower() not in ("address", "signature", "token")},
        )
        addr = result.get("address") or (result.get("session") or {}).get("address") or ""
        total = ((result.get("sync") or {}).get("total_usd"))
        total_s = f"${total:.2f}" if isinstance(total, (int, float)) else "synced"
        html = f"""<!DOCTYPE html><html><head><meta charset="utf-8"/><title>Orion connected</title></head>
        <body style="font-family:Inter,system-ui,sans-serif;background:#070b14;color:#e2e8f0;padding:2rem;max-width:520px;margin:auto">
        <h1 style="color:#34d399">xPortal connected</h1>
        <p>Address:</p>
        <p><code style="word-break:break-all;background:#0f172a;padding:0.5rem;display:block;border-radius:8px">{addr}</code></p>
        <p>Balances: <strong>{total_s}</strong> (all priced coins)</p>
        <p style="color:#94a3b8">Return to the <strong>Orion</strong> window — it should update within a few seconds.
        If not, click <b>Check session</b> or paste this address and Confirm.</p>
        <script>
          try {{ localStorage.setItem('orion_xportal_connected', '{addr}'); }} catch(e) {{}}
          setTimeout(function(){{ try {{ window.close(); }} catch(e) {{}} }}, 4000);
        </script>
        </body></html>"""
        return HTMLResponse(html)
    except Exception as exc:
        html = f"""<!DOCTYPE html><html><body style="font-family:sans-serif;background:#0b1020;color:#fecaca;padding:2rem">
        <h1>Connect incomplete</h1>
        <p>{exc}</p>
        <p style="color:#94a3b8">In Orion: paste your erd1 address → Confirm address → Sync xPortal.</p>
        </body></html>"""
        return HTMLResponse(html, status_code=400)


@app.get("/api/xportal/wc/session")
def xportal_wc_session():
    from app.walletconnect_mvx import get_wc_session

    s = get_wc_session()
    return s or {"connected": False}


@app.post("/api/xportal/wc/confirm")
def xportal_wc_confirm(body: dict):
    from app.walletconnect_mvx import confirm_wc_address

    try:
        return confirm_wc_address(str(body.get("address") or ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/xportal/wc/disconnect")
def xportal_wc_disconnect():
    from app.walletconnect_mvx import clear_wc_session

    return clear_wc_session()


@app.get("/api/xportal/wc/sign/{intent_id}")
def xportal_wc_sign(intent_id: int):
    from app.walletconnect_mvx import sign_intent_link

    try:
        return sign_intent_link(intent_id)
    except ValueError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/wallet/check-levels")
def wallet_check_levels():
    """Auto-close positions that hit stop-loss or take-profit."""
    return check_and_close_levels()


@app.get("/api/live/orders")
def live_orders_status():
    """LIVE order journal + unsynced ledger gaps."""
    from app.live_orders import list_unsynced, reconcile_summary

    return {
        **reconcile_summary(),
        "recent_unsynced": list_unsynced(20),
    }


@app.post("/api/backtest")
def backtest_run(body: BacktestIn):
    """Paper-only strategy backtest on public candles."""
    from app.backtest import run_backtest

    return run_backtest(
        symbol=body.symbol,
        interval=body.interval,
        limit=body.limit,
        strategy=body.strategy,
        start_cash=body.start_cash,
    )


@app.get("/api/alerts")
def alerts_list(limit: int = 40):
    return list_alerts(limit)


@app.get("/api/onchain")
def onchain_balances():
    """Read-only on-chain balances for connected public address."""
    try:
        return fetch_onchain_for_wallet()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=502, detail=str(exc)) from exc


@app.get("/api/dca")
def dca_list():
    return list_dca_bots()


@app.get("/api/dca/schedules")
def dca_schedules():
    return schedule_presets()


@app.post("/api/dca")
def dca_create(body: DcaCreateIn):
    try:
        return create_dca_bot(
            symbol=body.symbol,
            amount_quote=body.amount_quote,
            schedule=body.schedule,
            interval_hours=body.interval_hours,
            stop_loss_pct=body.stop_loss_pct,
            take_profit_pct=body.take_profit_pct,
            run_immediately=body.run_immediately,
            max_allocation_usdt=body.max_allocation_usdt,
            skip_if_rsi_above=body.skip_if_rsi_above,
            condition_tf=body.condition_tf,
            pause_drawdown_pct=body.pause_drawdown_pct,
            tp_on=body.tp_on,
            sl_on=body.sl_on,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/dca/run")
def dca_run():
    try:
        return run_due_dca_bots()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/dca/{bot_id}/active")
def dca_active(bot_id: int, active: bool = True):
    try:
        return set_dca_active(bot_id, active)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.delete("/api/dca/{bot_id}")
def dca_delete(bot_id: int):
    return delete_dca_bot(bot_id)


@app.post("/api/trailing")
def trailing_enable(body: TrailIn):
    try:
        return enable_trailing_on_position(body.symbol, body.trail_pct)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/live/checklist")
def live_checklist():
    """One-click readiness check before LIVE. See LIVE_GO_LIVE.md for full steps."""
    from app.safety import LIVE_MAX_NOTIONAL_USD, LIVE_MIN_NOTIONAL_USD, live_ready_report

    w = get_wallet()
    keys = {k["exchange_id"] for k in list_exchange_keys()}
    sess = get_session()
    report = live_ready_report()
    steps = []
    steps.append({"id": "wallet", "ok": bool(w), "label": "Wallet connected"})
    steps.append(
        {
            "id": "exchange_wallet",
            "ok": bool(w and w.get("can_live")),
            "label": "Wallet supports LIVE (xPortal guided sign, or Binance/Bybit/Kraken API)",
        }
    )
    prov = (w or {}).get("provider")
    if prov == "xportal":
        steps.append(
            {
                "id": "api_key",
                "ok": bool(w and str(w.get("address") or "").startswith("erd1")),
                "label": "xPortal erd1 address connected (guided LIVE — you sign swaps)",
            }
        )
    else:
        steps.append(
            {
                "id": "api_key",
                "ok": bool(prov and prov in keys),
                "label": f"Trade-only API key saved for {prov or 'exchange'}",
            }
        )
    steps.append(
        {
            "id": "withdraw_off",
            "ok": True,
            "label": "You confirmed withdrawals DISABLED on the key (manual)",
        }
    )
    steps.append(
        {
            "id": "live_flag",
            "ok": bool(sess.get("live_enabled")),
            "label": "LIVE toggle enabled (typed LIVE)",
        }
    )
    steps.append(
        {
            "id": "limits",
            "ok": True,
            "label": f"LIVE size caps: min ${LIVE_MIN_NOTIONAL_USD:.0f} / max ${LIVE_MAX_NOTIONAL_USD:.0f} per order",
        }
    )
    steps.append(
        {
            "id": "dca_paper",
            "ok": True,
            "label": "DCA bots stay PAPER-only even if LIVE is on (safety)",
        }
    )
    steps.append(
        {
            "id": "risk",
            "ok": True,
            "label": "Start tiny; paper first if unsure",
        }
    )
    steps.append(
        {
            "id": "guide",
            "ok": True,
            "label": "Read LIVE_GO_LIVE.md for full go-live steps",
        }
    )
    if w and w.get("provider") == "xportal":
        steps.append(
            {
                "id": "xportal_note",
                "ok": True,
                "label": "xPortal: on-chain balances OK; LIVE swaps need CEX API today",
            }
        )
    ready = all(
        s["ok"]
        for s in steps
        if s["id"] not in ("withdraw_off", "risk", "guide", "xportal_note", "limits", "dca_paper")
    )
    return {
        "ready": ready,
        "live_enabled": sess.get("live_enabled"),
        "safety": report,
        "steps": steps,
        "guide": "LIVE_GO_LIVE.md",
        "xportal": xportal_support_info() if (w and w.get("provider") == "xportal") else None,
    }


@app.get("/api/safety")
def safety_status():
    from app.safety import live_ready_report

    return live_ready_report()


@app.get("/api/xportal/support")
def xportal_support():
    return xportal_support_info()


@app.post("/api/code-review")
def code_review_run():
    """App-writing bot: scan code for robustness/efficiency; writes CODE_REVIEW.md."""
    return run_code_review()


@app.post("/api/ui-review")
def ui_review_run():
    """UI specialist bot: scores UX, proposes redesign; writes UI_SPECIALIST_REPORT.md."""
    return run_ui_specialist()


@app.get("/api/session")
def session_get():
    return {**get_session(), "wallet": get_wallet(), "symbols": symbol_list_for_quote()}


@app.post("/api/session/quote")
def session_quote(body: QuoteIn):
    try:
        return {**set_quote_asset(body.quote_asset), "symbols": symbol_list_for_quote(body.quote_asset)}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/session/live")
def session_live(body: LiveIn):
    try:
        return set_live_enabled(body.enabled, body.confirm_text)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------- Dashboard ----------
@app.get("/api/dashboard")
def dashboard():
    return dashboard_summary()


@app.get("/api/status")
def status():
    s = get_settings()
    dash = dashboard_summary()
    with get_db() as conn:
        last_research = row_to_dict(
            conn.execute(
                "SELECT id, created_at, regime, summary FROM research_runs ORDER BY id DESC LIMIT 1"
            ).fetchone()
        )
        last_cycle = row_to_dict(
            conn.execute("SELECT * FROM cycle_logs ORDER BY id DESC LIMIT 1").fetchone()
        )
    return {
        "mode": s.trading_mode,
        "has_xai": s.has_xai,
        "portfolio": dash.get("portfolio"),
        "positions": dash.get("active_trades"),
        "wallet": dash.get("wallet"),
        "last_cycle": last_cycle,
        "last_research": last_research,
        "risk": {
            "max_position_pct": s.max_position_pct,
            "max_open_positions": s.max_open_positions,
            "daily_loss_limit_pct": s.daily_loss_limit_pct,
            "min_confidence": s.min_confidence,
        },
        "stats": dash.get("stats"),
    }


# ---------- Market / research / arb ----------
@app.get("/api/market")
def market():
    symbols = symbol_list_for_quote()
    tickers = enrich_with_indicators(fetch_tickers(symbols))
    return {"symbols": symbols, "tickers": tickers, "quote": get_session().get("quote_asset")}


@app.get("/api/market/chart")
def market_chart(symbol: str = "BTC/USDT", range: str = "1w", interval: str | None = None, limit: int = 48):
    """Interactive history: range=1d|1w|1m|3m|6m|1y|all (preferred) or legacy interval/limit."""
    from app.market import fetch_chart, fetch_klines

    if "/" not in symbol:
        q = get_session().get("quote_asset") or "USDT"
        symbol = f"{symbol}/{q}"
    # Prefer range mode for full history windows
    if range or not interval:
        return fetch_chart(symbol, range_key=range or "1w")
    klines = fetch_klines(symbol, interval=interval or "1h", limit=max(10, min(limit, 1000)))
    closes = [k["close"] for k in klines]
    return {
        "symbol": symbol,
        "interval": interval,
        "closes": closes,
        "times": [k.get("time") for k in klines],
        "last": closes[-1] if closes else None,
        "change_pct": round((closes[-1] / closes[0] - 1) * 100, 3) if len(closes) > 1 else 0,
    }


@app.post("/api/research")
def research():
    s = get_settings()
    tickers = enrich_with_indicators(fetch_tickers(s.symbol_list))
    return run_research(tickers)


@app.post("/api/arbitrage/scan")
def arb_scan():
    return scan_arbitrage()


@app.get("/api/cross/venues")
def cross_venues():
    return list_cross_venues()


@app.get("/api/cross/history")
def cross_history(limit: int = 30):
    return list_cross_trades(limit)


@app.post("/api/cross/preview")
def cross_preview(body: CrossTradeIn):
    try:
        return preview_cross_trade(
            symbol=body.symbol,
            buy_venue=body.buy_venue,
            sell_venue=body.sell_venue,
            amount_quote=body.amount_quote,
            fee_pct_each=body.fee_pct_each,
            slippage_pct=body.slippage_pct,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/cross/execute")
def cross_execute(body: CrossTradeIn):
    """Buy on exchange 1, sell on exchange 2 (paper or LIVE dual-key)."""
    try:
        return execute_cross_trade(
            symbol=body.symbol,
            buy_venue=body.buy_venue,
            sell_venue=body.sell_venue,
            amount_quote=body.amount_quote,
            fee_pct_each=body.fee_pct_each,
            slippage_pct=body.slippage_pct,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/ideas")
@app.post("/api/propose")
@app.post("/api/run-cycle")
def ideas():
    """Build trade + arb ideas for the connected wallet (approve manually)."""
    try:
        return build_money_ideas()
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/proposals/pending")
def proposals_pending():
    p = get_pending_proposal()
    if not p:
        return {"empty": True, "hint": "Connect wallet, then Get money ideas."}
    return p


@app.get("/api/proposals")
def proposals_list_api():
    return list_proposals()


@app.get("/api/proposals/{proposal_id}")
def proposals_get(proposal_id: str):
    p = get_proposal(proposal_id)
    if not p:
        raise HTTPException(status_code=404, detail="Proposal not found")
    return p


@app.post("/api/proposals/{proposal_id}/execute")
def proposals_execute(proposal_id: str, body: ExecuteIn):
    try:
        overrides = [o.model_dump() for o in (body.overrides or [])]
        ids = list(body.selected_ids or [])
        for o in overrides:
            if o.get("id") and o["id"] not in ids:
                ids.append(o["id"])
        return execute_selected(proposal_id, ids, overrides)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/trade/manual")
def trade_manual(body: ManualTradeIn):
    """Place a fully manual practice bet with your amount, SL, TP, slippage."""
    try:
        return place_manual_trade(
            symbol=body.symbol,
            action=body.action,
            amount_usdt=body.amount_usdt,
            stop_loss_pct=body.stop_loss_pct,
            take_profit_pct=body.take_profit_pct,
            slippage_pct=body.slippage_pct,
            rationale=body.rationale,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.post("/api/trade/preview")
def trade_preview(body: PreviewIn):
    """Live ticket preview: entry with slip, stop, target, risk from wallet size."""
    s = get_settings()
    dash = dashboard_summary()
    equity = float((dash.get("portfolio") or {}).get("equity") or s.starting_equity)
    cash = float((dash.get("portfolio") or {}).get("cash") or equity)
    symbol = body.symbol if "/" in body.symbol else f"{body.symbol}/USDT"
    price = body.price
    if not price:
        try:
            tickers = enrich_with_indicators(fetch_tickers([symbol] if symbol else s.symbol_list))
            price = next((t["price"] for t in tickers if t["symbol"] == symbol), None)
            if not price and tickers:
                price = tickers[0]["price"]
                symbol = tickers[0]["symbol"]
        except Exception:
            price = 0
    price = float(price or 0)
    size_pct = (body.amount_usdt / equity) if equity > 0 else 0
    sizing = size_from_wallet(equity, cash, size_pct, s.max_position_pct)
    detail = levels(
        action=body.action,
        entry=price,
        stop_loss_pct=body.stop_loss_pct,
        take_profit_pct=body.take_profit_pct,
        slippage_pct=body.slippage_pct,
    )
    return {
        "symbol": symbol,
        "wallet_equity": equity,
        "wallet_cash": cash,
        **sizing,
        **detail,
        "risk_usdt": round(sizing["amount_usdt"] * body.stop_loss_pct, 2),
        "reward_usdt": round(sizing["amount_usdt"] * body.take_profit_pct, 2),
        "trade_summary": (
            f"{body.action.upper()} {sizing['amount_usdt']} USDT {symbol} "
            f"@ {detail['entry_price_est']} | SL {detail['stop_loss_price']} "
            f"(-{body.stop_loss_pct*100:.1f}%) | TP {detail['take_profit_price']} "
            f"(+{body.take_profit_pct*100:.1f}%) | R:R {detail['risk_reward']}"
        ),
    }


@app.post("/api/proposals/{proposal_id}/reject")
def proposals_reject(proposal_id: str):
    try:
        return reject_proposal(proposal_id)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


# ---------- Portfolio tables ----------
@app.get("/api/positions")
def positions():
    with get_db() as conn:
        return rows_to_list(conn.execute("SELECT * FROM positions ORDER BY opened_at DESC").fetchall())


@app.get("/api/bets")
def bets(limit: int = 50):
    limit = max(1, min(limit, 200))
    with get_db() as conn:
        return rows_to_list(
            conn.execute("SELECT * FROM bets ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
        )


@app.get("/api/strategies")
def strategies():
    with get_db() as conn:
        return rows_to_list(
            conn.execute("SELECT * FROM strategies ORDER BY score DESC, total_pnl DESC").fetchall()
        )


@app.get("/api/equity")
def equity(limit: int = 100):
    limit = max(1, min(limit, 500))
    with get_db() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT * FROM equity_snapshots ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        )


@app.get("/api/cycles")
def cycles(limit: int = 20):
    limit = max(1, min(limit, 100))
    with get_db() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT id, created_at, status, message FROM cycle_logs ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
        )


# ---------- Reports / feedback / settings ----------
@app.post("/api/reports/generate")
def reports_generate(body: ReportIn | None = None):
    body = body or ReportIn()
    return generate_daily_report(report_date=body.report_date, use_grok=body.use_grok)


@app.get("/api/reports")
def reports_list_api():
    return list_reports()


@app.get("/api/reports/{report_date}")
def reports_get(report_date: str):
    r = get_report(report_date)
    if not r:
        raise HTTPException(status_code=404, detail="Report not found")
    return r


@app.post("/api/customer-feedback")
def customer_feedback_run(body: FeedbackIn | None = None):
    body = body or FeedbackIn()
    try:
        return run_customer_review(use_grok=body.use_grok)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@app.get("/api/customer-feedback/latest")
def customer_feedback_latest():
    fb = latest_feedback()
    if not fb:
        return {"empty": True}
    return fb


@app.get("/api/customer-feedback")
def customer_feedback_list():
    return list_feedback()


@app.get("/api/settings")
def settings_get():
    s = get_settings()
    return {
        "mode": s.trading_mode,
        "has_xai": s.has_xai,
        "xai_key_masked": mask_key(s.xai_api_key) if s.has_xai else "(not set)",
        "xai_model": s.xai_model,
        "how_to_get_key": "https://console.x.ai",
    }


@app.post("/api/settings/xai-key")
def settings_xai_key(body: XaiKeyIn):
    try:
        return save_xai_api_key(body.api_key)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/keys")
def keys_list():
    return list_exchange_keys()


@app.post("/api/keys")
def keys_save(body: KeyIn):
    try:
        save_exchange_keys(
            exchange_id=body.exchange_id,
            api_key=body.api_key,
            api_secret=body.api_secret,
            passphrase=body.passphrase,
            label=body.label,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"ok": True, "exchange_id": body.exchange_id.lower()}


@app.post("/api/app/stop")
def app_stop():
    def _die() -> None:
        import time

        time.sleep(0.35)
        os._exit(0)

    threading.Thread(target=_die, daemon=True).start()
    return {"ok": True, "message": "Stopping…"}


@app.get("/api/help/grok-api")
def help_grok_api():
    return {
        "title": "Grok API for this app",
        "recommendation": {
            "choose": "Smallest developer API credit pack (~$5) at console.x.ai",
            "why": "SuperGrok chat (~$30) is separate. This app needs API credits.",
        },
        "important_difference": {
            "chat_subscription": "SuperGrok chat ≠ this app's brain.",
            "developer_api": "console.x.ai prepaid credits power trade/arb ideas.",
        },
        "for_this_app": [
            "Smarter trade + arb proposals",
            "Better daily reports",
            "Still practice until you approve",
        ],
        "without_key": ["Demo rules + arb scanner still work offline"],
        "token_costs_approx": {
            "model_we_use": "grok-4.5",
            "one_strategy_cycle_rough": "often < $0.05–$0.20",
            "docs": "https://docs.x.ai/developers/pricing",
            "console": "https://console.x.ai",
        },
        "steps": [
            "1. console.x.ai → small credit top-up",
            "2. Create API key",
            "3. Paste under Connect Grok in app",
        ],
    }


@app.get("/api/help/wallets")
def help_wallets():
    return {
        "title": "Connecting wallets safely",
        "never": [
            "Seed phrases / recovery words (12 or 24)",
            "MetaMask or xPortal login passwords",
            "Private keys",
        ],
        "ok": [
            "Demo wallet (offline practice) — start here",
            "Public address only (0x… or erd1…) as a label",
            "Exchange API key with trading ON and withdrawals OFF",
        ],
        "reality_check": (
            "True cross-exchange arbitrage needs balances on both venues. "
            "This app finds gaps and lets you practice paper entries safely. "
            "Live on-chain signing (WalletConnect) is a later step."
        ),
    }
