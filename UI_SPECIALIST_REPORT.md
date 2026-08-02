# UI specialist report — 2026-08-02T15:19:30+00:00

**Current UX score:** 5.2/10 → target 8.5

Current UI scores ~5.2/10 — functional but basic. Competitors win with hierarchy (big money number), fewer buttons, and progressive disclosure. Implement U1–U6 then re-audit.

## References

- **Coinbase:** Huge balance hero, Few primary CTAs, Progressive disclosure, Soft cards
- **Revolut:** Clean density, Segmented modes, Strong typography hierarchy
- **Binance Lite:** Hide pro tools, One buy button path, Status chips not walls of text
- **3Commas:** Bot cards, Risk fields grouped, Clear paper vs live
- **Apple/Fintech:** 8pt spacing, Limited accent colors, Empty states with CTA

## Issues

### [major] Button overload
- Too many equal-weight buttons compete for attention.
- **Do:** 1 primary, 1 secondary, rest in overflow/More.

### [minor] Wallet details behind extra click
- Coinbase shows net worth always.
- **Do:** Always-visible balance hero; details expand in place.

### [major] Two desktop shortcuts confuse users
- Open + Stop icons look like two apps.
- **Do:** ONE Desktop shortcut only; Stop lives inside the app header.


## Redesign proposals (for writing bot)

- **U1 P0** — Single Desktop shortcut; remove Stop from Desktop (`install.ps1`)
- **U2 P0** — Redesign shell: balance hero, 2 primary CTAs, glass cards, Inter font (`index.html + style.css`)
- **U3 P0** — Collapse connect form when wallet connected; show chip + change link (`app.js + index.html`)
- **U4 P1** — Group Ideas | Trade as main stage; put DCA/Cross/Advanced in tabs/accordion (`index.html + app.js`)
- **U5 P1** — Replace raw pre dumps with soft panels; keep one activity log in More (`index.html + style.css`)
- **U6 P1** — Idea cards: clearer hierarchy, primary Start on top idea only (`app.js`)
- **U7 P2** — Empty states with illustration text and single CTA (`app.js`)

## Audits after implement

- [ ] Visual: contrast AA on badges and muted text
- [ ] Click path: Connect → Best ideas → Start top ≤ 3 clicks when wallet saved
- [ ] No second Desktop Stop shortcut after install
- [ ] Responsive: single column under 900px
- [ ] LIVE badge never same color as PAPER
- [ ] Keyboard: primary buttons reachable; forms labeled
