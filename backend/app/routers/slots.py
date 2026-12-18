"""Parking slots. Keeps the previously working routes:
GET /parking-slots/, GET /parking-slots/available, GET /parking-slots/parking/{parking_id},
PATCH /parking-slots/{slot_id}/status   (now requires operator/admin login)
"""
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from pymongo.errors import DuplicateKeyError

from backend.app.database.connection import get_db
from backend.app.models.schemas import SlotIn, SlotStatusIn
from backend.app.routers.parking import can_manage
from backend.app.services.reservation_service import ACTIVE_STATUSES
from backend.app.utils.deps import require_roles
from backend.app.utils.helpers import id_variants, oid, serialize
from backend.app.websocket.manager import manager

router = APIRouter(prefix="/parking-slots", tags=["parking slots"])

HIDE = {"lock_token": 0, "lock_until": 0}


@router.get("/")
def all_slots(limit: int = Query(500, le=5000)):
    return serialize(list(get_db().parking_slots.find({}, HIDE).limit(limit)))


@router.get("/available")
def available_slots(limit: int = Query(500, le=5000)):
    return serialize(list(get_db().parking_slots.find({"status": "available"}, HIDE).limit(limit)))


@router.get("/parking/{parking_id}")
def slots_for_parking(parking_id: str):
    slots = get_db().parking_slots.find({"parking_id": {"$in": id_variants(parking_id)}}, HIDE).sort("slot_number", 1)
    return serialize(list(slots))


@router.get("/parking/{parking_id}/availability")
def availability_for_window(parking_id: str, start_time: datetime, end_time: datetime):
    """Slots of a location with `bookable` = no overlapping confirmed reservation and not in maintenance."""
    if start_time >= end_time:
        raise HTTPException(400, "start_time must be before end_time")
    db = get_db()
    slots = list(db.parking_slots.find({"parking_id": {"$in": id_variants(parking_id)}}, HIDE).sort("slot_number", 1))
    busy = set(db.reservations.distinct("slot_id", {
        "slot_id": {"$in": [s["_id"] for s in slots]}, "status": {"$in": ACTIVE_STATUSES},
        "start_time": {"$lt": end_time}, "end_time": {"$gt": start_time},
    }))
    for s in slots:
        s["bookable"] = s["_id"] not in busy and s.get("status") != "maintenance"
        s["reserved_in_window"] = s["_id"] in busy
    return serialize(slots)


@router.post("", status_code=201)
def create_slot(body: SlotIn, user: dict = Depends(require_roles("operator", "admin"))):
    db = get_db()
    loc = db.parking_locations.find_one({"_id": {"$in": id_variants(body.parking_id)}})
    if not loc:
        raise HTTPException(404, "Parking location not found")
    if not can_manage(user, loc):
        raise HTTPException(403, "You do not manage this location")
    doc = {"parking_id": loc["_id"], "slot_number": body.slot_number.upper(), "slot_type": body.slot_type,
           "status": "available", "price_per_hour": body.price_per_hour or loc.get("price_per_hour")}
    try:
        doc["_id"] = db.parking_slots.insert_one(doc).inserted_id
    except DuplicateKeyError:
        raise HTTPException(409, "Slot number already exists in this location")
    db.parking_locations.update_one({"_id": loc["_id"]}, {"$inc": {"total_slots": 1}})
    return serialize(doc)


@router.patch("/{slot_id}/status")
def update_slot_status(slot_id: str, body: SlotStatusIn, user: dict = Depends(require_roles("operator", "admin"))):
    db = get_db()
    slot = db.parking_slots.find_one({"_id": oid(slot_id, "slot id")})
    if not slot:
        raise HTTPException(404, "Slot not found")
    loc = db.parking_locations.find_one({"_id": {"$in": id_variants(slot["parking_id"])}}) or {}
    if not can_manage(user, loc):
        raise HTTPException(403, "You do not manage this location")
    db.parking_slots.update_one({"_id": slot["_id"], "parking_id": slot["parking_id"]},
                                {"$set": {"status": body.status}})
    slot["status"] = body.status
    manager.broadcast({"type": "slot_status", "slot_id": str(slot["_id"]),
                       "parking_id": str(slot["parking_id"]), "status": body.status})
    return serialize({k: v for k, v in slot.items() if k not in HIDE})


@router.delete("/{slot_id}")
def delete_slot(slot_id: str, user: dict = Depends(require_roles("operator", "admin"))):
    db = get_db()
    slot = db.parking_slots.find_one({"_id": oid(slot_id, "slot id")})
    if not slot:
        raise HTTPException(404, "Slot not found")
    loc = db.parking_locations.find_one({"_id": {"$in": id_variants(slot["parking_id"])}}) or {}
    if not can_manage(user, loc):
        raise HTTPException(403, "You do not manage this location")
    if db.reservations.find_one({"slot_id": slot["_id"], "status": "confirmed",
                                 "end_time": {"$gt": datetime.now().astimezone()}}):
        raise HTTPException(409, "Slot has upcoming reservations")
    db.parking_slots.delete_one({"_id": slot["_id"], "parking_id": slot["parking_id"]})
    db.parking_locations.update_one({"_id": loc.get("_id")}, {"$inc": {"total_slots": -1}})
    return {"deleted": True}
