import os
import sys
import tempfile

os.environ["DATABASE_URL"] = "sqlite:///" + os.path.join(tempfile.gettempdir(), "cb_test.db")
os.environ["JWT_SECRET"] = "test-secret"
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "backend"))

import pytest
from fastapi.testclient import TestClient

from app.database import Base, engine, init_db
from app.main import app


@pytest.fixture(autouse=True)
def fresh_db():
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    from app.database import _ensure_fts
    _ensure_fts()
    yield
    Base.metadata.drop_all(bind=engine)


@pytest.fixture
def client():
    return TestClient(app, raise_server_exceptions=False)


def make_user(client, email="alice@example.com", password="password123"):
    r = client.post("/api/v1/auth/register",
                    json={"email": email, "full_name": "Alice", "password": password})
    assert r.status_code == 201, r.text
    return r.json()


def auth_headers(token):
    return {"Authorization": f"Bearer {token}"}


def make_workspace(client, token, name="Acme Corp"):
    r = client.post("/api/v1/workspaces", json={"name": name, "industry": "Software"},
                    headers=auth_headers(token))
    assert r.status_code == 201, r.text
    return r.json()


def upload(client, token, ws_id, path):
    with open(path, "rb") as f:
        r = client.post(f"/api/v1/workspaces/{ws_id}/documents",
                        files={"file": (os.path.basename(path), f, "text/plain")},
                        headers=auth_headers(token))
    assert r.status_code == 201, r.text
    return r.json()


SAMPLES = os.path.join(os.path.dirname(__file__), "..", "docs", "sample_docs")
