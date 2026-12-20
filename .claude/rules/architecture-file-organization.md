---
paths:
  - "src/fastlang/modules/**"
  - "src/fastlang/integrations/**"
  - "tests/**"
---

# Architecture: where each thing goes

## Files in a module

Modules are flat: files, not subfolders. Create a file only when there is something to put in it. A
module that is not built yet has only `router.py` and `public.py`.

| What it is | File |
| --- | --- |
| Endpoint, cookie, redirect | `router.py` |
| Request or response shape (Pydantic) | `schemas.py` |
| FastAPI dependency, such as `CurrentUser` | `dependencies.py` |
| Use case: one async function that commits | `service.py` |
| Query | `repository.py` |
| Table (SQLAlchemy) | `models.py` |
| Rule or value with no I/O | `domain.py` |
| Expected failure, an `AppError` subclass | `exceptions.py` |
| What other modules may import | `public.py` |

A technical helper that only one module uses may have its own flat file in that module. `auth` has
three: `security.py` (hashing and JWTs), `google.py` (Google sign-in) and `login_limiter.py` (the
failed sign-in counter in Redis). `chat` has `prompts.py`, next to the prompt files it loads.

## Choosing between two places

- A decision that needs no I/O goes in `domain.py`, even if only one use case calls it.
- A dataclass used by `domain.py` lives in `domain.py`. A result that holds a table row, such as
  `SignedIn`, lives in `service.py`.
- A dependency used by several modules and tied to none goes in `core/deps.py`. One that knows about
  a feature stays in that module.
- An outside service that any module could use goes in `integrations/`.

## Integrations

Each service has a folder. The protocol goes in `base.py`, and each provider gets its own file:
`mail/base.py`, `mail/smtp.py`, `mail/console.py`. Modules depend on the protocol. Only `main.py` and
`worker.py` choose a provider.

## Tests

`tests/unit/<module>/` needs no database or Redis. `tests/integration/<module>/` goes through the API
with real PostgreSQL and Redis. Shared fixtures are in `tests/integration/conftest.py`, and those for
one module are in its own `conftest.py`.
