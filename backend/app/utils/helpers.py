"""Small helpers: ObjectId parsing and JSON-safe serialisation."""
from datetime import datetime
from typing import Any

from bson import ObjectId
from fastapi import HTTPException


def oid(value: str, what: str = "id") -> ObjectId:
    if isinstance(value, ObjectId):
        return value
    if not ObjectId.is_valid(value):
        raise HTTPException(status_code=400, detail=f"Invalid {what}")
    return ObjectId(value)


def id_variants(value: Any) -> list:
    """Older sample data may store parking_id as a string; new data stores ObjectId.
    Match both so the existing VVCE sample keeps working."""
    out = [value]
    if isinstance(value, ObjectId):
        out.append(str(value))
    elif isinstance(value, str) and ObjectId.is_valid(value):
        out.append(ObjectId(value))
    return out


def serialize(doc: Any) -> Any:
    if isinstance(doc, list):
        return [serialize(d) for d in doc]
    if isinstance(doc, dict):
        out = {}
        for k, v in doc.items():
            if k == "password_hash":
                continue
            out["id" if k == "_id" else k] = serialize(v)
        return out
    if isinstance(doc, ObjectId):
        return str(doc)
    if isinstance(doc, datetime):
        return doc.isoformat()
    return doc
