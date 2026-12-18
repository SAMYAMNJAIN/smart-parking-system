"""Registration, login, profile and vehicles."""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import OAuth2PasswordRequestForm
from pymongo.errors import DuplicateKeyError

from backend.app.database.connection import get_db
from backend.app.models.schemas import LoginIn, ProfileUpdate, RegisterIn, VehicleIn
from backend.app.utils.deps import audit, get_current_user
from backend.app.utils.helpers import oid, serialize
from backend.app.utils.security import create_access_token, hash_password, verify_password

router = APIRouter(tags=["auth & profile"])


def _login(email: str, password: str) -> dict:
    db = get_db()
    user = db.users.find_one({"email": email.lower()})
    if not user or not verify_password(password, user["password_hash"]):
        audit(None, "login_failed", email.lower())
        raise HTTPException(401, "Invalid email or password")
    audit(user, "login", str(user["_id"]))
    return {"access_token": create_access_token(str(user["_id"]), user["role"]),
            "token_type": "bearer", "user": serialize(user)}


@router.post("/auth/register", status_code=201)
def register(body: RegisterIn):
    db = get_db()
    doc = {"name": body.name, "email": body.email.lower(), "phone": body.phone,
           "password_hash": hash_password(body.password), "role": "user",
           "is_active": True, "created_at": datetime.now(timezone.utc)}
    try:
        doc["_id"] = db.users.insert_one(doc).inserted_id
    except DuplicateKeyError:
        raise HTTPException(409, "Email already registered")
    return serialize(doc)


@router.post("/auth/login")
def login(body: LoginIn):
    return _login(body.email, body.password)


@router.post("/auth/token", include_in_schema=True, summary="OAuth2 form login (used by Swagger 'Authorize')")
def token(form: OAuth2PasswordRequestForm = Depends()):
    return _login(form.username, form.password)


@router.get("/users/me")
def me(user: dict = Depends(get_current_user)):
    return serialize(user)


@router.patch("/users/me")
def update_me(body: ProfileUpdate, user: dict = Depends(get_current_user)):
    changes = body.model_dump(exclude_none=True)
    if changes:
        get_db().users.update_one({"_id": user["_id"]}, {"$set": changes})
    return serialize({**user, **changes})


# ---------------------------------------------------------------- vehicles
@router.get("/vehicles")
def list_vehicles(user: dict = Depends(get_current_user)):
    return serialize(list(get_db().vehicles.find({"user_id": user["_id"]})))


@router.post("/vehicles", status_code=201)
def add_vehicle(body: VehicleIn, user: dict = Depends(get_current_user)):
    doc = {**body.model_dump(), "user_id": user["_id"], "created_at": datetime.now(timezone.utc)}
    try:
        doc["_id"] = get_db().vehicles.insert_one(doc).inserted_id
    except DuplicateKeyError:
        raise HTTPException(409, "Vehicle registration number already exists")
    return serialize(doc)


@router.put("/vehicles/{vehicle_id}")
def update_vehicle(vehicle_id: str, body: VehicleIn, user: dict = Depends(get_current_user)):
    db = get_db()
    try:
        r = db.vehicles.update_one({"_id": oid(vehicle_id), "user_id": user["_id"]}, {"$set": body.model_dump()})
    except DuplicateKeyError:
        raise HTTPException(409, "Vehicle registration number already exists")
    if r.matched_count == 0:
        raise HTTPException(404, "Vehicle not found")
    return serialize(db.vehicles.find_one({"_id": oid(vehicle_id)}))


@router.delete("/vehicles/{vehicle_id}")
def delete_vehicle(vehicle_id: str, user: dict = Depends(get_current_user)):
    r = get_db().vehicles.delete_one({"_id": oid(vehicle_id), "user_id": user["_id"]})
    if r.deleted_count == 0:
        raise HTTPException(404, "Vehicle not found")
    return {"deleted": True}
