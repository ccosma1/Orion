# Security audit — Orion batch (timeframe plan + bag-aware DCA)

**Date:** 2026-08-15  
**Scope:** Audit only. No code was changed.  
**App:** `C:\Users\calle\Desktop\projects\grok-crypto-trader`  
**Focus:** `app/dca_bot.py`, `app/cycle.py`, `app/ideas.py`, `app/ai_strategy.py`, `app/timeframe_plan.py`, `app/main.py` (`DcaCreateIn`), `app/static/app.js` (new UI), `app/broker.py` (meta merge), `app/manual_trade.py`, `app/execute_path.py` (DCA calls it via `place_manual_trade`).

---

## Verdict

| Question | Result |
|----------|--------|
| Silent **CEX market buy** from scheduled DCA? | **No.** CEX auto-DCA sets `force_paper=True`. |
| Silent **xPortal chain spend** from scheduled DCA? | **No.** xPortal LIVE only inserts a guided intent + swap URL. User must sign in the wallet. |
| Silent **CEX market sell** from this batch? | **Yes, if LIVE is already on.** Whole-bag SL/TP is written onto the shared `positions` row; the existing SL/TP engine closes **without** `force_paper`. |
| Grok JSON can flip a trade to unattended LIVE CEX? | **No.** Action is remapped + risk-gated; LIVE still requires session flag + user Start. |
| SQL injection in this batch? | **No.** Writes use bound parameters. |
| Push? | **Wait** on finding **H-1** (paper-advertised DCA can still LIVE-sell via bag levels). |

---

## Positive observations

- **Paper-only CEX auto-DCA buys.** `run_due_dca_bots` sets `force_paper=not xportal_live`. Only xPortal + live session takes the guided-intent path; Binance/Bybit/Kraken auto-buys stay on the paper ledger.
- **xPortal path is guided, not an auto-swap.** `create_trade_intent` stores a URL and `pending_user_sign`. No seed, no unsigned broadcast.
- **Whole-bag close inside the DCA runner is paper-forced.** `_maybe_close_bag` always passes `force_paper=True`.
- **No silent short→buy.** `resolve_spot_action` maps `sell`/`short` to `close` only when a long is held; otherwise it returns `no_short_paper_spot` and the card is not selectable. Re-checked at execute time. Covered by `tests/test_timeframe_and_dca.py`.
- **Grok cannot set execution mode.** `execute_selected` / `place_manual_trade` ignore extra JSON keys such as `mode` or `force_paper`. Unknown actions fail `validate_decision`. Size is clipped by `max_position_pct` and cash.
- **SQL is parameterized.** `_patch_bot` builds `SET` from a hardcoded column list and binds values. Bot lookups use `id = ?`.
- **Skip-RSI API field is bounded.** `DcaCreateIn.skip_if_rsi_above` is `ge=1, le=100`. Skip does not increment `total_spent`.
- **Public DCA payload always stamps `paper: True`.** Table badge is a hard-coded PAPER chip, not a Grok/user field.
- **UI preview uses `textContent`.** Form preview and toasts do not interpret HTML.

---

## Findings

### [H-1] Whole-bag SL/TP write-through can LIVE-sell on CEX

- **Severity:** high
- **Location:** `app/dca_bot.py:370-389` (`_sync_bag_levels`), `app/dca_bot.py:554`; consuming path `app/sl_tp_engine.py:35-46` (`run_close` with no `force_paper`)
- **Impact:** After a paper DCA fill, `_sync_bag_levels` overwrites `stop_loss_price` / `take_profit_price` on the **shared** `positions` row for that symbol. The 20s `/api/wallet/check-levels` loop then auto-closes any hit **without** `force_paper`. If the user has typed LIVE and connected a CEX key, that is a real `market_sell_all_base` of `pos["qty"]` — including inventory that was never a live DCA buy (same-symbol idea card, or a coincidental exchange balance matching paper qty). Product copy says CEX auto-DCA stays paper; the bag-level feature breaks that isolation on the **close** path.
- **Remediation:** Stamp bag meta `mode=paper` / `dca_paper=1` and make `check_and_close_levels` pass `force_paper=True` when the position (or its DCA origin) is paper. Do not copy bag SL/TP onto a row whose meta `mode` is `live`. Optionally keep bag exits only inside `_maybe_close_bag` (already paper-forced).

### [M-1] Concurrent `run_due_dca_bots` can double-fill

- **Severity:** medium
- **Location:** `app/dca_bot.py:436-573`; triggers `app/static/app.js:2153-2156` (every ~30s), `app/static/app.js:1991-1995`, `app/dca_bot.py:307-308`, `scripts/run_dca_due.ps1`
- **Impact:** Due bots are selected, then bought, then `next_run_at` / `total_spent` are patched in later transactions. Two overlapping `/api/dca/run` calls (UI poll + “Run due now” + Task Scheduler hitting the same API) can both pass the cap/RSI guards and both `place_manual_trade`. Paper cash is spent twice. On xPortal LIVE this creates **two** guided intents the user could sign. CEX is still `force_paper` on the buy, so this is not a silent CEX buy.
- **Remediation:** Claim the run first (`UPDATE … SET next_run_at=? WHERE id=? AND next_run_at<=? AND active=1`; skip if `rowcount==0`). Increment `total_spent` in the same claim or after a successful fill using the **actual** notional.

### [M-2] Skip-RSI fail-open buys when the condition feed errors

- **Severity:** medium
- **Location:** `app/dca_bot.py:186-191`, `app/dca_bot.py:491-504`, `app/dca_bot.py:208-212`
- **Impact:** Empty klines return RSI `50.0` (usually below the default skip of 70). A thrown fetch sets `rsi=None`, and the guard only skips when `rsi is not None`. A Binance blip or a bad `condition_tf` therefore **buys** instead of skipping. Combined with H-1, that buy also restamps bag SL/TP.
- **Remediation:** On RSI fetch failure, `skip` (or `pause`) with reason `rsi_unavailable`. Do not substitute 50. Allowlist `condition_tf` to `1d|4h|1h`.

### [M-3] `max_allocation_usdt` / `amount_quote` / bot count unbounded

- **Severity:** medium
- **Location:** `app/main.py:188-201` (`DcaCreateIn`); `app/dca_bot.py:85-119`, `app/dca_bot.py:248-252`
- **Impact:** API has `gt=0` on amount (create only enforces `>= 1`) and **no** `le=` on `max_allocation_usdt`. `dca_policy` will persist a huge cap. Each fill is still clipped by `max_position_pct` and cash, and CEX buys stay paper, so this is not an unbounded live CEX drain. It can still exhaust the paper book, spawn many hourly bots (no row limit), and on xPortal LIVE enqueue a stack of `$250`-clipped intents. Localhost has no auth; a same-browser page can POST `/api/dca`.
- **Remediation:** Add `le=` on amount and cap (e.g. amount `<=` live max or equity, cap `<=` amount × 24 or a hard USD ceiling). Reject `cap < amount`. Cap active bots (e.g. 10). Keep skip-RSI bounds as they are.

### [M-4] Grok / skip-reason strings interpolated into `innerHTML`

- **Severity:** medium
- **Location:** `app/static/app.js:478-507` (idea card `rationale` / `trade_summary`), `app/static/app.js:576-590` (`confirm_sentence` / `expected_hold`), `app/static/app.js:2030-2038` (`last_skip_reason`, `symbol`, `schedule_label`), `app/static/app.js:1080` (alert title/body), `app/timeframe_plan.py:150-163`, `app/dca_bot.py:563-571`
- **Impact:** Horizon label and signal TF are normalized to allowlists (safe). `expected_hold`, `rationale`, Grok `symbol` if it has no `/`, and `last_skip_reason` (`error: {exc}`) are not. A hostile Grok payload or a crafted `POST /api/dca` symbol such as `<img src=x onerror=…>/USDT` executes in the desktop WebView when the card, confirm modal, DCA table, or alert list renders. App binds `127.0.0.1` only; this is still XSS in the trading UI (session, LIVE toggle, key-entry DOM).
- **Remediation:** One `escapeHtml()` (or `textContent` / `createElement`) for every model/user string. Keep `confirm_sentence` as text, not HTML. Sanitize `last_skip_reason` to a small enum (`cap`, `rsi`, `drawdown`, `error`) before persist.

### [M-5] Whole-bag close / level sync shares one position row per symbol

- **Severity:** medium
- **Location:** `app/dca_bot.py:363-416`, `app/broker.py:134-163`
- **Impact:** Positions are unique on `symbol`. A bag TP/SL or `_maybe_close_bag` acts on the **entire** long, including a user-approved idea (possibly LIVE) that was averaged with paper DCA. `_maybe_close_bag` is paper-forced, so a mixed bag can close the **ledger** and leave the CEX/xPortal inventory open (divergence). `_sync_bag_levels` can also overwrite the ticket SL/TP the user confirmed.
- **Remediation:** Tag DCA fills in meta (`dca_bot_id`). Only rewrite SL/TP when the row is DCA-only. If a live row exists for that symbol, refuse bag overlay or open a separate paper bag (if you add that later). Do not demand a new position model this week — a meta guard is enough.

### [L-1] Wallet address sent to Grok in money-ideas

- **Severity:** low
- **Location:** `app/ideas.py:58-63`, `app/ai_strategy.py:164`
- **Impact:** `propose_strategy` receives `wallet.address`, provider, and `balance_usdt`. Not an API key or seed, but it links a public address to the xAI request. `cycle.py` already omits the address.
- **Remediation:** Send provider + equity/cash only, same shape as `cycle.propose_cycle`.

### [L-2] `condition_tf` is an unconstrained string passed to Binance klines

- **Severity:** low
- **Location:** `app/main.py:198`; `app/dca_bot.py:467`, `app/dca_bot.py:492`; `app/market.py:87-101`
- **Impact:** Interval is a query parameter (no path injection / SSRF). Invalid values fail the fetch and, with M-2, fail **open** into a buy. UI select is `1d|4h|1h`; API is not.
- **Remediation:** Pydantic `Literal["1d","4h","1h"]` (or the same allowlist `timeframe_plan` already uses).

### [L-3] Meta merge keeps prior `live_order` / swap fields on a paper add

- **Severity:** low
- **Location:** `app/broker.py:131-163`
- **Impact:** Averaging a paper DCA buy into an existing live row copies `live_order`, `live_order_id`, `swap_url` forward. CCXT order objects are not API secrets, but the row then looks live in the UI and makes H-1 / M-5 easier to misread. Timeframe fields are preserved on purpose (good).
- **Remediation:** When merging, drop or namespace execution keys (`live_order`, `live_order_id`, `xportal_intent_id`) unless the new ticket is also live.

### [L-4] Exception text stored as skip reason

- **Severity:** low
- **Location:** `app/dca_bot.py:563-571`
- **Impact:** `last_skip_reason = f"error: {exc}"` can include HTTP bodies, file paths, or exchange messages. That string is listed in the DCA table (M-4) and alerts. Not a key leak from this path (`place_manual_trade` rationale is a fixed DCA sentence).
- **Remediation:** Store `error` plus a short class/reason; log the full exception server-side only.

### [I-1] `DCA_FORCE_PAPER` is not what the runner uses

- **Severity:** informational
- **Location:** `app/safety.py:21`, `app/safety.py:103`; `app/dca_bot.py:527-544`
- **Impact:** Checklist reports `dca_forced_paper` from the constant, but execution allows xPortal guided LIVE. The constant does **not** wrap CEX (the explicit `force_paper=not xportal_live` does). Easy to “fix” the wrong layer later.
- **Remediation:** Have the runner call one helper (`dca_force_paper(wallet)`) used by both the checklist and `run_due_dca_bots`.

### [I-2] Grok extra JSON cannot become a live-dangerous action by itself

- **Severity:** informational
- **Location:** `app/ai_strategy.py:191-201`; `app/cycle.py:18-25`, `app/cycle.py:376-451`; `app/ideas.py:114-122`; `app/risk.py:50-63`
- **Impact:** Extra keys survive `attach_timeframe_plan(**cand)` inside `call_grok`, but `cycle` / `ideas` copy a fixed field list. `sell`/`short` never become a silent buy. `hold` and unknown actions are not executable. LIVE still needs `is_live_session()` and a user Start. Residual risk is XSS (M-4) and user-approved LIVE, not a Grok-only spend.

---

## Checks that passed (this batch)

| Check | Notes |
|-------|--------|
| Silent CEX **buy** from DCA | Forced paper unless xPortal guided intent |
| xPortal auto-broadcast | Intent + URL only |
| Short as silent buy | Blocked at propose + execute |
| SQL injection | Bound parameters; SET list is static |
| Secrets in DCA rationale / confirm sentence | Fixed strings / plan fields; no keys |
| Grok sets `mode=live` / `force_paper=false` | Ignored by executor |
| Skip does not increment `total_spent` | Tested |
| Cap pause | Tested; still TOCTOU under concurrency (M-1) |

---

## Push recommendation

**Wait on H-1.** A one-file guard on `check_and_close_levels` / `_sync_bag_levels` (honor paper mode; do not overlay bag levels onto a live row) is enough — not a rewrite.

M-1 through M-5 should be fixed in the same or next batch; they do not silently market-buy on a CEX.

**Severity counts:** 0 critical · **1 high** · **5 medium** · **4 low** · **2 informational**
