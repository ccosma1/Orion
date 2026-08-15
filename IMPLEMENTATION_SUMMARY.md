# Implementation summary — timeframe, sell, vanish, DCA

Paper-first desk now stamps a real plan on every idea, refuses silent shorts, keeps SL/TP on the open row, and treats DCA as a capped bag.

## A) Timeframe plan
- New `app/timeframe_plan.py`: scalp 15m, intraday 1h, swing 4h, position 1d.
- Strategy defaults: momentum → swing 4h (hold 1d–5d, 6 bars); mean reversion → intraday 1h (2h–12h, 4 bars); other → swing 4h.
- Horizon SL/TP if the model omits them: 0.8/1.6, 1.2/2.4, 2/4, 5/12.
- Grok schema/prompt require horizon, signal_tf, expected_hold, invalidation_bars. Rule fallback attaches the plan and `source=rule_based_fallback`.
- Indicators can be fetched on a stated TF (`enrich_with_indicators(..., interval=)`).
- Cards show chip (`Swing · 4h`), signal TF, hold, invalidation (N candles + time). Rule vs Grok chip. Focus/check jumps the chart (15m/1h→1D, 4h→1W, 1d→1M) and draws that card’s SL/TP.
- Confirm: `BTC LONG · Swing 4h · hold 1–5d · dead if 4h close beyond SL or after <time>`.

## B) P0-sell
- `resolve_spot_action`: sell/short on a held long → close; otherwise skip `no_short_paper_spot` (never `run_buy`).
- Card not selectable; copy: “No short — paper spot desk. Stay flat.”
- Confirm labels: LONG BUY / CLOSE LONG only. Quick trade stays Buy/Close.

## C) P0-vanish
- Execute stores timeframe + SL/TP in position `meta_json` (merged on average-up).
- Position table: Coin, Live, P&L, %, Plan, SL, TP, Result, actions.
- Click a row to load the chart with that plan’s SL/TP.

## D) DCA bag
- Extra fields in `meta_json` (old rows keep working): cap (default amount × 8), skip RSI (70) on condition TF (1d), pause DD% (15), TP/SL on `whole_bag` (default) or `each_buy`.
- Create returns preview `{fills_max, spent_cap, skip_rule, tp_note}`.
- Due run: cap → pause (no spend); high RSI → skip (advance next, no `total_spent`); bag DD → pause; whole-bag TP/SL from average entry via existing close path.
- UI: extra form fields, client preview line, Spent/Cap, Left, Next in Hh Mm (~30s tick), fills left, last skip, PAPER chip.

## Tests
`tests/test_timeframe_and_dca.py` — defaults never blank, horizon SL/TP, sell is not a buy, RSI skip does not spend, cap pauses, `invalidation_at` is in the future.

`pytest tests -q` → **15 passed**.
