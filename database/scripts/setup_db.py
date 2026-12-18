"""Create collections + indexes (+ shard keys when connected to mongos) and seed demo data.

Safe to re-run: it never deletes data and never re-inserts seed data that already exists.

    # standalone (uses MONGO_URI from .env, default mongodb://localhost:27017)
    python database/scripts/setup_db.py

    # sharded cluster through mongos
    python database/scripts/setup_db.py --uri mongodb://localhost:27030
"""
import argparse
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from pymongo import MongoClient  # noqa: E402

from backend.app.config import get_settings  # noqa: E402
from backend.app.database.connection import deployment_info  # noqa: E402
from backend.app.database import setup as S  # noqa: E402
from backend.app.utils.security import hash_password  # noqa: E402

DEMO_USERS = [
    ("System Admin", "admin@parking.com", "Admin@123", "admin"),
    ("Parking Operator", "operator@parking.com", "Operator@123", "operator"),
    ("Demo User", "user@parking.com", "User@123", "user"),
]


def main() -> None:
    s = get_settings()
    ap = argparse.ArgumentParser()
    ap.add_argument("--uri", default=s.MONGO_URI)
    ap.add_argument("--db", default=s.MONGO_DB)
    ap.add_argument("--locations", type=int, default=24)
    ap.add_argument("--slots", type=int, default=20, help="slots per seeded location")
    ap.add_argument("--reservations", type=int, default=400)
    ap.add_argument("--no-seed", action="store_true")
    a = ap.parse_args()

    client = MongoClient(a.uri, tz_aware=True, serverSelectionTimeoutMS=5000)
    info = deployment_info(client)
    print(f"Connected to {a.uri} -> mode={info['mode']} version={info.get('version')} db={a.db}")
    db = client[a.db]

    S.ensure_collections(db)
    S.shard_collections(client, a.db)          # no-op on standalone
    S.ensure_indexes(db)
    print("Collections and indexes ready.")

    if a.no_seed:
        return

    # ---- demo users (only if missing)
    user_ids = []
    for name, email, pw, role in DEMO_USERS:
        u = db.users.find_one({"email": email})
        if not u:
            uid = db.users.insert_one({"name": name, "email": email, "password_hash": hash_password(pw),
                                       "role": role, "is_active": True, "phone": None,
                                       "created_at": datetime.now(timezone.utc)}).inserted_id
            print(f"Created {role}: {email} / {pw}")
        else:
            uid = u["_id"]
        user_ids.append(uid)
    operator_id = user_ids[1]

    # ---- the original VVCE sample (keep it if it already exists)
    if not db.parking_locations.find_one({"parking_name": "VVCE Parking"}):
        vvce = {"parking_name": "VVCE Parking", "city": "Mysuru", "address": "VVCE Campus, Mysuru",
                "location": {"type": "Point", "coordinates": [76.619, 12.2958]}, "total_slots": 10,
                "price_per_hour": 20, "operator_ids": [operator_id], "created_at": datetime.now(timezone.utc)}
        vid = db.parking_locations.insert_one(vvce).inserted_id
        db.parking_slots.insert_many([{"parking_id": vid, "slot_number": f"A{i:02d}", "slot_type": "car",
                                       "status": "occupied" if i in (3, 6, 9) else "available",
                                       "price_per_hour": 20} for i in range(1, 11)])
        print("Inserted VVCE Parking with slots A01-A10 (7 available, 3 occupied)")
    else:
        db.parking_locations.update_one({"parking_name": "VVCE Parking"},
                                        {"$addToSet": {"operator_ids": operator_id}})
        print("VVCE Parking already exists - kept as is (operator assigned).")

    # ---- extra seeded locations / slots / reservations (only once)
    if db.parking_locations.find_one({"seed": True}):
        print("Seed data already present - skipping.")
    else:
        rnd = random.Random(42)
        locs = S.build_locations(a.locations, rnd)
        for l in locs:
            l["seed"] = True
            l["operator_ids"] = [operator_id]
        slots = S.build_slots(locs, a.slots, rnd)
        res = S.build_reservations(slots, user_ids, a.reservations, rnd)
        for r in res:
            r["parking_name"] = next(l["parking_name"] for l in locs if l["_id"] == r["parking_id"])
        db.parking_locations.insert_many(locs)
        db.parking_slots.insert_many(slots)
        db.reservations.insert_many(res)
        print(f"Seeded {len(locs)} locations, {len(slots)} slots, {len(res)} reservations.")

    S.distribute_slots(client, a.db)           # no-op on standalone
    for c in S.COLLECTIONS:
        print(f"  {c:18s} {db[c].count_documents({})}")


if __name__ == "__main__":
    main()
