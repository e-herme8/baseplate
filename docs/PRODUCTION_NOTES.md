# Production notes — the five things to add before real traffic

The starter is intentionally small. These are the upgrades that matter, in order.

---

## 1. Alembic (do this first)

`create_all` is fine for dev and fatal for prod: it cannot express a destructive
change and it silently ignores drift.

```bash
cd apps/backend && uv add --dev alembic
uv run alembic init -t async ../infrastructure/migrations
```

`env.py` — three non-obvious requirements:

```python
# a) Multi-schema support
context.configure(connection=connection, target_metadata=target_metadata,
                  include_schemas=True, compare_type=True)

# b) Import every tool's models so metadata is complete, without core knowing tools
from pathlib import Path
import importlib
for tool_dir in Path("app/tools").iterdir():
    if tool_dir.is_dir() and (tool_dir / "models.py").exists():
        importlib.import_module(f"app.tools.{tool_dir.name}.models")

# c) Advisory lock — concurrent replicas must not race
_MIGRATION_LOCK_KEY = 727_001_001
connection.execute(text(f"SELECT pg_advisory_lock({_MIGRATION_LOCK_KEY})"))
```

Then:

- Run `alembic upgrade head` in the **container entrypoint** or a CI deploy step,
  never at app startup (N workers × migrations = deadlock).
- Add a **startup check** that compares `SELECT version_num FROM core.alembic_version`
  against the head on disk and *refuses to boot* when they differ, unless
  `DEPLOYMENT_PROFILE=local-demo`. Failing closed here prevents the classic
  "new code, old schema" 500-storm.

---

## 2. Identity provider

Everything is behind `app/core/deps.py::get_current_user`. Replace the body, keep
the shape `{id, username, roles, permissions}`:

- **OIDC (any standards-compliant identity provider):** verify the ID token with the provider's
  JWKS, map group claims → `permissions`, keep group→permission mapping in the DB
  (not in the token) so revocation is immediate.
- Keep the cookie (httpOnly, `SameSite=Lax`, `Secure` in production) and add
  CSRF double-submit: any mutating request must echo the `csrf_token` cookie in
  an `X-CSRF-Token` header.
- Never let the token be the source of truth for permissions — re-read them
  per request, as this starter already does.

---

## 3. Signing tools (only if more than one team ships them)

`app/core/discovery.py` already checks `routerHash` when the manifest declares it.
To require signatures:

```bash
# once, offline
python - <<'PY'
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
k = Ed25519PrivateKey.generate()
open("tool_signing.key","wb").write(k.private_bytes_raw())
print(k.public_key().public_bytes_raw().hex())   # -> TOOL_SIGNING_PUBLIC_KEY
PY

# per tool
openssl dgst -sha256 -sign tool_signing.key -out manifest.json.sig manifest.json
sha256sum router.py    # -> "routerHash" in manifest.json
```

With `TOOL_SIGNING_PUBLIC_KEY` set, an unsigned or tampered tool is skipped at
discovery with an error log — it does not break startup, it just never exists.

---

## 4. Sandboxing third-party tool code

In-process `importlib` loading means a tool can read `os.environ`, the DB DSN and
every other tool's memory. If tools come from other teams, move to one of:

| Approach | Isolation | Effort |
|---|---|---|
| Subprocess + stripped env + rlimits | process | low — enough for semi-trusted |
| Container per tool (`docker run --network=none`) | kernel namespaces | medium |
| gVisor / Firecracker / k8s + seccomp | strong | high |

Minimum viable hardening if you stay in-process:
- a dedicated DB role per tool with `FORCE ROW LEVEL SECURITY` on its schema;
- `SANDBOX_ENV_STRIP_PATTERNS` globs to remove `*_KEY`, `*_SECRET`, `*_TOKEN`;
- memory/CPU limits and a per-tool concurrency semaphore.

And say it out loud in your threat model: **process isolation is not a security
boundary against RCE.** Plan for the day a tool is compromised.

---

## 5. Observability + contract drift

- **Structured logs** — already JSON; make sure request id, user, tool_id and
  duration are indexed in your log platform.
- **Metrics** — `/metrics` with request count/latency per route *and per tool_id*;
  that per-tool split is what tells you which team's tool is melting prod.
- **OpenAPI drift** — commit the generated spec and fail CI when it differs from
  the running app:
  ```bash
  python -c "import json;from app.main import app;print(json.dumps(app.openapi(),indent=2))" > openapi.json
  git diff --exit-code openapi.json || (echo "OpenAPI drifted — commit the new spec" && exit 1)
  ```
  Then generate the frontend types from it (`openapi-typescript`) instead of
  hand-writing request/response interfaces.

---

## Deployment checklist

- [ ] `DEPLOYMENT_PROFILE=production` (hides `/docs`, forces secure cookies)
- [ ] `SECRET_KEY` from a secret manager, ≥ 32 bytes, rotated
- [ ] `DATABASE_URL` to managed Postgres; pool sized per replica
- [ ] migrations run in the deploy pipeline, not at boot
- [ ] healthcheck wired to the orchestrator's restart policy
- [ ] `CORS_ORIGINS` exact origin list — no wildcards with credentials
- [ ] rate limiting enabled at the edge *and* in-app
- [ ] audit retention policy defined (and immutable storage if regulated)
- [ ] backups + a **restore drill** (an untested backup is a rumour)
