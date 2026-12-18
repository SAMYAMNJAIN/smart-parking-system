"""FastAPI dependencies: current user and role checks."""
from datetime import datetime, timezone

import jwt
from bson import ObjectId
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer

from backend.app.database.connection import get_db
from backend.app.utils.security import decode_token

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/auth/token")
oauth2_optional = OAuth2PasswordBearer(tokenUrl="/auth/token", auto_error=False)


def _user_from_token(token: str) -> dict:
    try:
        payload = decode_token(token)
    except jwt.ExpiredSignatureError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token expired", headers={"WWW-Authenticate": "Bearer"})
    except jwt.PyJWTError:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token", headers={"WWW-Authenticate": "Bearer"})
    sub = payload.get("sub")
    if not sub or not ObjectId.is_valid(sub):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token")
    user = get_db().users.find_one({"_id": ObjectId(sub)})
    if not user or not user.get("is_active", True):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found or disabled")
    return user


def get_current_user(token: str = Depends(oauth2_scheme)) -> dict:
    return _user_from_token(token)


def require_roles(*roles: str):
    def checker(user: dict = Depends(get_current_user)) -> dict:
        if user.get("role") not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, f"Requires role: {', '.join(roles)}")
        return user
    return checker


def audit(actor: dict | None, action: str, target: str = "", details: dict | None = None) -> None:
    get_db().audit_logs.insert_one({
        "actor_id": actor["_id"] if actor else None,
        "actor_email": actor.get("email") if actor else None,
        "action": action,
        "target": target,
        "details": details or {},
        "created_at": datetime.now(timezone.utc),
    })
