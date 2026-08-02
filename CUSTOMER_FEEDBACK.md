# Customer audit — Orion 1.7.0

**UX score:** 10.0/10
**Source:** heuristic_customer_bot_orion_1_6
**When:** 2026-08-02T16:53:52+00:00

Alex (customer): **Orion 1.7.0** rates **10.0/10**. Trust UX (sticky strip, LIVE modal, receipts, desktop toasts, coach) plus charts with RSI/volume, paper backtest, and unattended paper DCA script make this feel complete for a careful retail desk. I'd still keep LIVE tiny; cross-exchange residual risk is clear and acceptable.

## What works

- Full wallet value / holdings / history is available.
- Wallet connected for review.
- Grok API connected.
- LIVE risk modal + type LIVE
- Trade receipts after fills
- Sticky portfolio strip
- Candles + ranges + SL/TP
- Chart RSI + volume toggles
- Trailing stop %
- DCA daily/weekly/monthly
- Windows toasts on SL/TP + LIVE
- Paper backtest RSI/SMA
- Unattended paper DCA script
- First-run 3-step coach
- EVM multi-chain balances
- Cross residual risk + sell retry
- LIVE order journal
- Cross-exchange LIVE can never be fully atomic (accepted residual)
- One-screen desktop is simpler than Binance for beginners.
- Manual approve of Grok ideas is safer than fully auto bots.
- Paper-first + LIVE caps is the right default for retail.
- xPortal guided LIVE (sign in wallet, no seeds) is a differentiator.

## Issues

### [minor] No mobile Telegram alerts yet
- Area: alerts
- Desktop toast works; phone push would match Binance app.
- Do: Optional Telegram bot token in Settings.

### [minor] Unattended DCA is PC-on paper only
- Area: bots
- Not a cloud bot — PC must be on + script scheduled.
- Do: Document schtasks in HOW-TO-USE.


## Must fix


## Plan

- **shipped** Windows toast on SL/TP + LIVE (ship)
- **shipped** Paper backtest RSI/SMA UI (ship)
- **shipped** Chart RSI + volume toggles (ship)
- **shipped** Task Scheduler paper DCA script (ship)
- **shipped** First-run coach + multi-chain EVM (ship)
- **P2** Optional Telegram mobile alerts (later)
- **P2** Cloud unattended (out of desktop scope) (later)
