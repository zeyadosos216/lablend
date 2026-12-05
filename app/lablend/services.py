"""Business rules for LabLend.

The web pages, the JSON API and (later) the MCP server all go through these
functions, so every rule — validation, ownership checks, double-booking
prevention — is implemented exactly once.
"""

import csv
import io
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .config import settings
from .models import EQUIPMENT_STATUSES, ApiToken, Booking, Equipment, User, WaitlistEntry
from .security import hash_password, new_token, verify_password
from .storage import Storage

ACTIVE_STATUSES = ("pending", "approved")
MAX_BOOKING_HOURS = 8
MAX_DAYS_AHEAD = 30
MAX_PHOTO_BYTES = 5 * 1024 * 1024
PHOTO_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


class ServiceError(Exception):
    """A rule was broken; carries an HTTP status code and a user-facing message."""

    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def as_aware(value: datetime) -> datetime:
    """Treat times without a timezone as local lab time."""
    return value.replace(tzinfo=settings.timezone) if value.tzinfo is None else value


def condition_photo_key(equipment_id: int) -> str:
    # One key per item: every return photo becomes a new S3 *version* of it,
    # so the version history is the item's condition history.
    return f"equipment/{equipment_id}/condition"


# --------------------------------------------------------------------------- users

def authenticate(db: Session, email: str, password: str) -> User | None:
    user = db.scalar(select(User).where(User.email == email.strip().lower()))
    if user and verify_password(password, user.password_hash):
        return user
    return None


def register_student(db: Session, email: str, full_name: str, password: str) -> User:
    email = email.strip().lower()
    full_name = full_name.strip()
    if "@" not in email or len(email) > 254:
        raise ServiceError(422, "Enter a valid email address")
    if not 2 <= len(full_name) <= 100:
        raise ServiceError(422, "Name must be 2–100 characters")
    if len(password) < 8:
        raise ServiceError(422, "Password must be at least 8 characters")
    if db.scalar(select(User).where(User.email == email)):
        raise ServiceError(409, "An account with this email already exists")
    user = User(email=email, full_name=full_name, role="student", password_hash=hash_password(password))
    db.add(user)
    db.commit()
    return user


# --------------------------------------------------------------------------- tokens

def create_api_token(db: Session, user: User, name: str, scope: str) -> tuple[ApiToken, str]:
    name = name.strip()
    if not 1 <= len(name) <= 60:
        raise ServiceError(422, "Token name must be 1–60 characters")
    if scope not in ("read", "write"):
        raise ServiceError(422, "Scope must be 'read' or 'write'")
    raw, digest = new_token()
    token = ApiToken(user_id=user.id, name=name, token_hash=digest, prefix=raw[:10], scope=scope)
    db.add(token)
    db.commit()
    return token, raw


def list_api_tokens(db: Session, user: User) -> list[ApiToken]:
    return list(db.scalars(select(ApiToken).where(ApiToken.user_id == user.id).order_by(ApiToken.created_at.desc())))


def revoke_api_token(db: Session, user: User, token_id: int) -> None:
    token = db.get(ApiToken, token_id)
    if token is None or token.user_id != user.id:
        raise ServiceError(404, "Token not found")
    if token.revoked_at is None:
        token.revoked_at = utcnow()
        db.commit()


# --------------------------------------------------------------------------- equipment

def search_equipment(db: Session, q: str | None = None, category: str | None = None, limit: int = 50) -> list[Equipment]:
    stmt = select(Equipment).where(Equipment.status != "retired")
    if q and q.strip():
        term = q.strip()
        stmt = stmt.where(
            or_(
                Equipment.name.icontains(term, autoescape=True),
                Equipment.category.icontains(term, autoescape=True),
                Equipment.description.icontains(term, autoescape=True),
            )
        )
    if category:
        stmt = stmt.where(Equipment.category == category)
    return list(db.scalars(stmt.order_by(Equipment.category, Equipment.name).limit(limit)))


def list_categories(db: Session) -> list[str]:
    return list(db.scalars(select(Equipment.category).where(Equipment.status != "retired").distinct().order_by(Equipment.category)))


def get_equipment(db: Session, equipment_id: int) -> Equipment:
    item = db.get(Equipment, equipment_id)
    if item is None or item.status == "retired":
        raise ServiceError(404, "Equipment not found")
    return item


def create_equipment(db: Session, name: str, category: str, description: str, location: str, high_value: bool) -> Equipment:
    name, category = name.strip(), category.strip().lower()
    if not 2 <= len(name) <= 100:
        raise ServiceError(422, "Name must be 2–100 characters")
    if not 2 <= len(category) <= 50:
        raise ServiceError(422, "Category must be 2–50 characters")
    item = Equipment(
        name=name, category=category, description=description.strip()[:2000],
        location=location.strip()[:100], high_value=high_value, status="available",
    )
    db.add(item)
    db.commit()
    return item


def set_equipment_status(db: Session, equipment_id: int, status: str) -> Equipment:
    if status not in EQUIPMENT_STATUSES:
        raise ServiceError(422, f"Status must be one of: {', '.join(EQUIPMENT_STATUSES)}")
    item = db.get(Equipment, equipment_id)
    if item is None:
        raise ServiceError(404, "Equipment not found")
    item.status = status
    db.commit()
    return item


# --------------------------------------------------------------------------- availability

def validate_window(start: datetime, end: datetime, *, for_booking: bool) -> tuple[datetime, datetime]:
    start, end = as_aware(start), as_aware(end)
    if end <= start:
        raise ServiceError(422, "End time must be after start time")
    if end - start > timedelta(hours=MAX_BOOKING_HOURS):
        raise ServiceError(422, f"A booking can last at most {MAX_BOOKING_HOURS} hours")
    if for_booking:
        if start < utcnow() - timedelta(minutes=5):
            raise ServiceError(422, "Start time is in the past")
        if start > utcnow() + timedelta(days=MAX_DAYS_AHEAD):
            raise ServiceError(422, f"Bookings can be made at most {MAX_DAYS_AHEAD} days ahead")
    return start, end


def find_conflicts(db: Session, equipment_id: int, start: datetime, end: datetime) -> list[Booking]:
    return list(
        db.scalars(
            select(Booking)
            .where(
                Booking.equipment_id == equipment_id,
                Booking.status.in_(ACTIVE_STATUSES),
                Booking.start_at < end,
                Booking.end_at > start,
            )
            .order_by(Booking.start_at)
        )
    )


def check_availability(db: Session, equipment_id: int, start: datetime, end: datetime) -> dict:
    start, end = validate_window(start, end, for_booking=False)
    item = get_equipment(db, equipment_id)
    conflicts = find_conflicts(db, item.id, start, end)
    if item.status != "available":
        reason = f"Item is currently marked '{item.status}'"
    elif conflicts:
        reason = "Already booked for part of this time"
    else:
        reason = None
    return {"equipment": item, "available": reason is None, "reason": reason, "conflicts": conflicts}


def find_available(db: Session, q: str | None, start: datetime, end: datetime) -> list[Equipment]:
    start, end = validate_window(start, end, for_booking=False)
    return [
        item for item in search_equipment(db, q=q)
        if item.status == "available" and not find_conflicts(db, item.id, start, end)
    ]


# --------------------------------------------------------------------------- bookings

def create_booking(db: Session, user: User, equipment_id: int, start: datetime, end: datetime, purpose: str = "") -> Booking:
    start, end = validate_window(start, end, for_booking=True)
    item = get_equipment(db, equipment_id)
    if item.status != "available":
        raise ServiceError(409, f"{item.name} is currently marked '{item.status}' and cannot be booked")
    if find_conflicts(db, item.id, start, end):
        raise ServiceError(409, f"{item.name} is already booked for part of that time")

    status = "pending" if item.high_value and not user.is_technician else "approved"
    booking = Booking(
        user_id=user.id, equipment_id=item.id, start_at=start, end_at=end,
        status=status, purpose=(purpose or "").strip()[:200],
    )
    db.add(booking)
    try:
        db.commit()
    except IntegrityError:
        # The database exclusion constraint caught a booking made at the same moment.
        db.rollback()
        raise ServiceError(409, f"{item.name} was just booked by someone else for that time") from None
    return booking


def get_booking_for(db: Session, user: User, booking_id: int) -> Booking:
    booking = db.get(Booking, booking_id)
    # Students only see their own bookings; a 404 does not reveal that others exist.
    if booking is None or (booking.user_id != user.id and not user.is_technician):
        raise ServiceError(404, "Booking not found")
    return booking


def list_user_bookings(db: Session, user: User) -> list[Booking]:
    return list(db.scalars(select(Booking).where(Booking.user_id == user.id).order_by(Booking.start_at.desc())))


def is_overdue(booking: Booking) -> bool:
    return booking.status == "approved" and booking.end_at < utcnow()


def cancel_booking(db: Session, user: User, booking_id: int) -> Booking:
    booking = get_booking_for(db, user, booking_id)
    if booking.status not in ACTIVE_STATUSES:
        raise ServiceError(409, f"Only pending or approved bookings can be cancelled (this one is '{booking.status}')")
    if booking.start_at <= utcnow() and not user.is_technician:
        raise ServiceError(409, "This booking has already started — return the item instead")
    booking.status = "cancelled"
    _notify_waitlist(db, booking)
    db.commit()
    return booking


def _looks_like_image(data: bytes, content_type: str) -> bool:
    # Check the file's real signature, not just the type the browser claims.
    if content_type == "image/jpeg":
        return data.startswith(b"\xff\xd8\xff")
    if content_type == "image/png":
        return data.startswith(b"\x89PNG\r\n\x1a\n")
    if content_type == "image/webp":
        return data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    return False


def return_booking(db: Session, storage: Storage, user: User, booking_id: int,
                   photo: bytes, content_type: str, note: str = "") -> Booking:
    booking = get_booking_for(db, user, booking_id)
    if booking.status != "approved":
        raise ServiceError(409, f"Only approved bookings can be returned (this one is '{booking.status}')")
    if content_type not in PHOTO_TYPES:
        raise ServiceError(415, "Condition photo must be a JPEG, PNG or WebP image")
    if not photo:
        raise ServiceError(422, "A condition photo is required")
    if len(photo) > MAX_PHOTO_BYTES:
        raise ServiceError(413, "Photo must be 5 MB or smaller")
    if not _looks_like_image(photo, content_type):
        raise ServiceError(415, "File content does not match an image of that type")

    version_id = storage.put(
        condition_photo_key(booking.equipment_id), photo, content_type,
        metadata={"booking-id": str(booking.id), "returned-by": str(user.id)},
    )
    booking.status = "returned"
    booking.returned_at = utcnow()
    booking.condition_note = (note or "").strip()[:500] or None
    booking.photo_version_id = version_id
    _notify_waitlist(db, booking)
    db.commit()
    return booking


def decide_booking(db: Session, booking_id: int, approve: bool) -> Booking:
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise ServiceError(404, "Booking not found")
    if booking.status != "pending":
        raise ServiceError(409, f"Only pending bookings can be approved or rejected (this one is '{booking.status}')")
    booking.status = "approved" if approve else "rejected"
    if not approve:
        _notify_waitlist(db, booking)
    db.commit()
    return booking


def list_bookings(db: Session, view: str) -> list[Booking]:
    """Technician views: pending, overdue, active (approved, not ended) or all."""
    stmt = select(Booking)
    now = utcnow()
    if view == "pending":
        stmt = stmt.where(Booking.status == "pending")
    elif view == "overdue":
        stmt = stmt.where(Booking.status == "approved", Booking.end_at < now)
    elif view == "active":
        stmt = stmt.where(Booking.status == "approved", Booking.end_at >= now)
    return list(db.scalars(stmt.order_by(Booking.start_at).limit(200)))


# --------------------------------------------------------------------------- waitlist

def join_waitlist(db: Session, user: User, equipment_id: int, start: datetime, end: datetime) -> tuple[WaitlistEntry, int]:
    start, end = validate_window(start, end, for_booking=True)
    item = get_equipment(db, equipment_id)
    if item.status == "available" and not find_conflicts(db, item.id, start, end):
        raise ServiceError(409, f"{item.name} is free for that time — book it directly instead")
    duplicate = db.scalar(
        select(WaitlistEntry).where(
            WaitlistEntry.user_id == user.id, WaitlistEntry.equipment_id == item.id,
            WaitlistEntry.status == "waiting", WaitlistEntry.start_at < end, WaitlistEntry.end_at > start,
        )
    )
    if duplicate:
        raise ServiceError(409, "You are already on the waitlist for this item at that time")
    entry = WaitlistEntry(user_id=user.id, equipment_id=item.id, start_at=start, end_at=end, status="waiting")
    db.add(entry)
    db.commit()
    position = db.scalar(
        select(func.count()).select_from(WaitlistEntry).where(
            WaitlistEntry.equipment_id == item.id, WaitlistEntry.status == "waiting", WaitlistEntry.id <= entry.id
        )
    )
    return entry, int(position or 1)


def list_user_waitlist(db: Session, user: User) -> list[WaitlistEntry]:
    return list(
        db.scalars(
            select(WaitlistEntry)
            .where(WaitlistEntry.user_id == user.id, WaitlistEntry.status != "cancelled", WaitlistEntry.end_at > utcnow())
            .order_by(WaitlistEntry.start_at)
        )
    )


def leave_waitlist(db: Session, user: User, entry_id: int) -> None:
    entry = db.get(WaitlistEntry, entry_id)
    if entry is None or entry.user_id != user.id:
        raise ServiceError(404, "Waitlist entry not found")
    entry.status = "cancelled"
    db.commit()


def _notify_waitlist(db: Session, freed: Booking) -> None:
    """A slot was freed: mark overlapping waitlist entries as 'notified'."""
    entries = db.scalars(
        select(WaitlistEntry).where(
            WaitlistEntry.equipment_id == freed.equipment_id, WaitlistEntry.status == "waiting",
            WaitlistEntry.start_at < freed.end_at, WaitlistEntry.end_at > freed.start_at,
        )
    )
    for entry in entries:
        entry.status = "notified"


# --------------------------------------------------------------------------- condition history & reports

def condition_history(db: Session, storage: Storage, equipment_id: int) -> list[dict]:
    item = get_equipment(db, equipment_id)
    key = condition_photo_key(item.id)
    versions = storage.list_versions(key)
    by_version = {
        b.photo_version_id: b
        for b in db.scalars(select(Booking).where(Booking.equipment_id == item.id, Booking.photo_version_id.is_not(None)))
    }
    history = []
    for v in versions:
        booking = by_version.get(v.version_id)
        history.append({
            "version_id": v.version_id,
            "uploaded_at": v.last_modified,
            "size": v.size,
            "url": storage.presign(key, v.version_id),
            "booking_id": booking.id if booking else None,
            "returned_by": booking.user.full_name if booking else None,
            "note": booking.condition_note if booking else None,
        })
    return history


def usage_report_csv(db: Session, days: int = 7) -> bytes:
    since = utcnow() - timedelta(days=days)
    rows = db.scalars(select(Booking).where(Booking.start_at >= since).order_by(Booking.start_at))
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    writer.writerow(["booking_id", "equipment", "category", "student", "start", "end", "status", "overdue", "returned_at", "condition_note"])
    tz = settings.timezone
    for b in rows:
        writer.writerow([
            b.id, b.equipment.name, b.equipment.category, b.user.full_name,
            b.start_at.astimezone(tz).isoformat(timespec="minutes"),
            b.end_at.astimezone(tz).isoformat(timespec="minutes"),
            b.status, "yes" if is_overdue(b) else "no",
            b.returned_at.astimezone(tz).isoformat(timespec="minutes") if b.returned_at else "",
            b.condition_note or "",
        ])
    return buffer.getvalue().encode("utf-8")


def export_usage_report(db: Session, storage: Storage, days: int = 7) -> dict:
    if not 1 <= days <= 90:
        raise ServiceError(422, "Report period must be 1–90 days")
    stamp = utcnow().strftime("%Y%m%d-%H%M%S")
    key = f"reports/usage-{stamp}.csv"
    filename = f"lablend-usage-{stamp}.csv"
    storage.put(key, usage_report_csv(db, days), "text/csv")
    return {"key": key, "url": storage.presign(key, filename=filename), "expires_in": settings.presign_seconds}
