"""JSON API (/api/v1).

Used by scripts, the future MCP server and AI clients. Authentication is a
session cookie or "Authorization: Bearer <token>". Endpoints that change data
require a token with the 'write' scope; technician endpoints require the
technician role. Interactive documentation is served at /docs.
"""

from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from . import services
from .db import get_db
from .models import Booking, Equipment, WaitlistEntry
from .security import Principal, require_technician, require_technician_write, require_user, require_write
from .storage import get_storage

router = APIRouter(prefix="/api/v1", tags=["LabLend API"])


# --------------------------------------------------------------------------- schemas

class EquipmentOut(BaseModel):
    id: int
    name: str
    category: str
    description: str
    location: str
    high_value: bool = Field(description="Bookings for this item need technician approval")
    status: str

    @classmethod
    def of(cls, e: Equipment) -> "EquipmentOut":
        return cls(id=e.id, name=e.name, category=e.category, description=e.description,
                   location=e.location, high_value=e.high_value, status=e.status)


class TimeWindow(BaseModel):
    start_at: datetime
    end_at: datetime


class AvailabilityOut(BaseModel):
    equipment_id: int
    equipment_name: str
    available: bool
    reason: str | None
    conflicts: list[TimeWindow]


class BookingOut(BaseModel):
    id: int
    equipment_id: int
    equipment_name: str
    student: str
    start_at: datetime
    end_at: datetime
    status: str
    overdue: bool
    purpose: str
    returned_at: datetime | None
    condition_note: str | None

    @classmethod
    def of(cls, b: Booking) -> "BookingOut":
        return cls(id=b.id, equipment_id=b.equipment_id, equipment_name=b.equipment.name, student=b.user.full_name,
                   start_at=b.start_at, end_at=b.end_at, status=b.status, overdue=services.is_overdue(b),
                   purpose=b.purpose, returned_at=b.returned_at, condition_note=b.condition_note)


class BookingCreate(BaseModel):
    equipment_id: int = Field(gt=0)
    start_at: datetime = Field(description="ISO 8601; without a timezone it is read as lab local time")
    end_at: datetime
    purpose: str = Field(default="", max_length=200)


class WaitlistCreate(BaseModel):
    equipment_id: int = Field(gt=0)
    start_at: datetime
    end_at: datetime


class WaitlistOut(BaseModel):
    id: int
    equipment_id: int
    equipment_name: str
    start_at: datetime
    end_at: datetime
    status: str
    position: int | None = None

    @classmethod
    def of(cls, w: WaitlistEntry, position: int | None = None) -> "WaitlistOut":
        return cls(id=w.id, equipment_id=w.equipment_id, equipment_name=w.equipment.name,
                   start_at=w.start_at, end_at=w.end_at, status=w.status, position=position)


class HistoryItemOut(BaseModel):
    version_id: str
    uploaded_at: datetime
    size: int
    url: str = Field(description="Short-lived download link")
    booking_id: int | None
    returned_by: str | None
    note: str | None


class EquipmentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=100)
    category: str = Field(min_length=2, max_length=50)
    description: str = Field(default="", max_length=2000)
    location: str = Field(default="", max_length=100)
    high_value: bool = False


class EquipmentStatusUpdate(BaseModel):
    status: Literal["available", "repair", "retired"]


class MeOut(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    scope: str


class ReportOut(BaseModel):
    key: str
    url: str
    expires_in: int


# --------------------------------------------------------------------------- read endpoints

@router.get("/me", response_model=MeOut)
def me(p: Principal = Depends(require_user)):
    return MeOut(id=p.user.id, email=p.user.email, full_name=p.user.full_name, role=p.user.role, scope=p.scope)


@router.get("/equipment", response_model=list[EquipmentOut])
def search_equipment(q: str | None = Query(None, max_length=100), category: str | None = Query(None, max_length=50),
                     p: Principal = Depends(require_user), db: Session = Depends(get_db)):
    return [EquipmentOut.of(e) for e in services.search_equipment(db, q, category)]


@router.get("/equipment/{equipment_id}", response_model=EquipmentOut)
def get_equipment(equipment_id: int, p: Principal = Depends(require_user), db: Session = Depends(get_db)):
    return EquipmentOut.of(services.get_equipment(db, equipment_id))


@router.get("/equipment/{equipment_id}/availability", response_model=AvailabilityOut)
def check_availability(equipment_id: int, start_at: datetime, end_at: datetime,
                       p: Principal = Depends(require_user), db: Session = Depends(get_db)):
    r = services.check_availability(db, equipment_id, start_at, end_at)
    return AvailabilityOut(
        equipment_id=r["equipment"].id, equipment_name=r["equipment"].name, available=r["available"],
        reason=r["reason"], conflicts=[TimeWindow(start_at=b.start_at, end_at=b.end_at) for b in r["conflicts"]],
    )


@router.get("/availability", response_model=list[EquipmentOut])
def find_available(start_at: datetime, end_at: datetime, q: str | None = Query(None, max_length=100),
                   p: Principal = Depends(require_user), db: Session = Depends(get_db)):
    return [EquipmentOut.of(e) for e in services.find_available(db, q, start_at, end_at)]


@router.get("/equipment/{equipment_id}/history", response_model=list[HistoryItemOut])
def equipment_history(equipment_id: int, p: Principal = Depends(require_user), db: Session = Depends(get_db)):
    return services.condition_history(db, get_storage(), equipment_id)


@router.get("/bookings/mine", response_model=list[BookingOut])
def my_bookings(p: Principal = Depends(require_user), db: Session = Depends(get_db)):
    return [BookingOut.of(b) for b in services.list_user_bookings(db, p.user)]


@router.get("/waitlist/mine", response_model=list[WaitlistOut])
def my_waitlist(p: Principal = Depends(require_user), db: Session = Depends(get_db)):
    return [WaitlistOut.of(w) for w in services.list_user_waitlist(db, p.user)]


# --------------------------------------------------------------------------- write endpoints

@router.post("/bookings", response_model=BookingOut, status_code=status.HTTP_201_CREATED)
def create_booking(body: BookingCreate, p: Principal = Depends(require_write), db: Session = Depends(get_db)):
    return BookingOut.of(services.create_booking(db, p.user, body.equipment_id, body.start_at, body.end_at, body.purpose))


@router.post("/bookings/{booking_id}/cancel", response_model=BookingOut)
def cancel_booking(booking_id: int, p: Principal = Depends(require_write), db: Session = Depends(get_db)):
    return BookingOut.of(services.cancel_booking(db, p.user, booking_id))


@router.post("/bookings/{booking_id}/return", response_model=BookingOut)
async def return_booking(booking_id: int, photo: UploadFile = File(...), note: str = Form("", max_length=500),
                         p: Principal = Depends(require_write), db: Session = Depends(get_db)):
    data = await photo.read(services.MAX_PHOTO_BYTES + 1)
    return BookingOut.of(services.return_booking(db, get_storage(), p.user, booking_id, data, photo.content_type or "", note))


@router.post("/waitlist", response_model=WaitlistOut, status_code=status.HTTP_201_CREATED)
def join_waitlist(body: WaitlistCreate, p: Principal = Depends(require_write), db: Session = Depends(get_db)):
    entry, position = services.join_waitlist(db, p.user, body.equipment_id, body.start_at, body.end_at)
    return WaitlistOut.of(entry, position)


# --------------------------------------------------------------------------- technician endpoints

@router.get("/bookings", response_model=list[BookingOut])
def list_bookings(view: Literal["pending", "overdue", "active", "all"] = "pending",
                  p: Principal = Depends(require_technician), db: Session = Depends(get_db)):
    return [BookingOut.of(b) for b in services.list_bookings(db, view)]


@router.post("/bookings/{booking_id}/approve", response_model=BookingOut)
def approve_booking(booking_id: int, p: Principal = Depends(require_technician_write), db: Session = Depends(get_db)):
    return BookingOut.of(services.decide_booking(db, booking_id, approve=True))


@router.post("/bookings/{booking_id}/reject", response_model=BookingOut)
def reject_booking(booking_id: int, p: Principal = Depends(require_technician_write), db: Session = Depends(get_db)):
    return BookingOut.of(services.decide_booking(db, booking_id, approve=False))


@router.post("/equipment", response_model=EquipmentOut, status_code=status.HTTP_201_CREATED)
def create_equipment(body: EquipmentCreate, p: Principal = Depends(require_technician_write), db: Session = Depends(get_db)):
    return EquipmentOut.of(services.create_equipment(db, body.name, body.category, body.description, body.location, body.high_value))


@router.patch("/equipment/{equipment_id}", response_model=EquipmentOut)
def update_equipment_status(equipment_id: int, body: EquipmentStatusUpdate,
                            p: Principal = Depends(require_technician_write), db: Session = Depends(get_db)):
    return EquipmentOut.of(services.set_equipment_status(db, equipment_id, body.status))


@router.post("/reports/usage", response_model=ReportOut)
def export_usage_report(days: int = Query(7, ge=1, le=90),
                        p: Principal = Depends(require_technician_write), db: Session = Depends(get_db)):
    return services.export_usage_report(db, get_storage(), days)
