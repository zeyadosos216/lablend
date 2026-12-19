"""Server-rendered web pages (HTML forms) for students and technicians."""

from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import quote

import qrcode
import qrcode.image.svg
from fastapi import APIRouter, Depends, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

from . import agent, services
from .config import settings
from .db import get_db
from .models import User
from .services import ServiceError
from .storage import LocalStorage, get_storage

router = APIRouter(include_in_schema=False)
templates = Jinja2Templates(directory=str(Path(__file__).parent / "templates"))


def _fmt_dt(value: datetime | None, fmt: str = "%a %d %b %Y, %H:%M") -> str:
    return value.astimezone(settings.timezone).strftime(fmt) if value else ""


def _initials(name: str) -> str:
    parts = [p for p in name.split() if p]
    return "".join(p[0] for p in parts[:2]).upper() or "?"


def _fmt_local(value: str, fmt: str = "%a %d %b, %H:%M") -> str:
    """Format a datetime-local form value ("2026-12-05T18:00") for display."""
    try:
        return datetime.fromisoformat(value).strftime(fmt)
    except ValueError:
        return value


templates.env.filters["dt"] = _fmt_dt
templates.env.filters["local_dt"] = _fmt_local
templates.env.filters["slug"] = lambda s: "".join(c if c.isalnum() else "-" for c in (s or "").lower())
templates.env.filters["initials"] = _initials
templates.env.globals["is_overdue"] = services.is_overdue
_icons = templates.env.get_template("_icons.html").module
templates.env.globals["icon"] = _icons.icon
templates.env.globals["cat_icon"] = _icons.cat_icon
templates.env.globals["brand_mark"] = _icons.brand_mark
templates.env.globals["tick"] = _icons.tick
# Cloud names shown in the UI follow the storage backend, so the same image reads right on AWS and Azure.
templates.env.globals["CLOUD"] = {
    "azure": {"store": "Azure Blob Storage", "stack": "Azure VM · Managed Disk · Blob Storage"},
    "s3": {"store": "Amazon S3", "stack": "Amazon EC2 · EBS · S3"},
}.get(settings.storage_backend, {"store": "local storage", "stack": "Docker volumes"})
templates.env.globals["CATEGORY_ICONS"] = ("oscilloscope", "microcontroller", "multimeter", "soldering", "power supply", "signal generator")


# --------------------------------------------------------------------------- helpers

def flash(request: Request, message: str, category: str = "info") -> None:
    request.session.setdefault("flash", []).append([category, message])


def render(request: Request, name: str, user: User | None, **context) -> HTMLResponse:
    messages = request.session.pop("flash", [])
    return templates.TemplateResponse(request, name, {"user": user, "messages": messages, **context})


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url, status_code=303)


def current_user(request: Request, db: Session) -> User | None:
    user_id = request.session.get("user_id")
    return db.get(User, user_id) if user_id else None


class LoginRequired(Exception):
    pass


def login_required(request: Request, db: Session = Depends(get_db)) -> User:
    user = current_user(request, db)
    if user is None:
        raise LoginRequired()
    return user


def parse_local(value: str) -> datetime:
    """Parse an <input type="datetime-local"> value as lab local time."""
    try:
        return datetime.fromisoformat(value).replace(tzinfo=settings.timezone)
    except ValueError:
        raise ServiceError(422, "Enter a valid date and time") from None


def default_window() -> tuple[str, str]:
    now = datetime.now(settings.timezone).replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
    fmt = "%Y-%m-%dT%H:%M"
    return now.strftime(fmt), (now + timedelta(hours=2)).strftime(fmt)


# --------------------------------------------------------------------------- auth pages

@router.get("/")
def home(request: Request, db: Session = Depends(get_db)):
    return redirect("/equipment" if current_user(request, db) else "/login")


@router.get("/login")
def login_page(request: Request, next: str = "/equipment"):
    return render(request, "login.html", None, next=next)


@router.post("/login")
def login(request: Request, email: str = Form(...), password: str = Form(...), next: str = Form("/equipment"),
          db: Session = Depends(get_db)):
    user = services.authenticate(db, email, password)
    if user is None:
        flash(request, "Wrong email or password", "error")
        return redirect(f"/login?next={quote(next)}")
    request.session.clear()
    request.session["user_id"] = user.id
    # Only allow redirects to pages on this site.
    return redirect(next if next.startswith("/") and not next.startswith("//") else "/equipment")


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return redirect("/login")


@router.get("/register")
def register_page(request: Request):
    return render(request, "register.html", None)


@router.post("/register")
def register(request: Request, email: str = Form(...), full_name: str = Form(...), password: str = Form(...),
             db: Session = Depends(get_db)):
    try:
        user = services.register_student(db, email, full_name, password)
    except ServiceError as e:
        flash(request, e.message, "error")
        return redirect("/register")
    request.session.clear()
    request.session["user_id"] = user.id
    flash(request, "Welcome to LabLend!", "success")
    return redirect("/equipment")


# --------------------------------------------------------------------------- equipment

@router.get("/equipment")
def equipment_list(request: Request, q: str = "", category: str = "",
                   user: User = Depends(login_required), db: Session = Depends(get_db)):
    # All categories are sent; the category tabs filter in the browser (category= preselects a tab).
    items = services.search_equipment(db, q or None, None)
    return render(request, "equipment_list.html", user, items=items, q=q, category=category,
                  categories=services.list_categories(db))


@router.get("/equipment/{equipment_id}")
def equipment_detail(request: Request, equipment_id: int, start: str = "", end: str = "",
                     user: User = Depends(login_required), db: Session = Depends(get_db)):
    try:
        item = services.get_equipment(db, equipment_id)
    except ServiceError as e:
        flash(request, e.message, "error")
        return redirect("/equipment")
    start_default, end_default = default_window()
    start, end = start or start_default, end or end_default
    availability = None
    try:
        availability = services.check_availability(db, item.id, parse_local(start), parse_local(end))
    except ServiceError as e:
        flash(request, e.message, "error")
    history = services.condition_history(db, get_storage(), item.id)
    return render(request, "equipment_detail.html", user, item=item, start=start, end=end,
                  availability=availability, history=history)


@router.get("/equipment/{equipment_id}/qr.svg")
def equipment_qr(equipment_id: int, db: Session = Depends(get_db)):
    item = services.get_equipment(db, equipment_id)
    image = qrcode.make(f"{settings.public_base_url}/equipment/{item.id}", image_factory=qrcode.image.svg.SvgPathImage, box_size=12)
    return Response(image.to_string(), media_type="image/svg+xml")


@router.post("/equipment/{equipment_id}/book")
def book(request: Request, equipment_id: int, start: str = Form(...), end: str = Form(...), purpose: str = Form(""),
         user: User = Depends(login_required), db: Session = Depends(get_db)):
    try:
        booking = services.create_booking(db, user, equipment_id, parse_local(start), parse_local(end), purpose)
    except ServiceError as e:
        flash(request, e.message, "error")
        return redirect(f"/equipment/{equipment_id}?start={quote(start)}&end={quote(end)}")
    if booking.status == "pending":
        flash(request, f"Booking #{booking.id} created — waiting for technician approval (high-value item).", "info")
    else:
        flash(request, f"Booking #{booking.id} confirmed.", "success")
    return redirect("/bookings")


@router.post("/equipment/{equipment_id}/waitlist")
def waitlist(request: Request, equipment_id: int, start: str = Form(...), end: str = Form(...),
             user: User = Depends(login_required), db: Session = Depends(get_db)):
    try:
        _, position = services.join_waitlist(db, user, equipment_id, parse_local(start), parse_local(end))
        flash(request, f"You are #{position} on the waitlist. You'll see a notice here if the slot frees up.", "success")
    except ServiceError as e:
        flash(request, e.message, "error")
    return redirect("/bookings")


# --------------------------------------------------------------------------- my bookings

@router.get("/bookings")
def my_bookings(request: Request, user: User = Depends(login_required), db: Session = Depends(get_db)):
    return render(request, "bookings.html", user, bookings=services.list_user_bookings(db, user),
                  waitlist=services.list_user_waitlist(db, user), now=services.utcnow())


@router.post("/bookings/{booking_id}/cancel")
def cancel(request: Request, booking_id: int, user: User = Depends(login_required), db: Session = Depends(get_db)):
    try:
        services.cancel_booking(db, user, booking_id)
        flash(request, f"Booking #{booking_id} cancelled.", "success")
    except ServiceError as e:
        flash(request, e.message, "error")
    return redirect("/bookings")


@router.post("/bookings/{booking_id}/return")
async def return_item(request: Request, booking_id: int, photo: UploadFile = File(...), note: str = Form(""),
                      user: User = Depends(login_required), db: Session = Depends(get_db)):
    data = await photo.read(services.MAX_PHOTO_BYTES + 1)
    try:
        services.return_booking(db, get_storage(), user, booking_id, data, photo.content_type or "", note)
        flash(request, f"Booking #{booking_id} returned. Condition photo saved.", "success")
    except ServiceError as e:
        flash(request, e.message, "error")
    return redirect("/bookings")


@router.post("/waitlist/{entry_id}/leave")
def leave_waitlist(request: Request, entry_id: int, user: User = Depends(login_required), db: Session = Depends(get_db)):
    try:
        services.leave_waitlist(db, user, entry_id)
        flash(request, "Removed from the waitlist.", "success")
    except ServiceError as e:
        flash(request, e.message, "error")
    return redirect("/bookings")


# --------------------------------------------------------------------------- technician

def technician_required(user: User = Depends(login_required)) -> User:
    if not user.is_technician:
        raise ServiceError(403, "Technician role required")
    return user


@router.get("/tech")
def tech_dashboard(request: Request, user: User = Depends(technician_required), db: Session = Depends(get_db)):
    return render(request, "tech.html", user,
                  pending=services.list_bookings(db, "pending"), overdue=services.list_bookings(db, "overdue"),
                  active=services.list_bookings(db, "active"), items=services.search_equipment(db, limit=200),
                  report_url=request.session.pop("report_url", None))


@router.post("/tech/bookings/{booking_id}/{decision}")
def tech_decide(request: Request, booking_id: int, decision: str,
                user: User = Depends(technician_required), db: Session = Depends(get_db)):
    try:
        if decision not in ("approve", "reject"):
            raise ServiceError(404, "Unknown action")
        services.decide_booking(db, booking_id, approve=decision == "approve")
        flash(request, f"Booking #{booking_id} {decision}d.", "success")
    except ServiceError as e:
        flash(request, e.message, "error")
    return redirect("/tech")


@router.post("/tech/equipment")
def tech_add_equipment(request: Request, name: str = Form(...), category: str = Form(...), description: str = Form(""),
                       location: str = Form(""), high_value: bool = Form(False),
                       user: User = Depends(technician_required), db: Session = Depends(get_db)):
    try:
        item = services.create_equipment(db, name, category, description, location, high_value)
        flash(request, f"Added {item.name}.", "success")
    except ServiceError as e:
        flash(request, e.message, "error")
    return redirect("/tech")


@router.post("/tech/equipment/{equipment_id}/status")
def tech_set_status(request: Request, equipment_id: int, status: str = Form(...),
                    user: User = Depends(technician_required), db: Session = Depends(get_db)):
    try:
        item = services.set_equipment_status(db, equipment_id, status)
        flash(request, f"{item.name} is now '{item.status}'.", "success")
    except ServiceError as e:
        flash(request, e.message, "error")
    return redirect("/tech")


@router.post("/tech/report")
def tech_report(request: Request, days: int = Form(7), user: User = Depends(technician_required),
                db: Session = Depends(get_db)):
    try:
        report = services.export_usage_report(db, get_storage(), days)
    except ServiceError as e:
        flash(request, e.message, "error")
        return redirect("/tech")
    flash(request, f"Report saved to storage as {report['key']}. Download link valid for {report['expires_in'] // 60} minutes.", "success")
    request.session["report_url"] = report["url"]
    return redirect("/tech")


# --------------------------------------------------------------------------- API tokens

@router.get("/tokens")
def tokens_page(request: Request, user: User = Depends(login_required), db: Session = Depends(get_db)):
    new_token = request.session.pop("new_token", None)
    return render(request, "tokens.html", user, tokens=services.list_api_tokens(db, user), new_token=new_token)


@router.post("/tokens")
def tokens_create(request: Request, name: str = Form(...), scope: str = Form("read"),
                  user: User = Depends(login_required), db: Session = Depends(get_db)):
    try:
        _, raw = services.create_api_token(db, user, name, scope)
        request.session["new_token"] = raw   # shown once on the next page load
    except ServiceError as e:
        flash(request, e.message, "error")
    return redirect("/tokens")


@router.post("/tokens/{token_id}/revoke")
def tokens_revoke(request: Request, token_id: int, user: User = Depends(login_required), db: Session = Depends(get_db)):
    try:
        services.revoke_api_token(db, user, token_id)
        flash(request, "Token revoked.", "success")
    except ServiceError as e:
        flash(request, e.message, "error")
    return redirect("/tokens")


# --------------------------------------------------------------------------- AI assistant (bonus)

@router.get("/assistant")
def assistant_page(request: Request, user: User = Depends(login_required)):
    return render(request, "assistant.html", user, events=agent.get_events(user), configured=agent.configured(),
                  model=agent.MODEL)


@router.post("/assistant")
async def assistant_ask(request: Request, message: str = Form(..., max_length=2000), user: User = Depends(login_required)):
    if agent.configured():
        await agent.ask(user, message)
    return redirect("/assistant#end")


@router.post("/assistant/reset")
def assistant_reset(request: Request, user: User = Depends(login_required)):
    agent.reset(user)
    return redirect("/assistant")


# --------------------------------------------------------------------------- local file links

@router.get("/files/{token}")
def local_file(token: str):
    storage = get_storage()
    if not isinstance(storage, LocalStorage):
        return Response(status_code=404)
    try:
        path, content_type, filename = storage.open_signed(token)
    except (PermissionError, FileNotFoundError, ValueError):
        return Response("Link is invalid or has expired", status_code=403)
    return FileResponse(path, media_type=content_type, filename=filename)
