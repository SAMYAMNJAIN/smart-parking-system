"""Collections, indexes, shard keys and seed data.

Shared by:
  * database/scripts/setup_db.py   (application database)
  * benchmarks/run_benchmark.py    (benchmark database)

Shard keys (only applied when connected to mongos):
  parking_slots : { parking_id: 1, slot_number: 1 }  range key
                  - matches the UNIQUE index, so uniqueness is still enforced
                  - availability queries filter on parking_id -> targeted to one shard
  reservations  : { slot_id: "hashed" }
                  - spreads inserts evenly across shards
                  - conflict checks filter on slot_id -> targeted to one shard
                  - user history (user_id) is scatter-gather (documented trade-off)
  parking_locations, users, vehicles, audit_logs : NOT sharded (small, live on the primary shard)
  The GeoJSON 'location' field is never used as a shard key; the 2dsphere index is kept.
"""
from __future__ import annotations

import random
from datetime import datetime, timedelta, timezone

from bson import ObjectId, MinKey
from pymongo import ASCENDING, DESCENDING, MongoClient
from pymongo.database import Database
from pymongo.errors import OperationFailure

COLLECTIONS = ["users", "vehicles", "parking_locations", "parking_slots", "reservations", "audit_logs"]

SHARD_KEYS = {
    "parking_slots": ({"parking_id": 1, "slot_number": 1}, True),   # (key, unique)
    "reservations": ({"slot_id": "hashed"}, False),
}


def is_mongos(client: MongoClient) -> bool:
    return client.admin.command("hello").get("msg") == "isdbgrid"


def ensure_collections(db: Database) -> None:
    existing = set(db.list_collection_names())
    for name in COLLECTIONS:
        if name not in existing:
            db.create_collection(name)


def ensure_indexes(db: Database) -> None:
    db.users.create_index([("email", ASCENDING)], unique=True)
    db.vehicles.create_index([("user_id", ASCENDING)])
    db.vehicles.create_index([("registration_number", ASCENDING)], unique=True)
    db.parking_locations.create_index([("location", "2dsphere")])
    db.parking_locations.create_index([("city", ASCENDING)])
    db.parking_slots.create_index([("parking_id", ASCENDING), ("slot_number", ASCENDING)], unique=True)
    db.parking_slots.create_index([("parking_id", ASCENDING), ("status", ASCENDING)])
    db.reservations.create_index([("slot_id", ASCENDING), ("start_time", ASCENDING),
                                  ("end_time", ASCENDING), ("status", ASCENDING)])
    db.reservations.create_index([("user_id", ASCENDING), ("created_at", DESCENDING)])
    db.reservations.create_index([("parking_id", ASCENDING), ("start_time", ASCENDING)])
    db.audit_logs.create_index([("created_at", DESCENDING)])


def shard_collections(client: MongoClient, db_name: str, log=print) -> None:
    """Enable sharding and shard the chosen collections. Safe to re-run."""
    if not is_mongos(client):
        log("Not connected to mongos -> skipping sharding (standalone baseline).")
        return
    try:
        client.admin.command("enableSharding", db_name)
    except OperationFailure as e:  # already enabled / not needed in 8.0
        log(f"enableSharding: {e.details.get('errmsg', e)}")
    for coll, (key, unique) in SHARD_KEYS.items():
        ns = f"{db_name}.{coll}"
        # supporting index must exist if the collection already has data
        client[db_name][coll].create_index(list(key.items()), unique=unique)
        try:
            client.admin.command("shardCollection", ns, key=key, unique=unique)
            log(f"Sharded {ns} with key {key}")
        except OperationFailure as e:
            msg = e.details.get("errmsg", str(e))
            if "already" in msg.lower():
                log(f"{ns} already sharded")
            else:
                raise


def distribute_slots(client: MongoClient, db_name: str, log=print) -> None:
    """parking_slots uses a RANGE key, so a small dataset would stay in one chunk on one shard.
    Split at the median parking_id and move the upper half to the other shard so the
    distribution is visible in getShardDistribution(). (Production would rely on the balancer.)"""
    if not is_mongos(client):
        return
    db = client[db_name]
    ns = f"{db_name}.parking_slots"
    ids = sorted(db.parking_slots.distinct("parking_id"), key=str)
    if len(ids) < 2:
        log("Not enough parking ids to split.")
        return
    middle = {"parking_id": ids[len(ids) // 2], "slot_number": MinKey()}
    try:
        client.admin.command("split", ns, middle=middle)
    except OperationFailure as e:
        log(f"split: {e.details.get('errmsg', e)}")
    shards = [s["_id"] for s in client.admin.command("listShards")["shards"]]
    coll_meta = client.config.collections.find_one({"_id": ns}) or {}
    chunk = client.config.chunks.find_one({"uuid": coll_meta.get("uuid"), "min": middle}) or {}
    current = chunk.get("shard")
    target = next((s for s in shards if s != current), None)
    if target:
        try:
            client.admin.command("moveRange", ns, min=middle, toShard=target)
            log(f"Moved upper half of parking_slots to {target}")
        except OperationFailure as e:
            log(f"moveRange: {e.details.get('errmsg', e)}")


# --------------------------------------------------------------------------- seed data
CITIES = {
    "Mysuru": (76.6394, 12.2958),
    "Bengaluru": (77.5946, 12.9716),
}
AREAS = ["Central", "Market", "Station", "Mall", "Hospital", "College", "Tech Park", "Bus Stand",
         "Lake View", "Ring Road", "Palace", "Stadium"]


def build_locations(n: int, rnd: random.Random) -> list[dict]:
    docs = []
    city_names = list(CITIES)
    for i in range(n):
        city = city_names[i % len(city_names)]
        lng, lat = CITIES[city]
        docs.append({
            "_id": ObjectId(),
            "parking_name": f"{city} {AREAS[i % len(AREAS)]} Parking {i + 1}",
            "city": city,
            "address": f"{AREAS[i % len(AREAS)]} Road, {city}",
            "location": {"type": "Point", "coordinates": [round(lng + rnd.uniform(-0.05, 0.05), 6),
                                                          round(lat + rnd.uniform(-0.05, 0.05), 6)]},
            "total_slots": 0,
            "price_per_hour": rnd.choice([20, 30, 40, 50, 60]),
            "operator_ids": [],
            "created_at": datetime.now(timezone.utc),
        })
    return docs


def build_slots(locations: list[dict], per_location: int, rnd: random.Random) -> list[dict]:
    slots = []
    for loc in locations:
        for j in range(per_location):
            slots.append({
                "_id": ObjectId(),
                "parking_id": loc["_id"],
                "slot_number": f"{chr(65 + j // 20)}{j % 20 + 1:02d}",
                "slot_type": rnd.choice(["car", "car", "car", "bike", "ev"]),
                "status": "available" if rnd.random() > 0.25 else "occupied",
                "price_per_hour": loc["price_per_hour"],
            })
        loc["total_slots"] = per_location
    return slots


def build_reservations(slots: list[dict], user_ids: list, n: int, rnd: random.Random) -> list[dict]:
    """Non-overlapping reservations: each slot gets sequential 1-3 hour bookings."""
    base = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0) - timedelta(days=7)
    cursor = {}
    docs = []
    for _ in range(n):
        s = rnd.choice(slots)
        start = cursor.get(s["_id"], base + timedelta(hours=rnd.randint(0, 24)))
        hours = rnd.randint(1, 3)
        end = start + timedelta(hours=hours)
        cursor[s["_id"]] = end + timedelta(hours=rnd.randint(0, 5))
        status = rnd.choices(["confirmed", "cancelled", "completed"], [6, 1, 3])[0]
        docs.append({
            "_id": ObjectId(),
            "user_id": rnd.choice(user_ids),
            "parking_id": s["parking_id"],
            "slot_id": s["_id"],
            "slot_number": s["slot_number"],
            "vehicle_id": None,
            "start_time": start,
            "end_time": end,
            "status": status,
            "amount": hours * s["price_per_hour"],
            "created_at": start - timedelta(hours=rnd.randint(1, 48)),
        })
    return docs
