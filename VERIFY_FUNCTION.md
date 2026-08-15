# VERIFY_FUNCTION — timeframe / sell / vanish / DCA

**App:** `C:\Users\calle\Desktop\projects\grok-crypto-trader`  
**Date:** 2026-08-15  
**Scope:** this batch’s 8 acceptance items (not the full gap-report backlog).

## What I did

- Read `CUSTOMER_GAP_REPORT.md`, `IMPLEMENTATION_SUMMARY.md`, and the listed implementation files (`timeframe_plan.py`, `cycle.py` resolve+execute, `dca_bot.py` create/`run_due`, `ideas.py` sell remap, `positions_live.py`, `trade_card.py`, `static/app.js` `renderIdeas`/`refreshDca`/pos table, `static/index.html` headers/form).
- Ran pytest from the project root with `PYTHONPATH` set, using `.venv`.
- Ran `git status` / `git diff --stat` / `git ls-files` / `git check-ignore` for `.env`.
- Traced sell → execute and position-meta write paths. Did **not** click the UI.

## Tests

```
cd C:\Users\calle\Desktop\projects\grok-crypto-trader
$env:PYTHONPATH = (Get-Location).Path
.\.venv\Scripts\python.exe -m pytest tests -q
```

**Result: 15 passed in 33.00s.** Matches `IMPLEMENTATION_SUMMARY.md`.

## Git / secrets

- Branch `main`, dirty working tree (expected uncommitted batch).
- Diff: 13 modified files, +901/−129. Untracked: `app/timeframe_plan.py`, `tests/test_timeframe_and_dca.py`, plus the two summary markdowns.
- `.env` exists locally (609 bytes) and is **gitignored** (`.gitignore:2:.env`).
- Tracked: `.env.example` only. `git log -- .env` is empty. **No `.env` committed.**

---

## Acceptance

### 1. Selectable buy/close cards have non-blank plan fields — PASS

`attach_timeframe_plan()` always fills `horizon`, `horizon_label`, `signal_tf`, `expected_hold`, `invalidation_bars`, `invalidation_at`, `plan_chip` (plus confirm sentence). Defaults never empty; empty/unknown horizon falls back to swing 4h.

Wired on both idea paths:

- `ideas.py` → `enrich_candidate()` → `attach_timeframe_plan()`
- `cycle.py` `propose_cycle()` → `attach_timeframe_plan()`
- Rule fallback and Grok parse also attach the plan

`test_timeframe_defaults_never_blank` asserts every `PLAN_FIELDS` key is non-blank, including `plan_chip` and `invalidation_at`.

### 2. Confirm sentence includes TF + hold + invalidation — PASS

Backend `confirm_sentence()`:

`BTC LONG · Swing 4h · hold 1–5d · dead if 4h close beyond SL or after <ISO>`

`startSelected()` paints that via `confirmLine(c)` (uses `c.confirm_sentence` when present; same shape as fallback). Side labels are **LONG BUY** / **CLOSE LONG** / **STAY FLAT**.

### 3. Sell without long is not executed as a buy — PASS

`resolve_spot_action("sell"|"short", None)` → `("sell"|"short", "no_short_paper_spot")`.  
Held long → remaps to `close`.

`ideas.py` / `propose_cycle()`: skip_reason cards are `selectable=False` with “No short — paper spot desk. Stay flat.”

`execute_selected()` re-resolves against live holdings and **returns skipped** on `skip_reason` before `run_buy`. Only `action == "close"` closes; everything else that survives is a buy. A sell with no long cannot reach `run_buy`.

`test_sell_without_position_is_not_executed_as_buy` covers the resolver. Execute wiring inspected in source (no execute integration test; see residuals).

### 4. Position enrichment exposes plan + SL + TP — PASS

`execute_selected` stores `plan_slice(cand)` plus `stop_loss_price` / `take_profit_price` in position `meta_json`. Broker average-up keeps earlier plan keys if the new ticket omits them.

`enrich_open_positions()` (used by `wallet.dashboard_summary` → `active_trades`) exposes `horizon`, `horizon_label`, `signal_tf`, `plan_label`, `expected_hold`, invalidation fields, `stop_loss_price`, `take_profit_price`.

### 5. DCA: cap pause, RSI skip does not spend, preview, paper — PASS

- Cap: `evaluate_dca_guards` → `pause` / `reason=cap`; `run_due` sets `active=0`, does not increment `total_spent`. Tested.
- RSI skip: skip advances `next_run_at`, writes `last_skip_reason`, **does not** add spent or increment `runs`. Tested (`rsi=82` → `total_spent==0`).
- Preview: `build_dca_preview` returns `fills_max`, `spent_cap`, `skip_rule`, `tp_note`, `sentence`. Create + `_public_dca` include it. Client `paintDcaPreview()` matches the customer sentence.
- Paper flag: `dca_policy` / `_public_dca` set `paper: True`; table always renders `chip-paper` **PAPER**. Auto-DCA stays `force_paper` except xPortal guided.

### 6. UI surfaces — PASS (code review, not clicked)

- Idea cards: source chip, `Scalp/Intraday/Swing/Position · TF` chip, Signal TF / Hold / Invalidates rows.
- `#dcaForm`: max allocation $, skip RSI, condition TF, pause DD %, TP/SL on whole bag vs each buy. Client preview line present.
- `#posTable` headers: Coin, Live, P&L, %, **Plan**, **SL**, **TP**, Result, actions. Row click loads chart + that row’s SL/TP.
- Countdown helper: `formatCountdown()` + `paintDcaCountdown()` on a 30s tick (`Next in Hh Mm` / `Due now` / `Paused`).

### 7. Tests pass — PASS

15 passed, 0 failed.

### 8. No `.env` committed — PASS

Local `.env` ignored; never in git history. `.env.example` is the only env file tracked.

---

## Residuals (not this batch’s fail bar)

- Position **row** does not show invalidation countdown (API has the fields; table is Plan/SL/TP only). Gap-report P0-vanish asked for it; this batch’s item 4/6 do not.
- No `max_allocation_pct_cash` or `paper_only` checkbox (paper is forced). Form still has the new bag fields this batch asked for.
- `place_manual_trade` still `run_buy`s any non-close action. Quick-trade UI is Buy/Close only; idea execute does **not** use this path.
- No integration test that `execute_selected` itself rejects a crafted sell id (resolver + skip branch are correct in source).

## What I did NOT verify

- **Browser click-through:** Best ideas render, confirm modal text, chart TF jump, position-row click, DCA form submit, countdown tick color, PAPER chip on a live table.
- Live Grok responses (defaults still stamp a plan if the model omits fields).
- Whole-bag TP/SL against a real multi-fill bag in the running app (code path exists: `_sync_bag_levels` + `_maybe_close_bag`).

---

VERDICT: PASS

Fix list: none for this batch’s 8 items.
