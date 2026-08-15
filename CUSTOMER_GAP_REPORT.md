## Improvement delta — 2026-08-15 — batch 1 (timeframe + bag DCA)

### Shipped
- Every idea card has horizon chip, signal TF, hold, invalidation (N bars + clock). Rule vs Grok labeled.
- Sell without a long is **not** a buy. Confirm says LONG BUY / CLOSE LONG.
- Open position keeps Plan + SL + TP; click row loads that chart.
- DCA: cap, skip RSI, pause on bag drawdown, whole-bag TP, countdown, PAPER badge, remaining / fills left.
- Security follow-up: paper bag SL/TP no longer writes onto LIVE positions; auto-close of paper/DCA bags stays paper; RSI feed failure skips instead of buying.

### Still missing (customer)
- Trailing stop is still a `prompt()` (P1-trail)
- Backtest still does not replay *this* idea / *this* DCA (P1-backtest)
- Alerts still a diary, not TF conditions (P1-alerts)
- Quick trade still thin (P1-manual)

### Score change
| Dimension | Before | After | Notes |
|---|---|---|---|
| Idea plan / timeframe | 2/10 | 8/10 | Plan is on the card and survives Start |
| Short honesty | 2/10 | 8/10 | No silent buy |
| DCA bot | 3/10 | 7/10 | Bag cap/skip/TP; still PC-on paper |
| Overall (Alex) | 6.5/10 | ~7.6/10 | Ready for paper use; not LIVE-sized bags yet |

# Orion customer gap report — trade timeframes & DCA
**Persona:** Alex (careful retail)
**Date:** 2026-08-15

Compared against: **Binance** (order ticket + chart TF), **Coinbase** (plain-language plan), **3Commas** (DCA as a real bot), **TradingView** (signal lives on a candle timeframe).

## Customer verdict

Orion is a trustworthy **paper-first approve desk**, not a complete trading plan. Idea cards already give me size, SL%, TP%, R:R, and a one-line rationale — then they go silent on the one thing I need before I click Start: **how long is this trade and on which chart?** A 2% stop on a 15-minute scalp is a different animal from a 2% stop on a weekly swing. The DCA tab is an honest scheduled buy (coin, $ amount, hourly/daily/weekly/monthly, per-buy SL/TP, pause/delete). That is not a 3Commas bot. I would keep LIVE tiny and would not size a real bag until every long/short card shows a timeframe plan and DCA can cap, skip, and manage the **whole bag**. Previous 10/10 customer notes over-score polish; this is about **6.5/10** for a careful retail user.

## What I can do today

- Connect Demo / xPortal / CEX and see total est., free cash, open P&L, mode on a sticky strip.
- Press **Best ideas** and get wallet-sized cards: coin, buy/sell/hold/close, confidence, entry, stop, target, risk $, reward $, R:R.
- Edit **Amount / SL% / TP% / Slip%** on each card, tick, confirm paper or type-LIVE, get a receipt.
- Manual **Quick trade**: coin, Buy or Close, $, SL%, TP%, slip — Preview is a text ticket.
- Open positions: live price, P&L, % , winning/losing, **Trail** (browser prompt for %), **Close**.
- Chart ranges 1D–ALL with RSI/volume toggles; SL/TP lines only if I just started a trade.
- DCA: symbol, USDT per buy, schedule (hourly/daily/weekly/monthly/custom hours), SL%, TP%, **Start**, **Run due now**, table of runs / spent / next ISO time, Pause / Resume / Del.
- Honest copy: *“Only runs while Orion is open.”* CEX auto-DCA forced paper; xPortal LIVE creates a guided intent.
- Paper backtest: RSI mean-reversion or SMA 20/50, 1h/4h/1d, up to 1000 bars — **numbers only** (return, win rate, max DD).
- Alerts: last ~20 lines inside Wallet + Windows toast on SL/TP auto-close.
- Research/regime is a 24h-mood score (bull/range/bear) plus 1h RSI/SMA under the hood — **not shown as a plan horizon**.

## P0 — I will notice immediately

### P0-tf — Every long and short proposal must show a timeframe plan

- **Customer sentence:** “Is this a 15-minute scalp, a 4-hour swing, or a 1–7 day position? How long should I hold, and when is the idea dead if nothing happens? Which candle is this even drawn on?”
- **Why it feels basic vs Binance / 3Commas / TradingView:** TradingView ideas and alerts are **born on a TF** (15m / 4h / 1D). Binance’s ticket sits next to that same chart. 3Commas deals say “this bot / this pair / this horizon.” Orion cards show size + SL% + TP% + rationale and stop there. The schema has no `timeframe`, `hold`, or `invalidation`. Defaults are always SL 2% / TP 4% whether the model said “momentum” or “mean reversion.” After I press Start, the card **vanishes** — I cannot manage a trade I no longer have a plan for.
- **What the code actually does today**
  - `DECISION_SCHEMA` in `app/ai_strategy.py`: symbol, action, confidence, size, strategy name, rationale, SL%, TP%. **No TF / hold / invalidation.**
  - Rule fallback uses **24h % change** + RSI from `fetch_klines()` default **1h × 48 bars** (~2 days). Regime in `app/research.py` / `market_regime()` is **average 24h change**. Chart default is 1W. **None of that is printed on the card.**
  - `app/trade_card.py` `enrich_candidate()` builds entry / stop / target / R:R / size presets. No horizon fields.
  - `renderIdeas()` in `app/static/app.js` paints kind, coin, action, conf, Entry/Stop/Target/Risk/Reward/R:R, Amount/SL%/TP%/Slip%, then `trade_summary`. After execute, `ideaCards` is cleared.
- **Suggested fix (specific UX + data fields)**
  - Add a **Timeframe plan** row on **every** buy (long) and sell (short) card, required before Start is enabled:

    | Field | Example | Customer meaning |
    |---|---|---|
    | `horizon` | `scalp` / `intraday` / `swing` / `position` | Label chip: **Scalp · 15m**, **Swing · 4h**, **Position · 1d–1w** |
    | `signal_tf` | `15m` / `1h` / `4h` / `1d` | “Signal is on the **4h** candle” |
    | `chart_tf` | same or one step higher | Chart jumps to this TF when I focus the card |
    | `expected_hold` | `2h–8h` or `1d–5d` | How long I should expect to sit |
    | `invalidation_at` | ISO timestamp **or** `N candles` | “If not working by **Tue 18:00 UTC / 6×4h candles**, skip or close” |
    | `invalidation_rule` | `time` / `close_beyond_stop` / `regime_flip` | One sentence: *why* the idea dies |
    | `setup_age` | bars since signal | “Printed 1 bar ago, not a 3-day-old leftover” |

  - Defaults if Grok omits them (must still show, never blank):
    - `momentum_trend` → swing, `signal_tf=4h`, hold `1d–5d`, invalidate after **6 bars** or SL.
    - `mean_reversion` → scalp/intraday, `signal_tf=1h` or `15m`, hold `2h–12h`, invalidate after **4 bars**.
    - `grok_discretionary` → must pick one of the four horizons; refuse to render a trade card without it.
    - Same 2%/4% SL/TP is **not** a substitute; widen/tighten with horizon (e.g. scalp 0.8/1.6, swing 2/4, position 5/12) and **say so**.
  - Confirm modal must repeat: `BTC LONG · Swing 4h · hold 1–5d · dead if 4h close < $X or after Wed 12:00 UTC`.
  - After fill, keep a **live plan chip** on the open-position row (not only on the vanished idea): TF · remaining hold · invalidation countdown.
- **Likely files:** `app/ai_strategy.py`, `app/ideas.py`, `app/cycle.py`, `app/trade_card.py`, `app/market.py` (fetch the stated TF, not silent 1h-48), `app/static/app.js` (`renderIdeas`, confirm modal, position row), `app/static/index.html`.

### P0-sell — “Sell / short” cards look like shorts and do not behave like shorts

- **Customer sentence:** “The card says SELL with a stop *above* entry. If I Start it, did I short — or did you just buy anyway?”
- **Why it feels basic vs Binance:** Binance futures/margin makes side (Buy/Long vs Sell/Short) unmistakable. Spot sell is “sell what I hold.” Orion’s schema allows `buy|sell|hold|close`. `trade_card.levels()` treats `sell` as a short (stop above, take below). `execute_selected()` then sends **every non-close action through `run_buy()`**. Quick trade only offers **Buy / Close**. So a sell idea with no open long is a **mislabelled long**.
- **Suggested fix:** Until real shorts exist, **never** show a SELL card as a short. Map opposing signal on a held long to **CLOSE** (already done in the rule fallback). If not holding: show **“No short — paper spot desk. Opposing idea: stay flat / do not buy.”** If you keep the word Short, badge it `PAPER SHORT (not live)` and execute a short in the paper ledger with the short SL/TP already computed. Confirm modal: **LONG BUY** vs **CLOSE LONG** vs **PAPER SHORT** in different colors.
- **Likely files:** `app/cycle.py` (`execute_selected`), `app/ideas.py`, `app/manual_trade.py`, `app/execute_path.py`, `app/static/index.html` (Quick trade side), `app/static/app.js`.

### P0-vanish — The plan disappears the moment I start it

- **Customer sentence:** “I approved a swing with a 4% target. Now I only see P&L and a Trail prompt. What was I supposed to do if we’re still here Friday?”
- **Why it feels basic vs TradingView / 3Commas:** TV keeps the idea + alerts on the chart. 3Commas keeps the deal’s TP/SL/averaging on the bot. Orion clears `ideaCards` and the position table is Coin / Live / P&L / % / Result / Trail+Close — **no SL price, no TP price, no TF, no trail % unless I click Trail**.
- **Suggested fix:** Position row columns: **Plan** (`Swing 4h`), **SL**, **TP**, **Trail** (or —), **Invalidates**. Clicking the row loads the chart at `signal_tf` with SL/TP lines from **user overrides**, not the pre-edit candidate (today `_chartLevels` uses the original card prices).
- **Likely files:** `app/static/app.js` (pos table + `_chartLevels`), `app/positions_live.py`, `app/wallet.py` dashboard payload.

### P0-24h — Indicators are a 24h snapshot pretending to be a strategy

- **Customer sentence:** “Best ideas feels like ‘BTC was green today’ dressed up as a trade.”
- **Why it feels basic vs TradingView:** TV RSI(14) on **this** TF. Orion tickers are Binance **24hr** (`change_24h_pct`, `high_24h`, `low_24h`). `enrich_with_indicators()` always pulls default **1h/48**. Regime is 24h average. The card never says “RSI 62 on 1h” vs “RSI 62 on 1D.”
- **Suggested fix:** Stamp every candidate with `indicators_tf` + `rsi_14` + `trend` from **that** TF. Card meta: `RSI 58 · 4h · regime swing`. If Grok is offline, rule fallback must say `Rule · 1h RSI` so I don’t think a genius model timed a weekly position.
- **Likely files:** `app/market.py`, `app/ai_strategy.py`, `app/research.py`, `app/ideas.py`, `app/static/app.js`.

## P1 — I will miss after first session

### P1-dca — DCA is a cron buy, not a bot

- **Customer sentence:** “I can pick ETH, $50, Daily, SL 5%, TP 10%. That is a repeating market buy. 3Commas asks how much of my wallet this bot may spend, when to skip, and when the **bag** is done.”
- **Why it feels basic vs 3Commas:** 3Commas SmartTrade / DCA: max deal funds, safety orders, condition filters (RSI / price / TA), take-profit **from average entry**, stop on the **whole deal**, paper vs live badge, next-run countdown, estimated average after N fills. Orion today:

  | Have now | Missing |
  |---|---|
  | symbol, $ per buy | **max allocation cap** (bot may not spend more than $X / Y% of cash) |
  | hourly / daily / weekly / monthly / custom h | **skip if overbought** (e.g. RSI > 70 on 1d) |
  | SL% / TP% on **each** `place_manual_trade` | **TP / SL on the total bag** (average entry, one exit) |
  | `runs`, `total_spent`, raw `next_run_at` | **remaining budget**, **countdown** (`Next in 6h 12m`), **est. fills left** |
  | Pause / Del / Run due now | **pause on drawdown** (bag −12% or wallet day-loss) |
  | meta `mode: paper` (not shown) | **PAPER-ONLY** badge on every row |
  | fail still advances `next_run_at` | retry / “missed fill” without skipping the slot silently |
  | “only while Orion is open” | preview: 4 weekly $50 buys → ~$200 bag, avg, TP $ |

- **Suggested fix (specific UX + data fields)**
  - Create form extras: `max_allocation_usdt`, `max_allocation_pct_cash`, `skip_if_rsi_above` (default 70) + `condition_tf` (default 1d), `pause_drawdown_pct` (default 15% on bag), `tp_on` = `each_buy` | **`whole_bag`** (default whole_bag), `sl_on` same, `paper_only` checkbox (default on).
  - Table columns: Coin · $/buy · Schedule · **Spent / Cap** (`$150 / $800`) · **Left** · **Next in** · **Est. fills left** · **Bag avg / bag TP** · **PAPER** chip · Pause · Del.
  - Preview panel before Start: “12 weekly $50 buys, cap $400 → at most 8 fills. Skip if 1d RSI > 70. Take profit +10% from **average bag**, not each ticket.”
  - Engine: before each buy, check cap, RSI, bag drawdown; if skip, **do not** increment `total_spent`, still write `last_skip_reason`. Whole-bag TP/SL: one virtual deal, close/scale the accumulated position at average ± %.
- **Likely files:** `app/dca_bot.py` (schema + `run_due_dca_bots`), `app/manual_trade.py`, `app/market.py` (RSI on `condition_tf`), `app/static/index.html` (`#dcaForm`, `#dcaTable`), `app/static/app.js` (`refreshDca`, submit body).

### P1-dca-countdown — Next run is a timestamp I have to decode

- **Customer sentence:** “`08-15 18:00` — is that in 20 minutes or tomorrow? 3Commas counts down.”
- **Suggested fix:** Client countdown from `next_run_at` (`Next in 3h 04m` / `Due now` / `Paused`). Color due-now. Keep ISO in a tooltip.
- **Likely files:** `app/static/app.js` (`refreshDca` + 30s tick).

### P1-manual — Quick trade is a thin market ticket

- **Customer sentence:** “Binance lets me pick limit vs market, a chart TF, and a side I understand. Here I get Buy/Close and four percents. Preview is a paragraph.”
- **Why it feels basic:** No limit price, no horizon, confirm is `window.confirm`, not the idea modal. No “this is 1% of free cash” chip until after preview.
- **Suggested fix:** Same timeframe row as ideas (optional but defaulted from chart range). Side: Buy / Close (and Close all). Preview card: notional, % of cash, SL/TP $, R:R, **hold assumption**. Reuse `showModal`.
- **Likely files:** `app/static/index.html` (`#manualForm`), `app/static/app.js`, `app/manual_trade.py`.

### P1-trail — Trailing stop is a `prompt()`

- **Customer sentence:** “Trail from high — type 2. I cannot see the trail line or that it is even on.”
- **Why it feels basic vs Binance / TV:** Those show callback rate, activation, and the line. Orion: `prompt("Trailing stop % from high")`, toast, no badge, trail is long-only (`high * (1 - pct)`).
- **Suggested fix:** Inline % + optional activate-after-profit %. Position badge `Trail 2% from 97,400 → stop 95,452`. Draw trail stop on chart. Confirm via modal.
- **Likely files:** `app/trailing_stop.py`, `app/static/app.js`, chart draw in `app.js`.

### P1-backtest — Educational numbers, not a test of *this* idea or *this* DCA

- **Customer sentence:** “I can run RSI&lt;30 / SMA 20/50 on 240 hourly bars and get return + win rate. I cannot test the Grok card I almost clicked, or the weekly DCA I just armed.”
- **Why it feels basic vs TradingView / 3Commas:** TV Strategy Tester plots equity on the same TF. 3Commas previews deal fills. Orion returns `equity_curve` from the API and the UI **does not draw it**. Max 1000 bars. Two toy rules. No buy-and-hold baseline.
- **Suggested fix (this week, thin):** Draw the existing `equity_curve`; print buy-and-hold % next to strategy %. Button on an idea card: **Replay this TF** (use `signal_tf` + SL/TP). Button on DCA: **Preview 12 scheduled buys on last N candles** (skip-RSI included). Do not promise a full Pine tester.
- **Likely files:** `app/backtest.py`, `app/static/app.js` (`backtestOut`), `app/static/index.html`.

### P1-alerts — Log of things that already happened

- **Customer sentence:** “Alerts are a diary in the Wallet drawer. I cannot say ‘text me if 4h RSI &gt; 70 so the DCA skips’ or ‘warn if this swing is still open Friday.’”
- **Why it feels basic vs Binance / TV:** Those are **conditions on a TF**. Orion `alerts.py` is insert/list. Toasts fire after SL/TP close. No price, RSI, or invalidation-time alert.
- **Suggested fix:** Two checkboxes on the idea card and DCA form: `Alert on invalidation time`, `Alert if RSI condition would skip next DCA`. Surface the last 5 alerts on the main stage, not only inside Wallet.
- **Likely files:** `app/alerts.py`, `app/static/app.js`, `app/static/index.html`.

### P1-ideas-source — I cannot tell Grok from the 24h rule bot

- **Customer sentence:** “Header says `rule_based_fallback · mixed`. Is this AI or a 24h script with a 5% size?”
- **Suggested fix:** Big chip: **Grok** vs **Rules (1h RSI + 24h change)**. If rules, show the exact trigger on the card (`Uptrend + 24h +2.1%, RSI 61`).
- **Likely files:** `app/static/app.js` (`proposalMeta`, card header), `app/ai_strategy.py`.

## P2 — later

- Telegram / phone push (already noted as later). Cloud unattended DCA (PC-on is documented; do not pretend otherwise). Do **not** expand this week into mobile app, cloud workers, futures/grid, or a 3Commas clone. One sentence: shorts belong after the timeframe plan is honest, and only as **paper shorts** until a real venue path exists.

## Recommended implementer batch (this week)

**One vertical slice the user already asked for:**

1. **Timeframe on every long/short proposal (required).**
2. **DCA that feels like a real bot, not a cron buy** (cap, remaining, skip-RSI, bag TP, countdown, paper badge).

Do not restyle the whole desk. Do not add grid/futures.

### Acceptance checks a customer can feel

**Ideas / timeframe**

- [ ] Every selectable **buy** and **sell** card shows a horizon chip (`Scalp 15m` / `Intraday 1h` / `Swing 4h` / `Position 1d–1w`) — never blank, never “n/a.”
- [ ] Same card shows **signal TF**, **expected hold**, **invalidation** (clock and/or N candles + one-line rule).
- [ ] Focusing a card switches the chart to that `signal_tf` (or documented `chart_tf`) and draws **that** card’s SL/TP.
- [ ] Confirm modal repeats TF + hold + invalidation in one sentence.
- [ ] After Start, the **open position** still shows plan chip + SL + TP + invalidation; the plan does not die with the idea list.
- [ ] A sell with no long is either **not a short** (flat / do-not-buy) or an explicit **PAPER SHORT** — it must not silently `run_buy`.
- [ ] Rule-based cards say they are rules and which TF the RSI came from.

**DCA**

- [ ] Create form has **max allocation ($ or % cash)**, **skip if RSI ≥ X on TF**, **pause if bag drawdown ≥ X%**, **TP/SL on whole bag** (default) vs each buy.
- [ ] Every row shows **PAPER** (or LIVE-intent) badge, **spent / cap**, **remaining**, **Next in Hh Mm** (not only `MM-DD HH:MM`), **est. fills left**.
- [ ] Preview before Start: “$50 weekly, cap $400 → max 8 fills; skip 1d RSI&gt;70; take profit +10% from bag average.”
- [ ] Overbought skip does **not** spend; table shows last skip reason.
- [ ] Hitting cap or bag-drawdown **pauses** the bot with a visible reason.
- [ ] Whole-bag TP closes/scales the accumulated position from **average entry**, not eight independent 10% tickets.

## Do not implement

This file is the brief only. No code in this pass.

---

*Read from: `app/dca_bot.py`, `app/ideas.py`, `app/ai_strategy.py`, `app/trade_card.py`, `app/manual_trade.py`, `app/cycle.py`, `app/backtest.py`, `app/research.py`, `app/market.py`, `app/trailing_stop.py`, `app/sl_tp_engine.py`, `app/alerts.py`, `app/static/index.html`, `app/static/app.js`, `CUSTOMER_FEEDBACK.md`, `IMPROVEMENT_PLAN.md`, `HOW-TO-USE.txt`. Note: IMPROVEMENT_PLAN marks “DCA templates + max-allocation + backtest snippet” as shipped; the running desk does not have those fields.*
