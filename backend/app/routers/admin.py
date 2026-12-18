"""Admin: users, analytics (aggregation pipelines), database/sharding info, benchmark results."""
import json
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException

from backend.app.config import PROJECT_ROOT, get_settings
from backend.app.database.connection import deployment_info, get_client, get_db
from backend.app.models.schemas import RoleUpdate
from backend.app.utils.deps import audit, require_roles
from backend.app.utils.helpers import oid, serialize

router = APIRouter(prefix="/admin", tags=["admin"])
admin_only = require_roles("admin")
staff = require_roles("admin", "operator")


@router.get("/users")
def users(_: dict = Depends(admin_only)):
    return serialize(list(get_db().users.find().sort("created_at", -1).limit(500)))


@router.patch("/users/{user_id}/role")
def set_role(user_id: str, body: RoleUpdate, admin: dict = Depends(admin_only)):
    r = get_db().users.update_one({"_id": oid(user_id)}, {"$set": {"role": body.role}})
    if r.matched_count == 0:
        raise HTTPException(404, "User not found")
    audit(admin, "role_changed", user_id, {"role": body.role})
    return {"updated": True, "role": body.role}


@router.get("/audit-logs")
def audit_logs(_: dict = Depends(admin_only)):
    return serialize(list(get_db().audit_logs.find().sort("created_at", -1).limit(200)))


@router.get("/analytics")
def analytics(_: dict = Depends(staff)):
    db = get_db()
    now = datetime.now(timezone.utc)
    occupancy = list(db.parking_slots.aggregate([
        {"$group": {"_id": "$parking_id", "total": {"$sum": 1},
                    "available": {"$sum": {"$cond": [{"$eq": ["$status", "available"]}, 1, 0]}},
                    "occupied": {"$sum": {"$cond": [{"$eq": ["$status", "occupied"]}, 1, 0]}}}},
        {"$lookup": {"from": "parking_locations", "localField": "_id", "foreignField": "_id", "as": "loc"}},
        {"$project": {"total": 1, "available": 1, "occupied": 1,
                      "parking_name": {"$ifNull": [{"$first": "$loc.parking_name"}, {"$toString": "$_id"}]},
                      "occupancy_pct": {"$round": [{"$multiply": [{"$divide": ["$occupied", "$total"]}, 100]}, 1]}}},
        {"$sort": {"occupancy_pct": -1}}, {"$limit": 15},
    ]))
    by_status = {r["_id"]: r["n"] for r in db.reservations.aggregate([{"$group": {"_id": "$status", "n": {"$sum": 1}}}])}
    revenue = list(db.reservations.aggregate([
        {"$match": {"status": {"$in": ["confirmed", "completed"]}}},
        {"$group": {"_id": None, "total": {"$sum": "$amount"}, "count": {"$sum": 1}}}]))
    peak_hours = list(db.reservations.aggregate([
        {"$match": {"status": {"$ne": "cancelled"}}},
        {"$group": {"_id": {"$hour": {"date": "$start_time", "timezone": "Asia/Kolkata"}}, "n": {"$sum": 1}}},
        {"$sort": {"_id": 1}}]))
    daily = list(db.reservations.aggregate([
        {"$match": {"created_at": {"$gte": now - timedelta(days=14)}}},
        {"$group": {"_id": {"$dateToString": {"format": "%Y-%m-%d", "date": "$created_at", "timezone": "Asia/Kolkata"}},
                    "reservations": {"$sum": 1}, "revenue": {"$sum": "$amount"}}},
        {"$sort": {"_id": 1}}]))
    slot_totals = {r["_id"]: r["n"] for r in db.parking_slots.aggregate([{"$group": {"_id": "$status", "n": {"$sum": 1}}}])}
    return serialize({
        "totals": {"locations": db.parking_locations.estimated_document_count(),
                   "slots": sum(slot_totals.values()), "slots_by_status": slot_totals,
                   "users": db.users.estimated_document_count(),
                   "reservations": sum(by_status.values()), "reservations_by_status": by_status,
                   "revenue": round(revenue[0]["total"], 2) if revenue else 0},
        "occupancy_by_location": occupancy,
        "peak_hours": [{"hour": r["_id"], "reservations": r["n"]} for r in peak_hours],
        "daily": [{"date": r["_id"], "reservations": r["reservations"], "revenue": r["revenue"]} for r in daily],
    })


@router.get("/db-info")
def db_info(_: dict = Depends(admin_only)):
    """Shows whether the backend is connected to standalone mongod or mongos, plus shard distribution."""
    s = get_settings()
    client = get_client()
    info = deployment_info(client)
    info["label"] = s.DEPLOYMENT_LABEL or info["mode"]
    info["database"] = s.MONGO_DB
    db = get_db()
    info["collections"] = {c: db[c].estimated_document_count() for c in sorted(db.list_collection_names())}
    if info["mode"] == "sharded":
        info["shards"] = [{"id": sh["_id"], "host": sh["host"]} for sh in client.admin.command("listShards")["shards"]]
        dist = {}
        for coll in ["parking_slots", "reservations"]:
            try:
                rows = list(client.admin.aggregate([{"$shardedDataDistribution": {}},
                                                    {"$match": {"ns": f"{s.MONGO_DB}.{coll}"}}]))
                dist[coll] = [{"shard": p["shardName"], "documents": p.get("numOwnedDocuments")}
                              for r in rows for p in r.get("shards", [])]
            except Exception as e:  # pragma: no cover
                dist[coll] = str(e)
        info["distribution"] = dist
        info["sharded_collections"] = [c["_id"] for c in client.config.collections.find(
            {"_id": {"$regex": f"^{s.MONGO_DB}\\."}}, {"_id": 1})]
    return serialize(info)


@router.get("/benchmarks")
def benchmarks(_: dict = Depends(staff)):
    """Latest saved benchmark summaries (written by benchmarks/run_benchmark.py). Never invented."""
    out = {}
    results = PROJECT_ROOT / "benchmarks" / "results"
    for arch in ["standalone", "sharded"]:
        files = sorted(results.glob(f"summary_{arch}_*.json"))
        out[arch] = json.loads(files[-1].read_text()) if files else None
    return out
