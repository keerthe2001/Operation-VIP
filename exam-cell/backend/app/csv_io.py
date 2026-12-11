"""CSV import (used for seed data and the admin upload)."""

import csv
import io
from datetime import date
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .models import Exam, Faculty, Room, Student

SEED_DIR = Path(__file__).resolve().parent.parent / "seed"


def _text(v):
    v = (v or "").strip()
    if not v:
        raise ValueError("empty value")
    return v


def _upper(v):
    return _text(v).upper()


def _int(v):
    return int(_text(v))


def _date(v):
    return date.fromisoformat(_text(v))


# table -> (model, {column: parser}, key columns used to update an existing row)
TABLES = {
    "students": (
        Student,
        {"reg_no": _upper, "name": _text, "dept": _upper, "year": _int, "shift": _int},
        ("reg_no",),
    ),
    "rooms": (
        Room,
        {"building": _text, "room_no": _text, "capacity": _int},
        ("building", "room_no"),
    ),
    "faculty": (
        Faculty,
        {"staff_code": _upper, "name": _text, "dept": _upper},
        ("staff_code",),
    ),
    "exams": (
        Exam,
        {
            "subject_code": _upper,
            "subject_name": _text,
            "dept": _upper,
            "year": _int,
            "exam_date": _date,
            "shift": _int,
        },
        ("subject_code", "exam_date", "shift"),
    ),
}


def import_csv(db: Session, table: str, text: str) -> dict:
    """Insert new rows and update rows that match on the table's key. Commits."""
    model, columns, keys = TABLES[table]
    reader = csv.DictReader(io.StringIO(text.lstrip("﻿")))
    if reader.fieldnames is None:
        return {"inserted": 0, "updated": 0, "errors": ["The file is empty."]}
    header = {h.strip().lower() for h in reader.fieldnames if h}
    missing = [c for c in columns if c not in header]
    if missing:
        return {"inserted": 0, "updated": 0, "errors": [f"Missing columns: {', '.join(missing)}"]}

    inserted = updated = 0
    errors = []
    for line_no, raw in enumerate(reader, start=2):
        row = {(k or "").strip().lower(): v for k, v in raw.items()}
        if not any((v or "").strip() for v in row.values() if isinstance(v, str)):
            continue
        try:
            values = {c: parse(row.get(c)) for c, parse in columns.items()}
        except ValueError as e:
            errors.append(f"Line {line_no}: {e}")
            continue
        existing = db.scalar(select(model).filter_by(**{k: values[k] for k in keys}))
        if existing:
            for c, v in values.items():
                setattr(existing, c, v)
            updated += 1
        else:
            db.add(model(**values))
            inserted += 1
        db.flush()
    db.commit()
    return {"inserted": inserted, "updated": updated, "errors": errors}


def seed_if_empty(db: Session) -> None:
    for table in ("students", "rooms", "faculty", "exams"):
        model = TABLES[table][0]
        path = SEED_DIR / f"{table}.csv"
        if path.exists() and not db.scalar(select(func.count()).select_from(model)):
            import_csv(db, table, path.read_text(encoding="utf-8"))
