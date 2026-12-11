import os
import tempfile

import pytest

# Tests run against TEST_DATABASE_URL (e.g. PostgreSQL in CI) or a throwaway SQLite file.
_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{_tmp}/test.db"
os.environ["ADMIN_PASSWORD"] = "secret"
os.environ["FRONTEND_DIST"] = _tmp  # no built frontend in tests

from fastapi.testclient import TestClient  # noqa: E402

from app import db as dbmod  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture()
def client():
    dbmod.Base.metadata.drop_all(dbmod.engine)
    with TestClient(app) as c:  # startup creates tables and loads the seed CSVs
        yield c


@pytest.fixture()
def auth(client):
    token = client.post("/api/login", json={"password": "secret"}).json()["token"]
    return {"Authorization": f"Bearer {token}"}
