# Baseplate

A **modular monolith** you can carry into any job: one shell (auth, RBAC, audit, DB,
UI) plus business tools that are discovered at startup from a manifest file.

> The shell is written once. A tool is a folder. Adding one requires **zero**
> changes to core code — no route table, no nav entry, no permission decorator,
> no frontend file.

Runs with **no infrastructure** (SQLite), and switches to **Postgres with
schema-per-tool** by changing one env var.

---

## Quickstart

```bash
# backend
cd apps/backend && uv sync && cd ../..
# frontend
npm install

make dev
# backend  http://localhost:8000/docs
# frontend http://localhost:5173
```

Sign in with a demo identity (no password prompt — click the user):

| User | Permissions | What they see |
|---|---|---|
| `admin` | `*` (superadmin) | every tool, every endpoint |
| `analyst` | `hello-world:read`, `notes:read/write` | both tools, full notes CRUD |
| `viewer` | `hello-world:read` | Hello World only; `/secret` returns 403 |

Nine tests, no fixtures to install:

```bash
make test    # cd apps/backend && uv run pytest -q   -> 9 passed
```

Docker:

```bash
docker compose up --build                     # sqlite
docker compose --profile pg up -d             # postgres (schema-per-tool)
```

---

## The five rules this repo encodes

1. **A tool is a folder.** `app/tools/<id>/{manifest.json, router.py, models.py, __init__.py}`.
2. **The manifest is the whole contract.** Nav, permissions, endpoint list, resource
   caps. If the shell needs to know it, it is in that JSON.
3. **Authorization is deny-by-default.** An endpoint not listed in
   `manifest.api_endpoints` is rejected before it runs — even for superadmin.
4. **The frontend never names a tool.** It renders `/api/v1/tools/registry`, which
   is already filtered by the caller's permissions.
5. **One config lever.** `DEPLOYMENT_PROFILE=local-demo|staging|production` decides
   strictness. No `if DEBUG` spread across the codebase.

---

## How a request flows

```
GET /api/tools/notes/notes
  │
  ├─ RequestIdMiddleware        adds X-Request-Id (outermost)
  ├─ SecurityHeadersMiddleware  nosniff, DENY, referrer policy
  ├─ CORSMiddleware             explicit origin allowlist
  ├─ AuditMiddleware            who/what/when/duration → JSON log (innermost)
  │
  ├─ require_tool_permissions   ← ROUTER-LEVEL dependency, runs first
  │     1. tool_id from path
  │     2. manifest from registry
  │     3. match method+path against api_endpoints[]  (deny if absent)
  │     4. user permissions ⊇ required, or superadmin wildcard
  │
  └─ handler  (Depends(get_db), Depends(get_current_user) if it needs identity)
```

---

## File map

| File | Why it exists |
|---|---|
| `app/core/manifest.py` | `ToolManifest` — the only contract. Validates id, methods, tags. |
| `app/core/registry.py` | In-memory registry + lazy module import. |
| `app/core/discovery.py` | Scans `app/tools/`, parallel loads, optional signature/hash check. |
| `app/core/rbac.py` | **The important file.** Manifest-driven deny-by-default. |
| `app/core/deps.py` | Cookie-first JWT; permissions re-read from DB each request. |
| `app/core/audit.py` | 3 middlewares; audit trail with zero handler code. |
| `app/main.py` | Lifespan: db → discover → register → **mount loop**. |
| `app/tools/hello_world/` | Smallest tool: routing + RBAC proof. |
| `app/tools/notes/` | Persistence tool: own table, CRUD, soft delete. |
| `scripts/create_tool.py` | Scaffolder — the only build step a team needs. |
| `apps/frontend/src/Home.tsx` | Overview page driven by the registry. |
| `apps/frontend/src/ToolPage.tsx` | **Generic tool page**: pages + API console from the manifest. |
| `packages/shared-interfaces/` | The same contract in TypeScript. |

---

## Add a tool in 20 seconds

```bash
make new-tool ID=time-off NAME="Time Off" CATEGORY=ops
# or:
cd apps/backend && uv run python scripts/create_tool.py --id time-off --name "Time Off"
```

That writes a manifest + router + models with working CRUD stubs. Restart the
backend; the tool appears in the nav, its page renders, and its endpoints are
live and permission-gated.

Then grant the new permissions to a user (see `DEMO_USERS` in
`app/infrastructure/database.py`) and you are done — no core files touched.

### Prove the guard rail

`app/tools/notes/router.py` contains `GET /_undeclared`, which is **not** in
`manifest.json`:

```bash
curl -b cookie.txt localhost:8000/api/tools/notes/_undeclared
# {"detail":"GET /_undeclared is not declared in notes/manifest.json"}
```

That is the difference between "we remembered to add a decorator" and
"it is structurally impossible to forget".

---

## SQLite vs Postgres

| | SQLite (default) | Postgres |
|---|---|---|
| Boot | zero setup | `docker compose --profile pg up -d` |
| Schemas | flat | `notes.notes`, `core.users` — one namespace per tool |
| Use for | local dev, demos, tests | staging/prod, real isolation |

`settings.tool_schema()` is the only place that knows the difference:

```python
__table_args__ = {"schema": settings.tool_schema("notes")} if settings.use_postgres else {}
```

---

## What this deliberately leaves out

Kept small on purpose — each of these is a weekend, not a footnote:

- **Alembic.** Dev uses `create_all`; see `docs/PRODUCTION_NOTES.md` for the exact
  multi-schema `env.py` + advisory-lock pattern to add before your first prod deploy.
- **Redis / Celery.** Add when you have a job that outlives a request.
- **LLM gateway.** The Baseplate pattern (per-tool token caps, PII redaction,
  circuit breaker) belongs in `app/infrastructure/llm_gateway/` behind one
  `complete()` function.
- **Sandboxing.** In-process tool loading is fine for first-party tools; see
  `docs/PRODUCTION_NOTES.md` before accepting third-party code.
- **Review/approval workflow.** Add a `core/review/` package with a
  `LockableResource` protocol per tool — that is the one abstraction worth copying
  wholesale, once you have a domain that needs sign-off.

---

## Checklist for the first week at a new job

1. `make dev` works, `make test` passes → you have a running platform shell.
2. Replace `DEMO_USERS` with real identity (OIDC/AD): touch `core/deps.py` only.
3. Add Alembic (`docs/PRODUCTION_NOTES.md`) and point `DATABASE_URL` at Postgres.
4. Scaffold the first real tool: `make new-tool ID=<domain-thing> ...`.
5. Add CI: `ruff` + `pytest` + `tsc --noEmit` + OpenAPI drift check.
6. Ship it. The second tool costs hours, not days — that is the whole point.
