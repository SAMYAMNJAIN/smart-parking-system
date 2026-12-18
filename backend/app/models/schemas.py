"""Pydantic request models."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

SlotStatus = Literal["available", "occupied", "reserved", "maintenance"]
Role = Literal["user", "operator", "admin"]


class RegisterIn(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    email: EmailStr
    password: str = Field(min_length=6, max_length=72)
    phone: str | None = None


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class ProfileUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=80)
    phone: str | None = None


class VehicleIn(BaseModel):
    registration_number: str = Field(min_length=4, max_length=15)
    vehicle_type: Literal["car", "bike", "ev"] = "car"
    model: str | None = None

    @field_validator("registration_number")
    @classmethod
    def upper(cls, v: str) -> str:
        return v.replace(" ", "").upper()


class ParkingIn(BaseModel):
    parking_name: str = Field(min_length=2)
    city: str
    address: str | None = None
    longitude: float = Field(ge=-180, le=180)
    latitude: float = Field(ge=-90, le=90)
    price_per_hour: float = Field(gt=0)
    create_slots: int = Field(default=0, ge=0, le=500, description="Auto-create this many slots")


class ParkingUpdate(BaseModel):
    parking_name: str | None = None
    city: str | None = None
    address: str | None = None
    longitude: float | None = Field(default=None, ge=-180, le=180)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    price_per_hour: float | None = Field(default=None, gt=0)


class SlotIn(BaseModel):
    parking_id: str
    slot_number: str = Field(min_length=1, max_length=10)
    slot_type: Literal["car", "bike", "ev"] = "car"
    price_per_hour: float | None = Field(default=None, gt=0)


class SlotStatusIn(BaseModel):
    status: SlotStatus


class ReservationIn(BaseModel):
    slot_id: str
    vehicle_id: str | None = None
    start_time: datetime
    end_time: datetime

    @model_validator(mode="after")
    def check_window(self):
        if self.start_time.tzinfo is None or self.end_time.tzinfo is None:
            raise ValueError("start_time and end_time must include a timezone, e.g. 2026-11-10T10:00:00+05:30")
        if self.start_time >= self.end_time:
            raise ValueError("start_time must be before end_time")
        if (self.end_time - self.start_time).total_seconds() > 24 * 3600:
            raise ValueError("Maximum reservation length is 24 hours")
        return self


class RoleUpdate(BaseModel):
    role: Role
