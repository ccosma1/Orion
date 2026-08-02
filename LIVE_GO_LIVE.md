# Go LIVE checklist — Grok Crypto Trader 1.1+

## Two LIVE paths

| Path | What happens |
|------|----------------|
| **Binance / Bybit / Kraken** | App places **real API market orders** (trade key, no withdraw) |
| **xPortal** | App uses **your real on-chain balances**, creates **guided swap intents**; **you sign in xPortal / xExchange** (app never holds your seed) |

Silent auto-signing of MultiversX txs is **not** possible without WalletConnect + your approval in the wallet app. That is by design (security).

---

## A) Exchange LIVE (fully automated fills)

1. Practice on Demo first  
2. Create API key: **Spot trade ON**, **Withdraw OFF**  
3. Connect Binance/Bybit/Kraken + paste key/secret  
4. **LIVE checklist** → enable **LIVE** → type `LIVE`  
5. Tiny first trade  
6. Caps: min **$5** / max **$250** per LIVE order  

---

## B) xPortal LIVE (real balances + you sign)

1. Wallet = **xPortal** → paste public **erd1…** only  
2. App auto-syncs EGLD + ESDT (USDC/USDT/…) and estimates USD budget  
3. Click **Sync xPortal** anytime to refresh  
4. Enable **LIVE** → type `LIVE`  
5. **Best ideas / Manual / DCA**:  
   - Local ledger records the trade  
   - A **LIVE intent** is created with **Open swap** link  
6. Open swap in browser/xPortal → **sign** the trade  
7. Mark intent **Done** → balances re-sync  

### DCA with xPortal
- Schedule daily / weekly / monthly  
- When LIVE + xPortal: each due buy creates a **guided intent** (you still sign)  
- CEX wallets: auto-DCA stays **paper-only** so the bot never silent-spends API keys  

---

## Why not “fully automatic” xPortal?

xPortal secures keys on your phone. Any app that could move funds without you signing would need your **seed** or a permanent signing session — we **refuse** seeds. Guided LIVE is the safe way to trade with your real xPortal account today.

---

## Risk

Crypto is high risk. Experimental software. No profit guarantee. Start tiny.
