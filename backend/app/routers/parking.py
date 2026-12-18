"""Parking locations: list, nearby (2dsphere), CRUD for operators/admins."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query

from backend.app.database.connection import get_db
from backend.app.models.schemas import ParkingIn, ParkingUpdate
from backend.app.utils.deps import audit, require_roles
from backend.app.utils.helpers import id_variants, oid, serialize

router = APIRouter(prefix="/parking", tags=["parking locations"])


def _with_counts(db, locs: list[dict]) -> list[dict]:
    if not locs:
        return locs
    ids = [v for l in locs for v in id_variants(l["_id"])]
    counts = {}
    for row in db.parking_slots.aggregate([
        {"$match": {"parking_id": {"$in": ids}}},
        {"$group": {"_id": {"p": {"$toString": "$parking_id"}, "s": "$status"}, "n": {"$sum": 1}}},
    ]):
        counts.setdefault(row["_id"]["p"], {})[row["_id"]["s"]] = row["n"]
    for l in locs:
        c = counts.get(str(l["_id"]), {})
        l["slot_counts"] = c
        l["available_slots"] = c.get("available", 0)
        l["total_slots"] = sum(c.values()) or l.get("total_slots", 0)
    return locs


def can_manage(user: dict, loc: dict) -> bool:
    return user["role"] == "admin" or user["_id"] in loc.get("operator_ids", [])


@router.get("")
def list_parking(city: str | None = None, limit: int = Query(200, le=1000)):
    db = get_db()
    q = {"city": {"$regex": f"^{city}$", "$options": "i"}} if city else {}
    return serialize(_with_counts(db, list(db.parking_locations.find(q).limit(limit))))


@router.get("/nearby")
def nearby(lng: float = Query(..., ge=-180, le=180, description="longitude"),
           lat: float = Query(..., ge=-90, le=90, description="latitude"),
           radius_km: float = Query(5, gt=0, le=100), limit: int = Query(20, le=100)):
    """Uses $geoNear (needs the 2dsphere index). Coordinates are [longitude, latitude]."""
    db = get_db()
    pipeline = [
        {"$geoNear": {"near": {"type": "Point", "coordinates": [lng, lat]}, "distanceField": "distance_m",
                      "maxDistance": radius_km * 1000, "spherical": True, "key": "location"}},
        {"$limit": limit},
    ]
    locs = list(db.parking_locations.aggregate(pipeline))
    for l in locs:
        l["distance_km"] = round(l.pop("distance_m") / 1000, 2)
    return serialize(_with_counts(db, locs))


@router.get("/{parking_id}")
def get_parking(parking_id: str):
    db = get_db()
    loc = db.parking_locations.find_one({"_id": {"$in": id_variants(parking_id)}})
    if not loc:
        raise HTTPException(404, "Parking location not found")
    return serialize(_with_counts(db, [loc])[0])


@router.post("", status_code=201)
def create_parking(body: ParkingIn, user: dict = Depends(require_roles("operator", "admin"))):
    db = get_db()
    doc = {
        "parking_name": body.parking_name, "city": body.city, "address": body.address,
        "location": {"type": "Point", "coordinates": [body.longitude, body.latitude]},
        "price_per_hour": body.price_per_hour, "total_slots": body.create_slots,
        "operator_ids": [user["_id"]] if user["role"] == "operator" else [],
        "created_at": datetime.now(timezone.utc),
    }
    doc["_id"] = db.parking_locations.insert_one(doc).inserted_id
    if body.create_slots:
        db.parking_slots.insert_many([{
            "parking_id": doc["_id"], "slot_number": f"{chr(65 + i // 20)}{i % 20 + 1:02d}",
            "slot_type": "car", "status": "available", "price_per_hour": body.price_per_hour,
        } for i in range(body.create_slots)])
    audit(user, "parking_created", str(doc["_id"]))
    return serialize(doc)


@router.put("/{parking_id}")
def update_parking(parking_id: str, body: ParkingUpdate, user: dict = Depends(require_roles("operator", "admin"))):
    db = get_db()
    loc = db.parking_locations.find_one({"_id": {"$in": id_variants(parking_id)}})
    if not loc:
        raise HTTPException(404, "Parking location not found")
    if not can_manage(user, loc):
        raise HTTPException(403, "You do not manage this location")
    changes = body.model_dump(exclude_none=True, exclude={"longitude", "latitude"})
    if body.longitude is not None and body.latitude is not None:
        changes["location"] = {"type": "Point", "coordinates": [body.longitude, body.latitude]}
    if changes:
        db.parking_locations.update_one({"_id": loc["_id"]}, {"$set": changes})
    return serialize(db.parking_locations.find_one({"_id": loc["_id"]}))


@router.delete("/{parking_id}")
def delete_parking(parking_id: str, user: dict = Depends(require_roles("admin"))):
    db = get_db()
    loc = db.parking_locations.find_one({"_id": {"$in": id_variants(parking_id)}})
    if not loc:
        raise HTTPException(404, "Parking location not found")
    future = db.reservations.count_documents({"parking_id": {"$in": id_variants(loc["_id"])}, "status": "confirmed",
                                              "end_time": {"$gt": datetime.now(timezone.utc)}})
    if future:
        raise HTTPException(409, f"Cannot delete: {future} upcoming reservations exist")
    db.parking_slots.delete_many({"parking_id": {"$in": id_variants(loc["_id"])}})
    db.parking_locations.delete_one({"_id": loc["_id"]})
    audit(user, "parking_deleted", str(loc["_id"]), {"name": loc.get("parking_name")})
    return {"deleted": True}


@router.post("/{parking_id}/operators/{user_id}")
def assign_operator(parking_id: str, user_id: str, user: dict = Depends(require_roles("admin"))):
    db = get_db()
    r = db.parking_locations.update_one({"_id": {"$in": id_variants(parking_id)}},
                                        {"$addToSet": {"operator_ids": oid(user_id)}})
    if r.matched_count == 0:
        raise HTTPException(404, "Parking location not found")
    audit(user, "operator_assigned", parking_id, {"operator": user_id})
    return {"assigned": True}
