# DAIKO deployment notes

## Important: do not deploy until these checks are complete

### 1. Confirm the Fly app name

There is currently a configuration mismatch:

- `backups/fly.toml` names the Fly app `daiko`.
- `index.html` sets `window.AK_CONFIG.apiBase` to `https://akatsuki-new.fly.dev`.

Those must refer to the same deployed backend. Confirm which Fly app currently hosts the live bot, then align the app name or the API URL. Do not guess: deploying to the wrong app can leave the public website calling an old backend.

### 2. Persistent database storage

The bot uses SQLite for balances, reward history, premium expiry, payment requests, bans and orders. The Fly root filesystem is ephemeral; the new configuration mounts a persistent volume at `/data`. The backend intentionally refuses to start on Fly if that mount is missing.

Check existing volumes first:

```bash
fly volumes list --app <APP_NAME>
```

If no volume named `daiko_data` exists in region `fra`, create one:

```bash
fly volumes create daiko_data --app <APP_NAME> --region fra --size 1
```

Do not create a duplicate if the volume already exists. A 1 GB Fly volume has a separate recurring charge. See the [Fly Volumes documentation](https://fly.io/volumes/).

**Back up the current live SQLite database before the first deployment that switches storage paths.** The startup migration can copy a database file present in the image's application directory into `/data/daiko.db`, but it cannot recover a database that exists only on an old Machine's ephemeral filesystem after that Machine has been replaced. Verify the backup and restore it to `/data/daiko.db` before enabling the new economy.

### 3. Required secrets and configuration

Keep these in the hosting provider's secret/environment settings, never in Git:

- `BOT_TOKEN` — Telegram bot token.
- `ADMIN_ID` — numeric Telegram ID of the administrator.
- `FRONTEND_ORIGIN` — the exact public frontend origin, currently `https://johanfrost-cloud.github.io`.
- `PUBLIC_BASE_URL` — the backend's public HTTPS origin, for Telegram browser login.
- `TELEGRAM_CLIENT_ID` and `TELEGRAM_CLIENT_SECRET` — optional Telegram OIDC browser login credentials.
- `CHANNEL_ID` — required only for the existing channel-approval workflow.

On Kerit Cloud, set `DATA_DIR` to the provider's persistent mounted storage directory. On Fly, `fly.toml` mounts `daiko_data` at `/data`.

### 4. Deploy

Run Fly commands from the `backups/` directory so its Dockerfile and `fly.toml` are used. After confirming the app name, volume, and database backup, deploy with:

```bash
fly deploy --config fly.toml
```

Then verify the website, `/api/submit`, Telegram bot commands, the service catalogue, and game submission/review flow. The game reward queue is intentionally manual-review; a browser score is never treated as proof by itself.
