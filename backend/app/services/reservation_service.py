"""Reservation business rules.

Overlap rule: an active reservation E overlaps the requested window R when
    E.start_time < R.end_time  AND  E.end_time > R.start_time

Concurrency: a plain "read then insert" is NOT safe (two requests can both see no conflict).
We serialise bookings per slot with an atomic per-slot lock:

  1. find_one_and_update on the slot document sets lock_token / lock_until ONLY if the slot is
     not already locked (single-document updates are atomic in MongoDB, on standalone AND sharded).
  2. While holding the lock: check overlap, insert reservation.
  3. Release the lock (only if we still own it). The lock expires after LOCK_SECONDS, so a crashed
     request can never block a slot forever.

This works without multi-document transactions, so the standalone baseline (which has no
transactions) and the sharded cluster use exactly the same code path -> fair comparison.
"""
import time
import uuid
from datetime import datetime, timedelta, timezone

from bson import ObjectId
from fastapi import HTTPException

from backend.app.database.connection import get_db
from backend.app.utils.helpers import id_variants

ACTIVE_STATUSES = ["confirmed"]
LOCK_SECONDS = 10
LOCK_WAIT_SECONDS = 3.0


def overlap_filter(slot_id: ObjectId, start: datetime, end: datetime) -> dict:
    return {
        "slot_id": slot_id,
        "status": {"$in": ACTIVE_STATUSES},
        "start_time": {"$lt": end},
        "end_time": {"$gt": start},
    }


def _acquire_lock(db, slot: dict) -> str:
    token = uuid.uuid4().hex
    deadline = time.monotonic() + LOCK_WAIT_SECONDS
    filt = {"_id": slot["_id"], "parking_id": slot["parking_id"]}  # include shard-key prefix -> targeted
    while True:
        now = datetime.now(timezone.utc)
        got = db.parking_slots.find_one_and_update(
            {**filt, "$or": [{"lock_until": {"$exists": False}}, {"lock_until": None}, {"lock_until": {"$lt": now}}]},
            {"$set": {"lock_token": token, "lock_until": now + timedelta(seconds=LOCK_SECONDS)}},
        )
        if got is not None:
            return token
        if time.monotonic() > deadline:
            raise HTTPException(409, "Slot is being booked by someone else, please retry")
        time.sleep(0.02)


def _release_lock(db, slot: dict, token: str) -> None:
    db.parking_slots.update_one(
        {"_id": slot["_id"], "parking_id": slot["parking_id"], "lock_token": token},
        {"$set": {"lock_until": None, "lock_token": None}},
    )


def create_reservation(user: dict, slot_id: ObjectId, start: datetime, end: datetime,
                       vehicle_id: ObjectId | None = None) -> dict:
    db = get_db()
    start, end = start.astimezone(timezone.utc), end.astimezone(timezone.utc)
    if end <= datetime.now(timezone.utc):
        raise HTTPException(400, "Reservation window is in the past")

    slot = db.parking_slots.find_one({"_id": slot_id})
    if not slot:
        raise HTTPException(404, "Slot not found")
    if slot.get("status") == "maintenance":
        raise HTTPException(400, "Slot is under maintenance")

    if vehicle_id is not None:
        if not db.vehicles.find_one({"_id": vehicle_id, "user_id": user["_id"]}):
            raise HTTPException(400, "Vehicle not found for this user")

    location = db.parking_locations.find_one({"_id": {"$in": id_variants(slot["parking_id"])}}) or {}
    price = slot.get("price_per_hour") or location.get("price_per_hour") or 0
    hours = (end - start).total_seconds() / 3600

    token = _acquire_lock(db, slot)
    try:
        if db.reservations.find_one(overlap_filter(slot["_id"], start, end)):
            raise HTTPException(409, "Slot already reserved for an overlapping time window")
        doc = {
            "user_id": user["_id"],
            "parking_id": slot["parking_id"],
            "parking_name": location.get("parking_name"),
            "slot_id": slot["_id"],
            "slot_number": slot.get("slot_number"),
            "vehicle_id": vehicle_id,
            "start_time": start,
            "end_time": end,
            "status": "confirmed",
            "amount": round(hours * price, 2),
            "created_at": datetime.now(timezone.utc),
        }
        doc["_id"] = db.reservations.insert_one(doc).inserted_id
        return doc
    finally:
        _release_lock(db, slot, token)


def cancel_reservation(user: dict, reservation_id: ObjectId) -> dict:
    db = get_db()
    res = db.reservations.find_one({"_id": reservation_id})
    if not res:
        raise HTTPException(404, "Reservation not found")
    if res["user_id"] != user["_id"] and user.get("role") != "admin":
        raise HTTPException(403, "You can only cancel your own reservations")
    if res["status"] != "confirmed":
        raise HTTPException(400, f"Reservation is already {res['status']}")
    if res["end_time"] <= datetime.now(timezone.utc):
        raise HTTPException(400, "Reservation has already ended")
    # include shard key (slot_id) so the update is targeted on the sharded cluster
    db.reservations.update_one({"_id": res["_id"], "slot_id": res["slot_id"]},
                               {"$set": {"status": "cancelled", "cancelled_at": datetime.now(timezone.utc)}})
    res["status"] = "cancelled"
    return res


def display_status(res: dict) -> str:
    if res.get("status") == "confirmed":
        now = datetime.now(timezone.utc)
        if res["end_time"] <= now:
            return "completed"
        if res["start_time"] <= now:
            return "active"
    return res.get("status")
