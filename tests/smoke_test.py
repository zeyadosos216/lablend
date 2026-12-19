"""End-to-end smoke test for a running LabLend instance.

Exercises both key workflows (find & book, return with condition photo) plus
the security rules, using only the Python standard library.

Usage:
    DEMO_PASSWORD=... python tests/smoke_test.py [BASE_URL]
    (BASE_URL defaults to http://localhost:8000)

Exit code 0 = all checks passed, 1 = at least one failed.
"""

import http.cookiejar
import json
import os
import re
import struct
import sys
import urllib.error
import urllib.parse
import urllib.request
import uuid
import zlib
from datetime import datetime, timedelta

BASE = (sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8000").rstrip("/")
PASSWORD = os.environ.get("DEMO_PASSWORD") or sys.exit("Set DEMO_PASSWORD (from your .env file)")

results: list[tuple[bool, str]] = []


def check(ok: bool, label: str) -> None:
    results.append((ok, label))
    print(("PASS " if ok else "FAIL ") + label)


class Client:
    def __init__(self, token: str | None = None):
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), NoRedirect()
        )
        self.token = token

    def request(self, method: str, path: str, data: bytes | None = None, headers: dict | None = None):
        url = path if path.startswith("http") else BASE + path
        req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
        if self.token:
            req.add_header("Authorization", f"Bearer {self.token}")
        try:
            with self.opener.open(req, timeout=15) as resp:
                return resp.status, resp.read(), dict(resp.headers)
        except urllib.error.HTTPError as e:
            return e.code, e.read(), dict(e.headers)

    def json(self, method: str, path: str, body: dict | None = None):
        data = json.dumps(body).encode() if body is not None else None
        status, raw, _ = self.request(method, path, data, {"Content-Type": "application/json"} if data else {})
        try:
            return status, json.loads(raw) if raw else None
        except json.JSONDecodeError:
            return status, raw.decode(errors="replace")

    def form(self, path: str, fields: dict):
        return self.request("POST", path, urllib.parse.urlencode(fields).encode(),
                            {"Content-Type": "application/x-www-form-urlencoded"})

    def upload(self, path: str, fields: dict, file_field: str, filename: str, content: bytes, content_type: str):
        boundary = uuid.uuid4().hex
        parts = []
        for k, v in fields.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{file_field}"; filename="{filename}"\r\n'
                     f"Content-Type: {content_type}\r\n\r\n".encode() + content + b"\r\n")
        parts.append(f"--{boundary}--\r\n".encode())
        status, raw, _ = self.request("POST", path, b"".join(parts), {"Content-Type": f"multipart/form-data; boundary={boundary}"})
        return status, json.loads(raw) if raw else None

    def login(self, email: str) -> bool:
        status, _, headers = self.form("/login", {"email": email, "password": PASSWORD, "next": "/equipment"})
        return status == 303 and headers.get("location", headers.get("Location")) == "/equipment"


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def tiny_png(rgb: tuple[int, int, int]) -> bytes:
    """A valid 1x1 PNG image in the given colour."""
    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)
    raw = b"\x00" + bytes(rgb)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def local(dt: datetime) -> str:
    return dt.strftime("%Y-%m-%dT%H:%M:00")   # no timezone → read as lab local time


# ----------------------------------------------------------------------------- tests

anon = Client()
status, body = anon.json("GET", "/health")
check(status == 200 and body.get("database") == "ok", "T2  /health reports app + database healthy")

status, _ = anon.json("GET", "/api/v1/equipment")
check(status == 401, "T6  API without credentials is rejected (401)")

demo_student, tech = Client(), Client()
check(demo_student.login("nour@lablend.test"), "T1  student can log in")
check(tech.login("tech@lablend.test"), "T1  technician can log in")

# A fresh student per run keeps the test repeatable (no leftover waitlist entries).
student = Client()
run_id = uuid.uuid4().hex[:8]
status, _, headers = student.form("/register", {"email": f"smoke-{run_id}@lablend.test", "full_name": f"Smoke Test {run_id}",
                                                "password": f"Smoke-{uuid.uuid4().hex}"})
check(status == 303 and headers.get("location", headers.get("Location")) == "/equipment", "T1  new student can register")

# --- W1: find and book -------------------------------------------------------
status, items = student.json("GET", "/api/v1/equipment?q=oscilloscope")
check(status == 200 and len(items) >= 2, f"W1  search 'oscilloscope' finds items ({len(items) if isinstance(items, list) else 0})")
scope_id = items[0]["id"]

tomorrow = (datetime.now() + timedelta(days=1)).replace(minute=0, second=0, microsecond=0)
busy_start, busy_end = tomorrow.replace(hour=10), tomorrow.replace(hour=12)
# The seed data books tomorrow 10:00-12:00 relative to the day the database was seeded. On an older
# database that booking is in the past, so the demo student books the slot first (a conflict either way).
status, av = demo_student.json("GET", f"/api/v1/equipment/{scope_id}/availability?start_at={local(busy_start)}&end_at={local(busy_end)}")
if status == 200 and av["available"]:
    demo_student.json("POST", "/api/v1/bookings", {"equipment_id": scope_id, "start_at": local(busy_start),
                                                   "end_at": local(busy_end), "purpose": "smoke test: busy slot"})
status, av = student.json("GET", f"/api/v1/equipment/{scope_id}/availability?start_at={local(busy_start)}&end_at={local(busy_end)}")
check(status == 200 and av["available"] is False and av["conflicts"], "W1  availability shows the existing 10:00-12:00 booking as a conflict")

# Earlier runs book 13:00-15:00 slots, so use the first day where that slot is still free.
av = {"available": False}
for day in range(1, 29):
    free_start = (tomorrow + timedelta(days=day - 1)).replace(hour=13)
    free_end = free_start.replace(hour=15)
    status, av = student.json("GET", f"/api/v1/equipment/{scope_id}/availability?start_at={local(free_start)}&end_at={local(free_end)}")
    if status == 200 and av["available"]:
        break
check(status == 200 and av["available"] is True, f"W1  {free_start:%d %b} 13:00-15:00 is available")

status, booking = student.json("POST", "/api/v1/bookings", {"equipment_id": scope_id, "start_at": local(free_start), "end_at": local(free_end), "purpose": "smoke test"})
check(status == 201 and booking["status"] == "pending", "W1  booking a high-value item -> 'pending' (needs approval)")
scope_booking = booking["id"] if status == 201 else None

status, body = student.json("POST", "/api/v1/bookings", {"equipment_id": scope_id, "start_at": local(free_start), "end_at": local(free_end)})
check(status == 409, "W1  double booking the same slot is refused (409)")

status, body = student.json("POST", "/api/v1/bookings", {"equipment_id": scope_id, "start_at": local(free_end), "end_at": local(free_start)})
check(status == 422, "W1  end before start is rejected (422)")

status, body = student.json("GET", "/api/v1/bookings?view=pending")
check(status == 403, "T6  student cannot use technician endpoints (403)")

status, body = tech.json("POST", f"/api/v1/bookings/{scope_booking}/approve")
check(status == 200 and body["status"] == "approved", "W1  technician approves the pending booking")

status, body = student.json("POST", "/api/v1/bookings/1/cancel")
check(status == 404, "T6  student cannot cancel another student's booking (404)")

status, wl = student.json("POST", "/api/v1/waitlist", {"equipment_id": scope_id, "start_at": local(busy_start), "end_at": local(busy_end)})
check(status == 201 and wl["position"] >= 1, "W1  student joins the waitlist for the busy slot")

# --- W2: return with condition photo (twice, to build version history) --------
status, kits = student.json("GET", "/api/v1/equipment?q=arduino")
kit_id = kits[0]["id"]
soon = datetime.now().replace(second=0, microsecond=0) + timedelta(minutes=10)
version_count_before = len(student.json("GET", f"/api/v1/equipment/{kit_id}/history")[1])

for i, colour in enumerate([(200, 30, 30), (30, 160, 60)], start=1):
    start = soon + timedelta(hours=3 * (i - 1) + 1)
    status, b = student.json("POST", "/api/v1/bookings", {"equipment_id": kit_id, "start_at": local(start), "end_at": local(start + timedelta(hours=1))})
    check(status == 201 and b["status"] == "approved", f"W2  booking #{i} of a normal item is approved immediately")
    status, r = student.upload(f"/api/v1/bookings/{b['id']}/return", {"note": f"smoke test return {i}"}, "photo", "condition.png", tiny_png(colour), "image/png")
    check(status == 200 and r["status"] == "returned", f"W2  return #{i} with condition photo succeeds")

status, r = student.upload(f"/api/v1/bookings/{b['id']}/return", {}, "photo", "x.png", tiny_png((0, 0, 0)), "image/png")
check(status == 409, "W2  returning the same booking twice is refused (409)")

status, r = student.upload(f"/api/v1/bookings/{scope_booking}/return", {}, "photo", "fake.png", b"not really an image", "image/png")
check(status == 415, "W2  a fake 'image' is rejected by content check (415)")

status, history = student.json("GET", f"/api/v1/equipment/{kit_id}/history")
check(status == 200 and len(history) == version_count_before + 2, f"W2  condition history has {len(history)} versions (2 new)")
if history:
    s, raw, h = anon.request("GET", history[0]["url"])
    check(s == 200 and raw.startswith(b"\x89PNG"), "W2  presigned link downloads the latest photo")

# --- technician report --------------------------------------------------------
status, rep = tech.json("POST", "/api/v1/reports/usage?days=7")
check(status == 200 and rep["key"].startswith("reports/"), "TECH usage report exported to storage")
if status == 200:
    s, raw, _ = anon.request("GET", rep["url"])
    check(s == 200 and raw.startswith(b"booking_id,"), "TECH report download link returns the CSV")

# --- API tokens: read-only vs write vs invalid ---------------------------------
status, _, _ = student.form("/tokens", {"name": "smoke-test read", "scope": "read"})
status, page, _ = student.request("GET", "/tokens")
match = re.search(rb"(ll_[A-Za-z0-9_\-]{20,})", page)
check(match is not None, "T6  read-only API token created")
if match:
    reader = Client(token=match.group(1).decode())
    status, me = reader.json("GET", "/api/v1/me")
    check(status == 200 and me["scope"] == "read", "T6  read token can read (/me)")
    status, _ = reader.json("POST", "/api/v1/bookings", {"equipment_id": kit_id, "start_at": local(soon + timedelta(days=2)), "end_at": local(soon + timedelta(days=2, hours=1))})
    check(status == 403, "T6  read token cannot create bookings (403)")

status, _ = Client(token="ll_this-is-not-a-real-token").json("GET", "/api/v1/me")
check(status == 401, "T6  invalid token is rejected (401)")

# --- Web pages render (catches template errors) --------------------------------
pages = [(anon, "/login"), (anon, "/register"), (student, "/equipment"), (student, "/equipment?category=oscilloscope"),
         (student, f"/equipment/{scope_id}"), (student, f"/equipment/{kit_id}"), (student, "/bookings"),
         (student, "/tokens"), (tech, "/tech")]
broken = [path for client, path in pages if client.request("GET", path)[0] != 200]
check(not broken, f"UI  all {len(pages)} web pages render" + (f" (broken: {', '.join(broken)})" if broken else ""))
status, _, _ = student.request("GET", "/tech")
check(status == 403, "T6  student cannot open the technician dashboard (403)")

# ----------------------------------------------------------------------------- summary
failed = [label for ok, label in results if not ok]
print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
sys.exit(1 if failed else 0)
