# GitHub launch checklist — Orion Lumen 1.8.0

**Brand:** Orion Lumen · **Tagline:** Clarity before capital  
**Git:** commit `1f1b357` · tag `v1.8.0` (local) — push when ready

## Secrets (do this first)

- [ ] Confirm `.env` is **not** staged (`git status` must not show it)
- [ ] **Rotate** any `XAI_API_KEY` that lived in local `.env` if it was ever shared or logged
- [ ] Local `.env` has a long random `APP_SECRET_KEY` (not the example string)
- [ ] No exchange API secrets in docs or screenshots

## Repo hygiene

- [ ] `.gitignore` covers `.env`, `data/`, `.venv/`, `*.db`, `__pycache__`
- [ ] `README.md` + `LICENSE` + `.env.example` present
- [ ] `requirements.txt` installable on clean Windows + Python 3.11+
- [ ] Desktop install: `INSTALL.bat` → single **Orion** shortcut + `orion.ico`

## Tests & audits

```powershell
$env:PYTHONPATH = (Get-Location).Path
.\.venv\Scripts\python.exe -m pytest tests -q
.\.venv\Scripts\python.exe -m app.code_review_bot
```

- [ ] Tests green
- [ ] Code review score recorded in `CODE_REVIEW.md`
- [ ] Smoke: open Orion → Demo connect → Best ideas → paper start
- [ ] Smoke: LIVE modal requires typing LIVE; badge shows LIVE ON
- [ ] Smoke: xPortal sync shows MultiversX + linked BTC if saved

## Known limitations (document in README — already covered)

- Cross-exchange LIVE is not atomic
- xPortal multi-chain BTC/ETH need one-time public address link
- xExchange = sign-in-wallet, not CEX API
- DCA only while app open (or Task Scheduler paper script)

## Suggested first commit

```text
Initial public release: Orion AI Crypto Desk v1.7.0

Paper-first desktop trader with Grok ideas, xPortal multi-chain watch,
CEX API path, LIVE gates, and safety caps.
```

## After push

- [ ] GitHub → Settings → Secrets: none required for OSS clone
- [ ] Add topics: `crypto`, `trading`, `desktop`, `paper-trading`, `xai`
- [ ] Pin safety note in repo description: “Paper default · no seeds · not financial advice”
