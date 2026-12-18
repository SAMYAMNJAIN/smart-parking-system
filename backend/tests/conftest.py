"""Tests run against a REAL MongoDB using a throwaway database (SmartParkingTestDB).
Your application database is never touched.

    python -m pytest -q                                   # standalone (MONGO_URI from .env)
    $env:TEST_MONGO_URI="mongodb://localhost:27030"; python -m pytest -q    # sharded via mongos
"""
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["MONGO_DB"] = "SmartParkingTestDB"
if os.getenv("TEST_MONGO_URI"):
    os.environ["MONGO_URI"] = os.environ["TEST_MONGO_URI"]

from backend.app.config import get_settings  # noqa: E402

get_settings.cache_clear()

from fastapi.testclient import TestClient  # noqa: E402
from pymongo import MongoClient  # noqa: E402

from backend.app.database import connection  # noqa: E402
from backend.app.database import setup as S  # noqa: E402
from backend.app.utils.security import hash_password  # noqa: E402

USE_MOCK = os.getenv("TEST_MONGOMOCK") == "1"   # only for offline smoke tests (no geo support)


@pytest.fixture(scope="session")
def mongo():
    if USE_MOCK:
        import mongomock
        client = mongomock.MongoClient(tz_aware=True)
        connection.deployment_info = lambda client=None: {"mode": "mock", "version": "mock"}
    else:
        client = MongoClient(get_settings().MONGO_URI, tz_aware=True, serverSelectionTimeoutMS=3000)
        try:
            client.admin.command("ping")
        except Exception as e:
            pytest.skip(f"MongoDB not reachable: {e}")
    connection.set_client(client)
    client.drop_database("SmartParkingTestDB")
    db = client["SmartParkingTestDB"]
    S.ensure_collections(db)
    if not USE_MOCK:
        S.shard_collections(client, "SmartParkingTestDB", log=lambda m: None)
        S.ensure_indexes(db)
    else:
        for name, unique in [("users", "email"), ("vehicles", "registration_number")]:
            db[name].create_index(unique, unique=True)
        db.parking_slots.create_index([("parking_id", 1), ("slot_number", 1)], unique=True)
    for name, email, role in [("Admin", "admin@test.com", "admin"), ("Op", "op@test.com", "operator")]:
        db.users.insert_one({"name": name, "email": email, "password_hash": hash_password("Secret@123"),
                             "role": role, "is_active": True, "created_at": datetime.now(timezone.utc)})
    yield db
    client.drop_database("SmartParkingTestDB")


@pytest.fixture(scope="session")
def client(mongo):
    from backend.app.main import app
    with TestClient(app) as c:
        yield c


def login(client, email, pw="Secret@123"):
    r = client.post("/auth/login", json={"email": email, "password": pw})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}
