# DAIKO 水

DAIKO is a Telegram-connected digital studio and mini-app storefront. This repository contains the public web app, commerce UI, game experiences, and the Fly.io bot/API deployment source.

## Architecture

- `index.html` — GitHub Pages storefront and primary client experience.
- `commerce-ui.js` / `commerce-ui.css` — service catalogue, wallet, order dialog, and game commerce UI.
- `daiko-refinements.css` — visual refinement layer loaded by the main page.
- `backups/main.py` — aiohttp API and aiogram Telegram bot.
- `backups/telegram_login.py` — Telegram OpenID Connect browser sign-in.
- `backups/delivery.py` — project delivery and revision workflow.
- `backups/index.html` and matching `backups/*` assets — files served by the Fly.io app.
- Root game HTML files — source copies; `backups/` contains the game files actually served by Fly and loaded by the app.
- `.github/workflows/validate-daiko.yml` — Python compilation, HTML ID checks, frontend mirror checks, and JavaScript syntax validation.
- `.github/workflows/deploy-daiko.yml` — guarded Fly.io deployment.

## Keeping the two deployments aligned

The GitHub Pages app and Fly.io app serve the same frontend. When changing the main page or a shared frontend asset, update its matching copy under `backups/` in the same commit:

- `index.html` ↔ `backups/index.html`
- `commerce-ui.css` ↔ `backups/commerce-ui.css`
- `commerce-ui.js` ↔ `backups/commerce-ui.js`
- `daiko-refinements.css` ↔ `backups/daiko-refinements.css`

The validation workflow enforces these pairs and checks that relative frontend assets are mirrored for Fly. The Fly backend explicitly serves `/daiko-refinements.css` alongside the commerce assets.

## Local checks

From the repository root:

```bash
python -m py_compile backups/main.py backups/telegram_login.py backups/delivery.py
node --check commerce-ui.js
```

GitHub Actions also extracts and syntax-checks inline scripts from the storefront and mini-games.

## Deployment and data safety

The Fly app stores SQLite under `/app` (configured by `DATA_DIR` in `backups/fly.toml`). No persistent Fly volume is declared in this repository. A Machine replacement can therefore lose database data. The deployment workflow deliberately refuses a push-triggered deploy unless the commit message contains `[ephemeral-db-ok]`; manual deployment requires a separate explicit acknowledgement. Do not approve a deploy until database persistence and backups have been reviewed.

## Security notes

- Telegram Web App `initData` is validated server-side before account actions.
- Browser login uses Telegram OIDC, PKCE, state cookies, and origin checks.
- Administrative actions are authorized server-side; UI visibility is not an authorization boundary.
- Game rewards are recorded server-side and require administrator review before coins become spendable.
- Keep bot tokens, Telegram OIDC credentials, and Fly API tokens in deployment secrets or environment variables. Never commit them.
