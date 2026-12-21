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
| `app/engine/base.py` | `StepType` ABC — what a node must declare (ports, config, execute). |
| `app/engine/resolver.py` | Kahn topological sort, cycle detection, downstream traversal. |
| `app/engine/executor.py` | Runs the DAG, skips unchanged branches, cascades staleness. |
| `app/engine/excel_io.py` | The only file that knows openpyxl; read sheets → rows, rows → xlsx. |
| `app/tools/excel_flow/` | The node tool: canvas API + demo fixture. |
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

## Excel Flow — the node engine

The second half of the platform: a **DAG of nodes over a spreadsheet**. Same
provider pattern as a tool (it is one, `excel-flow`), but the value is the
engine underneath.

```
load_excel ─▶ filter_rows ─▶ formula ─▶ aggregate ─▶ join ─▶ formula ─▶ validate ─▶ export_excel
                                   (load_targets ┘)
```

**13 node types**: `load_excel`, `manual_entry`, `filter_rows`, `sort_dedupe`,
`top_n`, `join`, `union`, `aggregate`, `pivot`, `formula`, `ai_classify`,
`validate`, `export_excel`.

Three behaviours make it a workflow engine rather than a script:

1. **Incremental re-runs.** Every step stores a checksum of *config + upstream
   output checksums*. Unchanged branches report `skipped` — editing one node
   does not re-run the DAG.
2. **Cascade staleness.** `PATCH` a node's config and the executor marks every
   downstream node `stale`, so the canvas shows what needs re-running.
3. **Named ports.** Edges bind `output_key → input_key`, which is how `join`
   takes two upstream tables and `validate` emits both `data` and `report`.

Node contracts are tiny, which is why 13 of them fit in four files:

```python
class FilterRowsStep(StepType):
    type_id = "filter_rows"
    input_schema  = {"data": InputSpec("data", "Rows")}
    output_schema = {"data": OutputSpec("data", "Filtered", "table")}
    config_schema = {...}          # JSON Schema, validated on save

    async def execute(self, ctx):   # ctx.table("data") -> list[dict]
        ...
        return {"data": StepOutput("data", "table", rows, len(rows))}
```

**Formulas** are parsed with `ast` and a node whitelist — never `eval()` — so a
formula from the browser cannot import, index or call out. Supported:
`{column}` refs, `+ - * / ^`, comparisons, `ROUND / ABS / MIN / MAX / IF / SUM`.

**Preview at every stage**

Selecting a node opens a spreadsheet pane under the canvas — column letters,
row numbers, typed cells, pagination, and a draggable splitter so you can give
the grid most of the screen. Two modes:

- **Step output** — what that node produced, including every output port
  (`validate` exposes `data` *and* `report`).
- **Workbook** — the source `.xlsx` with a tab per sheet (`Sales 74`,
  `Targets 4`, `Products 3`), which is how you keep cross-sheet dependencies
  visible while looking at the node that consumes them.

**Live formulas on export**

`formula` nodes record lineage (`derived_columns`), which travels down the DAG
and reaches the exporter. Exported workbooks get a `<sheet> (live)` tab where
those cells are real Excel formulas — `=ROUND(((B2/D2)*100),1)` — so editing an
input cell recalculates the result in Excel instead of showing a dead number.
Aggregations still export as values; that limitation is deliberate and visible.

**Try the demo**

```bash
make dev
# sign in as analyst -> Excel Flow -> "demo" -> ▶ Run
```

It loads `samples/demo-sales.xlsx` (74 orders, 3 sheets), drops zero-unit rows,
computes revenue, aggregates by region, joins half-year targets, computes
attainment, validates and writes a formatted workbook you can download.

Expected output:

| region | revenue | orders | target | attainment |
|---|---|---|---|---|
| East | 8,793.88 | 18 | 8,400 | 104.7% |
| North | 8,320.78 | 18 | 8,900 | 93.5% |
| South | 9,168.83 | 18 | 9,600 | 95.5% |
| West | 8,311.93 | 18 | 9,000 | 92.4% |

The demo workbook ships in `apps/backend/samples/demo-sales.xlsx` — open it in
Excel, edit real numbers, upload it through the canvas, re-run. The DAG does not
care where the rows came from.

### Schema changes during development

`create_all()` creates missing tables but never alters existing ones. So that a
`git pull` which adds a column doesn't break your local database, startup runs
`sync_additive_columns()` (`app/infrastructure/db_migrate.py`):

```
ALTER TABLE wp_step_outputs ADD COLUMN meta JSON
```

It only ever **adds** columns — drops, renames and retypes still belong to
Alembic (see `docs/PRODUCTION_NOTES.md`). If you want a clean slate anyway:

```bash
make reset-db     # deletes apps/backend/data/dev.db
```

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
