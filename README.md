# Fast Lang API

Sign-in for the web app: email and password, Google, password reset, and rotating refresh tokens.
FastAPI, PostgreSQL for accounts and tokens, Redis for the failed sign-in counter.

## Run it

```bash
docker compose up -d
python3.13 -m venv .venv && .venv/bin/pip install -e '.[dev]'
cp .env.example .env            # then set JWT_SECRET
.venv/bin/alembic upgrade head
.venv/bin/uvicorn --factory fastlang.main:create_app --reload
```

API docs: http://localhost:8000/docs. Reset emails: http://localhost:8025.

## Test it

```bash
docker compose exec postgres createdb -U fastlang fastlang_test   # once
.venv/bin/pytest
.venv/bin/ruff check . && .venv/bin/ruff format --check .
.venv/bin/lint-imports   # module and layer boundaries
.venv/bin/pyright src
```

`TEST_DATABASE_URL` and `TEST_REDIS_URL` point the tests elsewhere. They empty every table, so
they refuse a database whose name does not end in `_test`.

## Layout

One API, split by module in `src/fastlang/`: `core/` (settings, database, errors), `integrations/`
(outside services) and `modules/` (one folder per feature). Only `auth` is built so far. The rules
are in [CLAUDE.md](CLAUDE.md) and `.claude/rules/`.

## Endpoints

All under `/api/auth`. Errors look like `{"code": "...", "message": "..."}`.

| Endpoint | Does |
| --- | --- |
| `POST /signup`, `POST /login` | Return an access token and set the refresh cookie |
| `POST /refresh` | Swaps the refresh cookie for a new one and returns a new access token |
| `POST /logout` | Ends this session |
| `GET /me` | The signed-in user. Needs `Authorization: Bearer <access token>` |
| `POST /password/forgot` | Emails a link. Same answer whether or not the account exists |
| `POST /password/reset` | Takes `token` and `password`, ends every session |
| `GET /google/login` | Open with a full page navigation, not `fetch` |

To protect another route, take `user: CurrentUser` from `fastlang.modules.auth.public`.

## What the web app must do

- Keep the access token in memory only. On page load, call `/refresh` to get one.
- Send `credentials: "include"` on every `/api/auth` call.
- On `409 refresh_in_progress`, another tab just refreshed: wait a moment and call `/refresh` again.
- Serve three pages: `/auth/callback` (calls `/refresh`, then continues), `/login` (shows
  `?error=` from Google sign-in), and `/reset-password` (reads the token after `#token=`).

## Rules worth knowing

- **Refresh tokens** work once and last 14 days unused, 90 days at most. Reusing an old one ends
  that session. Within 10 seconds of rotation, reuse gets a 409 and no token instead, because it
  is usually two tabs racing.
- **Failed sign-ins** are limited over 15 minutes: 5 per email and IP, 20 per email, 50 per IP.
  If Redis is down, password sign-in answers 503.
- **Linking Google** to an existing password account happens only if Google hosts that mailbox
  (Gmail or Workspace). If the account's email was never verified, its password and sessions are
  removed first, since someone else may have created it.

## Production

Set `ENVIRONMENT=production`. This makes cookies `Secure` and requires https URLs and SMTP.
The web app and API must share a site (such as `app.example.com` and `api.example.com`), or
browsers will not send the refresh cookie. Behind a proxy, run uvicorn with `--proxy-headers` and
`--forwarded-allow-ips=<proxy IP>`, or every visitor will share one IP and one attempt limit.
