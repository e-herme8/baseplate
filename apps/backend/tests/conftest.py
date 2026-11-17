"""Test fixtures.

Env vars must be set BEFORE importing the app, because Settings() reads them at
import time. That is a real constraint of pydantic-settings worth knowing.
"""

import os
import tempfile
from pathlib import Path

_tmp = Path(tempfile.mkdtemp()) / "test.db"
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_tmp}"
os.environ["DEPLOYMENT_PROFILE"] = "local-demo"
os.environ["RBAC_STRICT_LOCAL"] = "true"
os.environ["SECRET_KEY"] = "test-secret-key-with-at-least-32-bytes-01"

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def login(client: TestClient, username: str, password: str | None = None) -> TestClient:
    password = password or username
    response = client.post("/api/v1/auth/login", json={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return client


@pytest.fixture()
def admin(client):
    return login(client, "admin")


@pytest.fixture()
def analyst(client):
    return login(client, "analyst")


@pytest.fixture()
def viewer(client):
    return login(client, "viewer")
