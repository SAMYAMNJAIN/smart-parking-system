"""MongoDB connection. The same code works for standalone mongod and for mongos.

Switch between them by changing MONGO_URI in .env:
    standalone: mongodb://localhost:27017
    sharded   : mongodb://localhost:27030   (mongos)
"""
from pymongo import MongoClient
from pymongo.database import Database

from backend.app.config import get_settings

_client: MongoClient | None = None


def get_client() -> MongoClient:
    global _client
    if _client is None:
        s = get_settings()
        _client = MongoClient(s.MONGO_URI, tz_aware=True, serverSelectionTimeoutMS=5000)
    return _client


def set_client(client: MongoClient) -> None:
    """Used by tests to inject a client."""
    global _client
    _client = client


def get_db() -> Database:
    return get_client()[get_settings().MONGO_DB]


def deployment_info(client: MongoClient | None = None) -> dict:
    """Detect whether we are talking to standalone mongod, a replica set, or mongos."""
    client = client or get_client()
    hello = client.admin.command("hello")
    if hello.get("msg") == "isdbgrid":
        mode = "sharded"
    elif hello.get("setName"):
        mode = "replica_set"
    else:
        mode = "standalone"
    info = {"mode": mode, "hosts": hello.get("hosts"), "set_name": hello.get("setName")}
    try:
        info["version"] = client.server_info().get("version")
    except Exception:  # pragma: no cover
        info["version"] = None
    return info
