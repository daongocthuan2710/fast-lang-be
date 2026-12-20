# Fast Lang API

Sign-in (email and password, Google, password reset, rotating refresh tokens) and an IELTS tutor
chatbot. FastAPI, PostgreSQL for the data, Redis for the failed sign-in counter and daily limits.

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
(outside services) and `modules/` (one folder per feature). `auth`, `chat` and `usage` are built so
far. The rules are in [CLAUDE.md](CLAUDE.md) and `.claude/rules/`.

## Endpoints

Errors look like `{"code": "...", "message": "..."}`.

### Sign-in, under `/api/auth`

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

### Chat, under `/api/chat`

All need the access token.

| Endpoint | Does |
| --- | --- |
| `GET /conversations` | The user's conversations that have messages, last used first |
| `POST /conversations` | Starts one. It gets its title from its first message |
| `GET /conversations/{id}` | The conversation with its messages |
| `DELETE /conversations/{id}` | Deletes it and its messages |
| `POST /conversations/{id}/messages` | Takes `content` and streams the answer |

The answer is a stream of server-sent events: `start` (the saved question), many `delta` (pieces of
text), then `done` or `error` (the saved answer). The shapes are in `modules/chat/schemas.py`. To stop
an answer, close the request: the API stops the model and saves what it had written so far.

## Chatbot settings

Without `ANTHROPIC_API_KEY`, development uses a built-in provider that always gives the same answer.
Put a key in `.env` and restart to use Claude. Production refuses to start without one.

| Setting | Default | |
| --- | --- | --- |
| `LLM_MODEL` | `claude-opus-5-5` | Prices are in `integrations/llm/tokens.py` |
| `LLM_MAX_OUTPUT_TOKENS` | 4000 | Longest answer, thinking included |
| `LLM_TIMEOUT_SECONDS` | 90 | For a whole answer |
| `CHAT_DAILY_MESSAGES` | 30 | Per user. Resets at midnight in Vietnam |
| `CHAT_HISTORY_MESSAGES`, `CHAT_HISTORY_TOKENS` | 30, 8000 | How much of the chat is sent back |

Each answer is saved with its model, prompt version, tokens and cost in US dollars. If it was stopped
or failed, the output tokens are an estimate. If Redis is down, chat answers 503.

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
