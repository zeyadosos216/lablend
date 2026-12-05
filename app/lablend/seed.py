"""Synthetic demo data (no real people or personal data).

Runs at startup only when SEED_DEMO_DATA=true and the database has no users.
All demo accounts share the password from the DEMO_PASSWORD variable.
"""

import logging
from datetime import datetime, timedelta

from sqlalchemy import func, select

from .config import settings
from .db import SessionLocal
from .models import Booking, Equipment, User
from .security import hash_password

log = logging.getLogger("lablend.seed")

USERS = [
    ("nour@lablend.test", "Nour Adel", "student"),
    ("omar@lablend.test", "Omar Khaled", "student"),
    ("tech@lablend.test", "Karim Said", "technician"),
]

# (name, category, description, location, high_value)
EQUIPMENT = [
    ("Rigol DS1054Z Oscilloscope #1", "oscilloscope", "4-channel, 50 MHz digital oscilloscope", "Electronics Lab B-201", True),
    ("Rigol DS1054Z Oscilloscope #2", "oscilloscope", "4-channel, 50 MHz digital oscilloscope", "Electronics Lab B-201", True),
    ("Tektronix TBS1052B Oscilloscope", "oscilloscope", "2-channel, 50 MHz digital oscilloscope", "Electronics Lab B-202", True),
    ("Function Generator 20 MHz", "signal generator", "Sine/square/triangle, 20 MHz", "Electronics Lab B-201", True),
    ("Arduino Uno Starter Kit #1", "microcontroller", "Arduino Uno R3 with breadboard, sensors and jumper wires", "Embedded Lab C-105", False),
    ("Arduino Uno Starter Kit #2", "microcontroller", "Arduino Uno R3 with breadboard, sensors and jumper wires", "Embedded Lab C-105", False),
    ("Arduino Uno Starter Kit #3", "microcontroller", "Arduino Uno R3 with breadboard, sensors and jumper wires", "Embedded Lab C-105", False),
    ("Raspberry Pi 4 Kit", "microcontroller", "Raspberry Pi 4 (4 GB) with power supply and microSD card", "Embedded Lab C-105", False),
    ("Digital Multimeter #1", "multimeter", "Handheld true-RMS digital multimeter", "Electronics Lab B-201", False),
    ("Digital Multimeter #2", "multimeter", "Handheld true-RMS digital multimeter", "Electronics Lab B-201", False),
    ("Soldering Station", "soldering", "Temperature-controlled soldering station with fume extractor", "Workshop A-010", False),
    ("DC Power Supply 30V/5A", "power supply", "Adjustable bench power supply", "Electronics Lab B-202", False),
]


def seed_demo_data() -> None:
    if not settings.demo_password:
        log.warning("SEED_DEMO_DATA is true but DEMO_PASSWORD is empty; skipping demo data")
        return
    with SessionLocal() as db:
        if db.scalar(select(func.count()).select_from(User)):
            return  # already seeded

        users = {}
        for email, name, role in USERS:
            users[email] = User(email=email, full_name=name, role=role, password_hash=hash_password(settings.demo_password))
            db.add(users[email])

        items = []
        for name, category, description, location, high_value in EQUIPMENT:
            item = Equipment(name=name, category=category, description=description, location=location,
                             high_value=high_value, status="available")
            items.append(item)
            db.add(item)
        db.flush()

        # One existing booking tomorrow 10:00-12:00, so availability checks show a real conflict.
        tomorrow = datetime.now(settings.timezone).replace(hour=10, minute=0, second=0, microsecond=0) + timedelta(days=1)
        db.add(Booking(user_id=users["omar@lablend.test"].id, equipment_id=items[0].id,
                       start_at=tomorrow, end_at=tomorrow + timedelta(hours=2),
                       status="approved", purpose="Signals lab assignment"))
        db.commit()
        log.info("Seeded %s demo users and %s equipment items", len(USERS), len(EQUIPMENT))
