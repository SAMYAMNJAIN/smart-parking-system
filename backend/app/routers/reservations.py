"""Reservations: create (conflict-safe), cancel, history, operator/admin listing."""
from fastapi import APIRouter, Depends, HTTPException, Query

from backend.app.database.connection import get_db
from backend.app.models.schemas import ReservationIn
from backend.app.services import reservation_service as svc
from backend.app.utils.deps import audit, get_current_user, require_roles
from backend.app.utils.helpers import id_variants, oid, serialize
from backend.app.websocket.manager import manager

router = APIRouter(prefix="/reservations", tags=["reservations"])


def _out(res: dict) -> dict:
    out = serialize(res)
    out["display_status"] = svc.display_status(res)
    return out


@router.post("", status_code=201)
def create(body: ReservationIn, user: dict = Depends(get_current_user)):
    res = svc.create_reservation(user, oid(body.slot_id, "slot id"), body.start_time, body.end_time,
                                 oid(body.vehicle_id, "vehicle id") if body.vehicle_id else None)
    manager.broadcast({"type": "reservation_created", "slot_id": str(res["slot_id"]),
                       "parking_id": str(res["parking_id"]),
                       "start_time": res["start_time"].isoformat(), "end_time": res["end_time"].isoformat()})
    return _out(res)


@router.get("/me")
def my_reservations(user: dict = Depends(get_current_user), limit: int = Query(100, le=500)):
    rows = get_db().reservations.find({"user_id": user["_id"]}).sort("created_at", -1).limit(limit)
    return [_out(r) for r in rows]


@router.patch("/{reservation_id}/cancel")
def cancel(reservation_id: str, user: dict = Depends(get_current_user)):
    res = svc.cancel_reservation(user, oid(reservation_id, "reservation id"))
    audit(user, "reservation_cancelled", reservation_id)
    manager.broadcast({"type": "reservation_cancelled", "slot_id": str(res["slot_id"]),
                       "parking_id": str(res["parking_id"])})
    return _out(res)


@router.get("")
def list_reservations(parking_id: str | None = None, status: str | None = None,
                      user: dict = Depends(require_roles("operator", "admin")),
                      limit: int = Query(200, le=1000)):
    db = get_db()
    q: dict = {}
    if user["role"] == "operator":
        managed = [l["_id"] for l in db.parking_locations.find({"operator_ids": user["_id"]}, {"_id": 1})]
        ids = [v for m in managed for v in id_variants(m)]
        if parking_id:
            if not set(id_variants(parking_id)) & set(ids):
                raise HTTPException(403, "You do not manage this location")
            ids = id_variants(parking_id)
        q["parking_id"] = {"$in": ids}
    elif parking_id:
        q["parking_id"] = {"$in": id_variants(parking_id)}
    if status:
        q["status"] = status
    return [_out(r) for r in db.reservations.find(q).sort("start_time", -1).limit(limit)]
