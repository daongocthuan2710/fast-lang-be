---
paths:
  - "src/fastlang/main.py"
  - "src/fastlang/worker.py"
  - "src/fastlang/core/**"
  - "src/fastlang/**/__init__.py"
  - "migrations/**"
  - "alembic.ini"
  - "pyproject.toml"
---

# Architecture: wiring and adding structure

## main.py

`create_app()` adds CORS and the error handlers, and mounts every module router under `/api`. Each
router carries its own prefix, so `auth` ends up at `/api/auth`. The lifespan creates the engine, Redis
and the provider clients, puts them on `app.state`, and closes them on shutdown. Nothing connects at
import time.

Code reaches `app.state` only through dependencies: `SettingsDep`, `SessionDep` and `RedisDep` from
`core/deps.py`, or ones in a module's `dependencies.py`.

## worker.py

The Dramatiq entry point, empty until R3. Like `main.py` it only wires things together: actors call the
same service functions as the routers.

## core/

- `config.py`: `Settings`, the only place that reads environment variables. Add new ones to
  `.env.example` too.
- `db.py`: `Base`, the engine, the sessionmaker and `now()`.
- `deps.py`: dependencies shared by every module.
- `errors.py`: `AppError`.

Put something in `core/` only if it belongs to no feature and several modules need it.

## Adding a module

1. Create `router.py` and `public.py` in `modules/<name>/`.
2. Add the router to `MODULE_ROUTERS` in `main.py`.
3. Add the module to contracts 3 and 4 in `pyproject.toml`.
4. If it has tables, import its `models.py` in `migrations/env.py`. Otherwise Alembic does not see
   them, and once they exist it will try to drop them.

## Migrations

Alembic compares the database with `fastlang.core.db.Base.metadata`. Never edit a migration that has
been applied; add a new one. `alembic check` must find nothing left to generate.

## When to add more structure

| Proven need | First step |
| --- | --- |
| A slow query | Fix the query or add an index, then consider a cache |
| Work that must survive the request | A Dramatiq job that is safe to run twice (R3) |
| A database write and an event that must agree | An outbox row in the same transaction (R3) |
| A second provider for a service | Another file next to `base.py` |
| A file that is hard to read | Split out a helper file, still flat |

Do not add generic repositories, base services, a dependency injection container or a new broker for
needs that have not shown up yet.
