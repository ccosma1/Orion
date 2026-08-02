# Grok Crypto Trader — Build Plan

**Goal:** A simple, effective platform that researches trading methods, uses Grok (SpaceXAI) to form strategies and place bets, tracks performance on a dashboard, and produces daily reports.

**Hard constraint:** Never collect exchange *passwords*. Only **API keys** with **trade + read** permissions (never withdraw). Default mode is **paper trading**.

---

## 1. Product vision (MVP)

| Capability | MVP | Later |
|---|---|---|
| Research best methods | Built-in research profiles + Grok synthesis | Live multi-source research jobs |
| Strategy engine | Grok proposes BUY/SELL/HOLD with size + rationale | Multi-strategy portfolio |
| Execution | Paper broker (simulated fills) | Live via CCXT (Binance, Bybit, Kraken…) |
| Credentials | Encrypted API key store (optional live) | Hardware key / vault |
| Dashboard | Equity, open positions, strategies, recent bets | Alerts, mobile |
| Daily reports | Auto-generated markdown/HTML in DB + UI | Email/Telegram |

**Money path (honest):** No system guarantees profit. MVP maximizes *learning loop speed*: research → strategy → paper bets → measure → daily report → improve prompts/rules.

---

## 2. Recommended trading methods (research baseline)

Grok + rules will score and rotate among these simple, testable methods:

1. **Trend / momentum (day–swing)** — Trade liquid pairs (BTC, ETH) in direction of short-term trend with tight risk. Simplest to automate and explain.
2. **Mean reversion (range)** — Fade extremes when RSI/BB overextended; works better in sideways markets.
3. **Grid / DCA ladder** — Place ladder buys/sells around a fair price; good for volatile sideways assets.
4. **Cross-exchange arb (research only in MVP)** — Detect price gaps across venues; *live* arb needs simultaneous balances, fees, and latency — Phase 2.
5. **Funding / basis (advanced)** — Perp vs spot; Phase 2.

**MVP default strategy:** *Grok-assisted momentum with hard risk limits* (max position %, stop loss, daily loss kill-switch).

---

## 3. Architecture

```
┌─────────────────────────────────────────────────────────┐
│  Web Dashboard (static HTML/JS)                         │
│  equity · positions · strategies · bets · reports       │
└──────────────────────────┬──────────────────────────────┘
                           │ REST
┌──────────────────────────▼──────────────────────────────┐
│  FastAPI app                                            │
│  /api/status  /api/run-cycle  /api/positions            │
│  /api/strategies  /api/bets  /api/reports  /api/keys    │
└───┬──────────┬──────────┬──────────┬────────────────────┘
    │          │          │          │
┌───▼───┐ ┌────▼────┐ ┌───▼────┐ ┌──▼──────────┐
│Market │ │Research │ │Grok AI │ │Risk Engine  │
│Data   │ │Engine   │ │Strategy│ │+ Paper/Live │
│(public│ │methods  │ │(SpaceX)│ │  Broker     │
│ APIs) │ │scores   │ │        │ │             │
└───────┘ └─────────┘ └────────┘ └─────────────┘
                           │
                    ┌──────▼──────┐
                    │ SQLite DB   │
                    │ + encrypted │
                    │   secrets   │
                    └─────────────┘
```

### Stack
- **Python 3.11+**, FastAPI, Uvicorn
- **SQLite** (local, simple)
- **SpaceXAI / xAI** (`XAI_API_KEY`, model `grok-4.5`) for strategy & research synthesis
- **CCXT** for optional live exchange connectivity
- **cryptography.Fernet** for API-key encryption at rest
- Vanilla dashboard (no heavy frontend framework)

---

## 4. Security model (non-negotiable)

1. **No passwords, no seed phrases, no private keys for wallets as login.**
2. Exchange connection = API Key + Secret (+ passphrase if required).
3. Document: create keys with **Enable Trading**, **Disable Withdrawals**.
4. Secrets encrypted with `APP_SECRET_KEY` (Fernet) before DB storage.
5. Live trading **off by default** (`TRADING_MODE=paper`).
6. Risk engine blocks orders that exceed:
   - max % of equity per trade
   - max open positions
   - daily loss limit
   - min confidence from Grok

---

## 5. Core loops

### Trading cycle (manual or scheduled)
1. Pull market snapshot (prices, 24h change, simple indicators).
2. Research engine scores methods for current regime.
3. Grok receives: market + scores + portfolio + risk limits → JSON decision(s).
4. Risk engine validates / clips size.
5. Paper or live broker executes.
6. Persist bet, strategy log, equity snapshot.

### Daily report job
1. Aggregate P&L, win rate, best/worst strategy, largest bet.
2. Grok writes a short narrative summary.
3. Store report; show on dashboard.

---

## 6. Implementation phases

### Phase 0 — Scaffold (this repo) ✅
- Project layout, config, DB models, README, run scripts

### Phase 1 — Paper brain
- Market data (public)
- Research scorer
- Grok strategy client
- Paper broker + risk
- Cycle runner
- Dashboard + reports API

### Phase 2 — Live (opt-in)
- Encrypted key store UI
- CCXT broker
- Withdrawal-permission checks where API allows
- Kill switch

### Phase 3 — Smarter edge
- Multi-pair portfolio
- Backtest harness
- Arb scanner (read-only)
- Telegram/email daily report

---

## 7. PR / workstream plan

| ID | Workstream | Deliverable |
|----|------------|-------------|
| W1 | Foundation | config, DB, models, app shell |
| W2 | Market + research | price feed, indicators, method scores |
| W3 | Grok strategy | SpaceXAI client, decision schema, prompts |
| W4 | Execution | risk engine, paper broker, cycle runner |
| W5 | Product surface | dashboard, daily reports, API routes |
| W6 | Live connector | encrypted keys, CCXT adapter (stub → real) |

---

## 8. Success metrics (MVP)

- One command starts the app + dashboard
- Paper cycle places validated bets without API keys
- Dashboard shows equity curve data, strategies, bets
- Daily report generated on demand
- Live mode blocked unless keys + explicit flag

---

## 9. What you need to run

| Secret | Required for |
|--------|----------------|
| `XAI_API_KEY` | Grok strategies & report narrative |
| `APP_SECRET_KEY` | Encrypt stored exchange keys |
| Exchange API key/secret | Live trading only (optional) |

---

## 10. Disclaimer

This is experimental software for education and automation research. Crypto trading is high risk. Past or simulated performance is not future results. You are responsible for keys, compliance, and capital.
