# Adding a tool

Two paths. Both end with zero changes to core code.

---

## A. Generator (recommended)

```bash
make new-tool ID=time-off NAME="Time Off" CATEGORY=ops
```

Creates:

```
app/tools/time_off/
├── __init__.py
├── manifest.json     permissions, apiEndpoints, frontendPages, databaseSchema
├── router.py         working in-memory CRUD
└── models.py         SQLAlchemy model in schema "time_off"
```

Restart the backend. The tool appears in the nav, its page renders and its
endpoints are permission-gated. Nothing else to wire.

To go from in-memory to persisted: swap the list in `router.py` for the model in
`models.py` and add `db: AsyncSession = Depends(get_db)` to the handlers.

---

## B. By hand

1. `mkdir app/tools/my_tool && touch app/tools/my_tool/__init__.py`
2. `manifest.json`:

```json
{
  "id": "my-tool",
  "name": "My Tool",
  "version": "1.0.0",
  "description": "…",
  "tags": ["ops"],
  "permissions": [{ "id": "my-tool:read", "name": "View My Tool" }],
  "apiEndpoints": [
    { "id": "list", "method": "GET", "path": "/items",
      "requiredPermissions": ["my-tool:read"] }
  ],
  "frontendPages": [
    { "id": "home", "route": "/", "label": "My Tool",
      "showInNav": true, "requiredPermissions": ["my-tool:read"] }
  ]
}
```

3. `router.py`:

```python
from fastapi import APIRouter
router = APIRouter()

@router.get("/items")
async def list_items():
    return {"data": []}
```

4. Restart. Done.

---

## Rules of the road

| Rule | Why |
|---|---|
| **Declare every endpoint** in `apiEndpoints` | Undeclared = 403. The manifest is the auth table. |
| Use the `{ "data": … }` envelope | One response shape for the whole platform. |
| Prefix permission ids with the tool id | `notes:write`, not `write` — collisions are silent otherwise. |
| Keep tables in your own schema | `settings.tool_schema("my-tool")`; cross-tool joins are how monoliths rot. |
| Never import another tool's module | If you need shared logic, it belongs in `app/core/`. |
| Return 404 for missing rows, 403 for permissions | The frontend distinguishes them (403 ≠ re-login). |
| Soft-delete (`deleted_at`) | Audit trails and approvals need history. |
| No business logic in the router | `services/` — routers stay thin and testable. |

---

## Checklist before you call it done

- [ ] `manifest.json` id matches the folder name (`my-tool` ↔ `my_tool`)
- [ ] every route is declared, with the right `requiredPermissions`
- [ ] `frontendPages[].requiredPermissions` matches what the page needs
- [ ] a test asserts a user **without** the permission gets 403
- [ ] a test asserts an **undeclared** route gets 403
- [ ] added to `DEMO_USERS` (dev) or your role model (prod)
- [ ] if it calls an LLM: set `maxLlmTokensPerMinute` in the manifest
