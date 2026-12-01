"""SQLite data layer shared by the API and voice worker."""

from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator


ROOT = Path(__file__).resolve().parents[1]
IST = timezone(timedelta(hours=5, minutes=30))


def database_path() -> Path:
    value = os.getenv("DATABASE_PATH", "./data/voice_agent.db")
    path = Path(value)
    return path if path.is_absolute() else ROOT / path


@contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    path = database_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    db.execute("PRAGMA busy_timeout = 10000")
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


SAMPLE_PROPERTIES = [
    ("Coastal Haven Apartment", "Manipal", 7800000, 2, 1180, "Apartment", "Bright corner apartment near Manipal University with covered parking and a balcony."),
    ("Riverstone Residence", "Brahmavar", 6200000, 2, 1050, "Apartment", "Quiet two-bedroom home close to schools and everyday amenities."),
    ("Palm Grove Villa", "Malpe", 14500000, 3, 2100, "Villa", "Detached villa with a courtyard, home office and easy access to Malpe beach."),
    ("Heritage Courtyard", "Udupi City", 11200000, 3, 1720, "House", "Family home with an open courtyard and walkable access to the city centre."),
    ("Bluewater Studio", "Kaup", 3900000, 1, 620, "Apartment", "Compact studio suited to a first home or weekend stay."),
    ("Garden View Apartment", "Udupi City", 8400000, 2, 1260, "Apartment", "Modern apartment with lift, security and a garden-facing living room."),
    ("Serene Meadows", "Manipal", 9800000, 3, 1530, "Apartment", "Spacious three-bedroom apartment with a dedicated study nook."),
    ("Seabreeze Cottage", "Malpe", 12900000, 2, 1480, "House", "Airy coastal cottage with private outdoor space and parking."),
]


def init_db() -> None:
    with connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS properties (
                id INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                area TEXT NOT NULL,
                city TEXT NOT NULL DEFAULT 'Udupi',
                price_inr INTEGER NOT NULL CHECK(price_inr > 0),
                bedrooms INTEGER NOT NULL CHECK(bedrooms > 0),
                area_sqft INTEGER NOT NULL CHECK(area_sqft > 0),
                property_type TEXT NOT NULL,
                description TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS slots (
                id INTEGER PRIMARY KEY,
                property_id INTEGER NOT NULL REFERENCES properties(id),
                starts_at TEXT NOT NULL,
                UNIQUE(property_id, starts_at)
            );
            CREATE TABLE IF NOT EXISTS bookings (
                id INTEGER PRIMARY KEY,
                property_id INTEGER NOT NULL REFERENCES properties(id),
                slot_id INTEGER NOT NULL UNIQUE REFERENCES slots(id),
                customer_name TEXT NOT NULL,
                phone TEXT NOT NULL,
                created_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS calls (
                id INTEGER PRIMARY KEY,
                room_name TEXT NOT NULL UNIQUE,
                channel TEXT NOT NULL,
                status TEXT NOT NULL,
                outcome TEXT NOT NULL DEFAULT 'in_progress',
                language TEXT,
                started_at TEXT NOT NULL,
                ended_at TEXT,
                transcript TEXT NOT NULL DEFAULT '[]',
                usage_json TEXT NOT NULL DEFAULT '{}',
                avg_latency_ms INTEGER,
                estimated_cost_usd REAL,
                callback_name TEXT,
                callback_phone TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_slots_property ON slots(property_id, starts_at);
            CREATE INDEX IF NOT EXISTS idx_calls_started ON calls(started_at DESC);
            """
        )
        # Keep databases from earlier local builds usable as the demo evolves.
        call_columns = {row["name"] for row in db.execute("PRAGMA table_info(calls)")}
        for column in ("callback_name", "callback_phone"):
            if column not in call_columns:
                db.execute(f"ALTER TABLE calls ADD COLUMN {column} TEXT")
        if db.execute("SELECT COUNT(*) FROM properties").fetchone()[0] == 0:
            db.executemany(
                "INSERT INTO properties (title, area, price_inr, bedrooms, area_sqft, property_type, description) VALUES (?, ?, ?, ?, ?, ?, ?)",
                SAMPLE_PROPERTIES,
            )
        # Keep a moving two-week window of viewing slots. Existing bookings remain intact.
        now = datetime.now(IST)
        first_day = now.date() + timedelta(days=1)
        property_ids = [r[0] for r in db.execute("SELECT id FROM properties")]
        slots = []
        for day_offset in range(14):
            day = first_day + timedelta(days=day_offset)
            if day.weekday() == 6:
                continue
            for property_id in property_ids:
                for hour in (11, 16):
                    slots.append((property_id, datetime(day.year, day.month, day.day, hour, tzinfo=IST).isoformat()))
        db.executemany("INSERT OR IGNORE INTO slots(property_id, starts_at) VALUES (?, ?)", slots)


def rows(cursor: sqlite3.Cursor) -> list[dict[str, Any]]:
    return [dict(row) for row in cursor.fetchall()]


def search_properties(area: str | None = None, max_price_inr: int | None = None, bedrooms: int | None = None, property_type: str | None = None) -> list[dict[str, Any]]:
    clauses = []
    args: list[Any] = []
    if area:
        clauses.append("area LIKE ?")
        args.append(f"%{area.strip()}%")
    if max_price_inr is not None:
        clauses.append("price_inr <= ?")
        args.append(max_price_inr)
    if bedrooms is not None:
        clauses.append("bedrooms >= ?")
        args.append(bedrooms)
    if property_type:
        clauses.append("property_type = ?")
        args.append(property_type)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    with connect() as db:
        return rows(db.execute(f"SELECT * FROM properties {where} ORDER BY price_inr LIMIT 50", args))


def get_property(property_id: int) -> dict[str, Any] | None:
    with connect() as db:
        row = db.execute("SELECT * FROM properties WHERE id = ?", (property_id,)).fetchone()
        return dict(row) if row else None


def available_slots(property_id: int) -> list[dict[str, Any]]:
    with connect() as db:
        return rows(db.execute(
            """SELECT s.id, s.property_id, s.starts_at FROM slots s
               LEFT JOIN bookings b ON b.slot_id = s.id
               WHERE s.property_id = ? AND b.id IS NULL AND s.starts_at > ?
               ORDER BY s.starts_at LIMIT 30""",
            (property_id, datetime.now(IST).isoformat()),
        ))


class BookingError(ValueError):
    pass


def create_booking(property_id: int, slot_id: int, customer_name: str, phone: str) -> dict[str, Any]:
    name = customer_name.strip()
    number = phone.strip()
    if len(name) < 2 or len(number) < 7:
        raise BookingError("A name and valid callback number are required.")
    with connect() as db:
        try:
            db.execute("BEGIN IMMEDIATE")
            slot = db.execute("SELECT * FROM slots WHERE id = ? AND property_id = ?", (slot_id, property_id)).fetchone()
            if not slot:
                raise BookingError("That viewing slot does not belong to this property.")
            if slot["starts_at"] <= datetime.now(IST).isoformat():
                raise BookingError("That viewing slot has passed.")
            cursor = db.execute(
                "INSERT INTO bookings(property_id, slot_id, customer_name, phone, created_at) VALUES (?, ?, ?, ?, ?)",
                (property_id, slot_id, name, number, datetime.now(IST).isoformat()),
            )
            db.commit()
            return {"id": cursor.lastrowid, "property_id": property_id, "slot_id": slot_id, "starts_at": slot["starts_at"], "customer_name": name, "phone": number}
        except sqlite3.IntegrityError as exc:
            raise BookingError("That viewing slot is already booked.") from exc


def list_bookings() -> list[dict[str, Any]]:
    with connect() as db:
        return rows(db.execute(
            """SELECT b.*, s.starts_at, p.title AS property_title, p.area
               FROM bookings b JOIN slots s ON s.id=b.slot_id
               JOIN properties p ON p.id=b.property_id ORDER BY s.starts_at"""
        ))


def begin_call(room_name: str, channel: str) -> None:
    with connect() as db:
        db.execute(
            "INSERT OR IGNORE INTO calls(room_name, channel, status, started_at) VALUES (?, ?, 'active', ?)",
            (room_name, channel, datetime.now(IST).isoformat()),
        )


def set_call_outcome(room_name: str, outcome: str) -> None:
    with connect() as db:
        db.execute("UPDATE calls SET outcome = ? WHERE room_name = ?", (outcome, room_name))


def record_callback(room_name: str, customer_name: str, phone: str) -> None:
    name, number = customer_name.strip(), phone.strip()
    if len(name) < 2 or len(number) < 7:
        raise ValueError("A caller name and valid callback number are required.")
    with connect() as db:
        db.execute(
            "UPDATE calls SET outcome='callback_requested', callback_name=?, callback_phone=? WHERE room_name=?",
            (name, number, room_name),
        )


def finish_call(room_name: str, transcript: list[dict[str, Any]], usage: dict[str, Any], avg_latency_ms: int | None = None, estimated_cost_usd: float | None = None) -> None:
    with connect() as db:
        db.execute(
            """UPDATE calls SET status='completed', ended_at=?, transcript=?, usage_json=?, avg_latency_ms=?, estimated_cost_usd=?,
               outcome=CASE WHEN outcome='in_progress' THEN 'answered' ELSE outcome END
               WHERE room_name=?""",
            (datetime.now(IST).isoformat(), json.dumps(transcript, ensure_ascii=False), json.dumps(usage, ensure_ascii=False), avg_latency_ms, estimated_cost_usd, room_name),
        )


def list_calls() -> list[dict[str, Any]]:
    with connect() as db:
        result = rows(db.execute("SELECT * FROM calls ORDER BY started_at DESC LIMIT 100"))
    for call in result:
        call["transcript"] = json.loads(call["transcript"])
        call["usage"] = json.loads(call.pop("usage_json"))
    return result


def dashboard_stats() -> dict[str, Any]:
    with connect() as db:
        return {
            "properties": db.execute("SELECT COUNT(*) FROM properties").fetchone()[0],
            "available_slots": db.execute("SELECT COUNT(*) FROM slots s LEFT JOIN bookings b ON b.slot_id=s.id WHERE b.id IS NULL AND s.starts_at > ?", (datetime.now(IST).isoformat(),)).fetchone()[0],
            "bookings": db.execute("SELECT COUNT(*) FROM bookings").fetchone()[0],
            "calls": db.execute("SELECT COUNT(*) FROM calls").fetchone()[0],
            "handoffs": db.execute("SELECT COUNT(*) FROM calls WHERE outcome='transferred'").fetchone()[0],
            "avg_latency_ms": db.execute("SELECT ROUND(AVG(avg_latency_ms)) FROM calls WHERE avg_latency_ms IS NOT NULL").fetchone()[0],
            "estimated_cost_usd": db.execute("SELECT ROUND(SUM(estimated_cost_usd), 4) FROM calls WHERE estimated_cost_usd IS NOT NULL").fetchone()[0],
        }


# A deployed API and a deployed voice worker need one durable database.
# Keep SQLite for the local demo; DATABASE_URL selects the shared Postgres store.
if os.getenv("DATABASE_URL"):
    from .store_postgres import (
        available_slots,
        begin_call,
        create_booking,
        dashboard_stats,
        finish_call,
        get_property,
        init_db,
        list_bookings,
        list_calls,
        record_callback,
        search_properties,
        set_call_outcome,
    )
