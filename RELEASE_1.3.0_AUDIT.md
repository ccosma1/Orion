# Release 1.3.0 — feedback, safety & function audit

**Date:** 2026-08-02  

## Changes in this release
- Chart ranges: **1D, 1W, 1M, 3M, 6M, 1Y, ALL**
- ALL history uses paged daily klines (up to ~4000 candles)
- EGLD remains in full symbol universe
- Everything else unchanged

## Customer feedback loop
| Source | Score | Notes |
|--------|-------|-------|
| Customer bot (heuristic) | **8.1/10** | Full wallet, exports, DCA, charts shipped |
| UI specialist | ~5–8 (static heuristics lag UI) | Modern hero UI already applied |
| Code review bot | ~5.9 (strict) | Residual LIVE non-atomic arb risk documented |

Must-fix residual: none critical for paper; LIVE still needs CEX keys or xPortal guided sign.

## Safety / function
| Check | Result |
|-------|--------|
| Unit tests | 4/4 pass |
| LIVE demo blocked without CEX/xPortal path | Pass |
| DCA paper-only on CEX auto | Pass |
| LIVE min/max notional | $5 / $250 |
| Chart 3m/6m/all | Pass (BTC all ≈ 3273 daily points) |
| EGLD charts | Pass |

## Artifacts updated
- App: `Desktop/projects/grok-crypto-trader` v**1.3.0**
- Share: `Desktop/projects/GrokCryptoTrader-SHARE`
- ZIP: `Desktop/projects/GrokCryptoTrader-for-friends.zip`
- Desktop: only **Grok Crypto Trader** shortcut (for use)

## Reports
- CUSTOMER_FEEDBACK.md
- CODE_REVIEW.md
- UI_SPECIALIST_REPORT.md
- FULL_SAFETY_AUDIT.md
- LIVE_GO_LIVE.md
