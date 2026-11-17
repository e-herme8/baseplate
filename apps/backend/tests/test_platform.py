"""The three behaviours that make the platform a platform.

If these pass, a new tool can ship without touching core code — and cannot
accidentally expose an endpoint.
"""


def test_health_is_public(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["database"] is True


def test_discovery_registers_tools_from_disk(admin):
    response = admin.get("/api/v1/tools/registry")
    assert response.status_code == 200
    ids = {t["id"] for t in response.json()["data"]}
    assert {"hello-world", "notes"} <= ids


def test_registry_is_filtered_by_permissions(client):
    client.post("/api/v1/auth/login", json={"username": "viewer", "password": "viewer"})
    ids = {t["id"] for t in client.get("/api/v1/tools/registry").json()["data"]}
    assert "hello-world" in ids
    assert "notes" not in ids  # viewer holds no notes:* permission


def test_tool_route_is_reachable_without_being_mounted_in_core(analyst):
    response = analyst.get("/api/tools/hello-world/greet", params={"name": "world"})
    assert response.status_code == 200
    assert response.json()["data"]["message"] == "Hello, world!"


def test_undeclared_endpoint_is_denied_even_for_superadmin(admin):
    """/_undeclared exists in router.py but not in manifest.json."""
    response = admin.get("/api/tools/notes/_undeclared")
    assert response.status_code == 403
    assert "not declared" in response.json()["detail"]


def test_permission_enforced_per_endpoint(viewer):
    assert viewer.get("/api/tools/hello-world/greet").status_code == 200
    assert viewer.get("/api/tools/hello-world/secret").status_code == 403


def test_notes_crud_roundtrip(analyst):
    created = analyst.post("/api/tools/notes/notes", json={"title": "Q3 close", "body": "check"})
    assert created.status_code == 201
    note_id = created.json()["data"]["id"]

    listed = analyst.get("/api/tools/notes/notes").json()["data"]
    assert any(n["id"] == note_id for n in listed)

    assert analyst.get(f"/api/tools/notes/notes/{note_id}").status_code == 200
    assert analyst.delete(f"/api/tools/notes/notes/{note_id}").status_code == 200
    assert analyst.get(f"/api/tools/notes/notes/{note_id}").status_code == 404


def test_audit_middleware_recorded_the_calls(admin):
    admin.get("/api/tools/hello-world/greet")
    events = admin.get("/api/v1/tools/audit/events").json()["data"]
    assert any(e["path"] == "/api/tools/hello-world/greet" for e in events)
    assert all("request_id" in e and "duration_ms" in e for e in events)


def test_request_id_header_is_returned(client):
    response = client.get("/health")
    assert response.headers.get("X-Request-Id")
