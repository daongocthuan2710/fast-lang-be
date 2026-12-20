---
paths:
  - "src/**/*.py"
---

# Architecture

## Keep it simple

This is a modular monolith: one deployment, one database, clear modules. Modules share a process, so
nothing but these rules keeps them apart. `lint-imports` checks them, using the contracts in
`pyproject.toml`.

## Who may import whom

| Package | Owns | May import |
| --- | --- | --- |
| `core/` | Settings, database, shared dependencies, `AppError` | Nothing else from `fastlang` |
| `integrations/` | Clients for outside services, each behind a protocol | `core` |
| `modules/<name>/` | One feature: its endpoints, rules and tables | `core`, `integrations`, another module's `public.py` |
| `main.py`, `worker.py` | Wiring | Everything |

The five contracts:

1. `core` and `integrations` do not import `modules`, `main` or `worker`.
2. `core` does not import `integrations`.
3. The seven modules are independent, except for imports of another module's `public.py`.
4. Inside a module, layers import downwards only.
5. `domain.py` does not import `fastapi`, `sqlalchemy`, `redis` or `httpx` directly.

## Layers inside a module

```text
router > dependencies > service > repository > models > domain
```

A layer may skip levels: `router` can call `domain`. It may never import upwards. The contract covers
only these six files. `schemas.py`, `exceptions.py`, `public.py` and helper files are not checked, so
keep them in line by hand: `exceptions.py` and `schemas.py` import no layer of their module.

- **router**: reads the request, calls one use case, shapes the response. Cookies, redirects and
  status codes live here. No queries.
- **service**: one async function per use case. It owns the transaction and commits its own work.
  Helpers that do not commit start with `_`.
- **repository**: queries. It never commits or rolls back, so a service can combine several calls
  in one transaction.
- **domain**: decisions as plain functions. Pass in the current time and the loaded values.

## Using another module

Import from its `public.py` and nowhere else:

```python
from fastlang.modules.auth.public import CurrentUser
```

If what you need is not there, export it from `public.py` on purpose, and keep that list short. Do not
query another module's tables or import its models. If two modules need each other, the boundary is
wrong: move the shared part, or let the caller pass the data in.

## Errors

Raise an `AppError` subclass from the module's `exceptions.py`. `main.py` turns it into
`{"code", "message"}` with the status and any headers it carries. Clients depend on `code`, so do not
rename one.
