# Orion Lumen

**Clarity before capital.**

Desktop crypto desk named for the **Orion** constellation (the hunter / fixed star) and **lumen** (clear light). Full wallet truth, Grok ideas, and risk in plain view **before any capital moves**. You stay in control.

![Platform](https://img.shields.io/badge/platform-Windows-blue)
![Python](https://img.shields.io/badge/python-3.11%2B-green)
![Mode](https://img.shields.io/badge/default-PAPER-brightgreen)
![Version](https://img.shields.io/badge/version-1.8.0-informational)

> **Never paste seed phrases or wallet passwords.**  
> Demo wallet = offline practice money. LIVE is opt-in with typed confirm.

---

## Mission

> Named for the hunter's constellation and lumen - clear light.  
> Orion Lumen shows full wallet truth, Grok ideas, and risk in plain view  
> before any capital moves. You stay in control.

**UI promise:** See everything. Move nothing until you say so.

See `MISSION.md` for the three brand proposals and customer-bot choice.

---

## Features

- One-screen desktop app + single **Orion** Desktop shortcut
- **Paper by default** · LIVE toggle with risk modal (type `LIVE`)
- Wallets: Demo / MetaMask watch / **xPortal** / Binance / Bybit / Kraken
- Multi-chain: MultiversX tokens auto-sync + linked **Bitcoin** address
- Grok or offline rules · manual approve · SL/TP/trail
- Charts, portfolio line (total $ over time), pie/bars
- DCA, arb scan, CSV/Excel/PDF export
- Encrypted CEX keys · LIVE caps $5–$250

---

## Install (Windows)

1. [Python 3.11+](https://www.python.org/downloads/) — tick **Add to PATH**
2. Clone this repo
3. Double-click **`INSTALL.bat`**
4. Desktop shortcut: **Orion**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
copy .env.example .env
.\.venv\Scripts\python.exe -m app.desktop
```

---

## Safety

| Mode | Behavior |
|------|----------|
| **PAPER** | Local practice ledger |
| **LIVE** | Type `LIVE` · caps $5–$250 |
| **xPortal LIVE** | You sign in xPortal / xExchange |
| **CEX LIVE** | Trade-only API keys · withdrawals OFF |
| **Cross LIVE** | Not atomic — residual risk shown |

---

## License

MIT — see `LICENSE`. **Not financial advice.** Experimental software.
