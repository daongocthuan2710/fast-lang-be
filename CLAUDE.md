# Fast Lang API

Backend for an app that helps people practise for language exams. A modular monolith: one FastAPI
app, one PostgreSQL database, and Redis. Keep it easy to understand and to run by one person.

## Stack

Python 3.12+, FastAPI, Pydantic v2, SQLAlchemy 2 (async) with asyncpg, Alembic, Redis. Dramatiq
arrives in R3. `auth`, `chat` and `usage` (daily limits) are built. The other modules are empty
routers waiting for their release.

## Commands

Run from `fast-lang-be/`. README.md covers first-time setup.

```bash
.venv/bin/uvicorn --factory fastlang.main:create_app --reload
.venv/bin/alembic upgrade head
.venv/bin/pytest                # needs PostgreSQL and Redis
.venv/bin/ruff check . && .venv/bin/ruff format .
.venv/bin/lint-imports          # the architecture contracts
.venv/bin/pyright src
```

## Where things go

```text
src/fastlang/
  main.py          create_app(): routers, CORS, error handlers, lifespan
  worker.py        Dramatiq entry point (R3)
  core/            settings, database, shared dependencies, AppError
  integrations/    outside services: llm, mail, storage, events
  modules/         auth, usage, chat, writing, mistakes, knowledge, coach
tests/unit/<module>/    tests/integration/<module>/
```

## Hard rules

- A module imports another module only through its `public.py`.
- `core` imports neither `integrations` nor `modules`. `integrations` does not import `modules`.
- Inside a module: `router` > `dependencies` > `service` > `repository` > `models` > `domain`.
  Import downwards only.
- `service.py` commits. `repository.py` never does.
- `domain.py` does no I/O and does not import FastAPI, SQLAlchemy, Redis or httpx.
- Only `core/config.py` reads environment variables.
- Expected failures are `AppError` subclasses, and reach the client as `{"code", "message"}`.
- Endpoint paths, error codes, table names and applied migrations are contracts. Do not change
  them as a side effect of other work.
- Never log passwords, tokens or secrets. The one exception is `ConsoleMailer`, which prints reset
  links in development.
- Call a model only through `integrations/llm`. Tests and development without a key use `FakeLlm`.
- Never edit a chat prompt version that has been used: add the next one. See `chat/prompts.py`.
- When `lint-imports` fails, move the code. Do not loosen the contract.

## Details

| Rule file in `.claude/rules/` | Read it when |
| --- | --- |
| `architecture.md` | Changing anything in `src/`: who may import whom, and why |
| `architecture-file-organization.md` | Creating a file, class or function: where it goes |
| `architecture-structure.md` | Touching `main.py`, `worker.py`, `core/`, `pyproject.toml`, or adding a module, provider or dependency |
