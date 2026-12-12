"""CSV import (used for seed data and the admin upload)."""

import csv
import io
import re
from datetime import date, datetime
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


def _opt(v):
    return (v or "").strip()


def _time(v):
    v = (v or "").strip()
    if not v:
        return ""
    h, _, m = v.partition(":")
    if not (h.isdigit() and m.isdigit() and int(h) < 24 and int(m) < 60):
        raise ValueError(f"time must be HH:MM, got {v!r}")
    return f"{int(h):02d}:{int(m):02d}"


def _bool(v):
    v = (v or "").strip().lower()
    if v in ("", "1", "y", "yes", "true", "eligible"):
        return True
    if v in ("0", "n", "no", "false", "not eligible", "detained"):
        return False
    raise ValueError(f"eligible must be yes or no, got {v!r}")


# table -> (model, {required column: parser}, key columns used to update an existing row,
#           {optional column: parser})
TABLES = {
    "students": (
        Student,
        {"reg_no": _upper, "name": _text, "dept": _upper, "year": _int, "shift": _int},
        ("reg_no",),
        {"eligible": _bool},
    ),
    "rooms": (
        Room,
        {"building": _text, "room_no": _text, "capacity": _int},
        ("building", "room_no"),
        {"floor": _opt},
    ),
    "faculty": (
        Faculty,
        {"staff_code": _upper, "name": _text, "dept": _upper},
        ("staff_code",),
        {"designation": _opt, "qualification": _opt},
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
        {"start_time": _time, "end_time": _time},
    ),
}


def import_csv(db: Session, table: str, text: str) -> dict:
    """Insert new rows and update rows that match on the table's key. Commits."""
    model, columns, keys, optional = TABLES[table]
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
            # Optional columns are only touched when the file has them.
            values.update({c: parse(row.get(c)) for c, parse in optional.items() if c in header})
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


# ---------- rows from the smart import (any file type, already mapped to fields) ----------

ROMAN = {"i": 1, "ii": 2, "iii": 3, "iv": 4, "v": 5, "vi": 6}


def _int_loose(v):
    """1, '2nd', 'II', 'Year 3', 'Shift 1', '3.0' -> int."""
    t = _text(v).lower()
    m = re.search(r"\d+", t)
    if m:
        return int(m.group())
    for word in re.findall(r"[a-z]+", t):
        if word in ROMAN:
            return ROMAN[word]
    words = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "one": 1, "two": 2, "three": 3}
    for word, n in words.items():
        if word in t:
            return n
    raise ValueError(f"not a number: {v!r}")


def _date_loose(v):
    t = _text(v)
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%y", "%d/%m/%y", "%d %b %Y", "%d %B %Y", "%d-%b-%Y"):
        try:
            return datetime.strptime(t, fmt).date()
        except ValueError:
            continue
    raise ValueError(f"date not understood: {v!r} (use YYYY-MM-DD or DD-MM-YYYY)")


def _time_loose(v):
    t = (v or "").strip().lower().replace(".", ":")
    if not t:
        return ""
    m = re.match(r"^(\d{1,2})(?::(\d{2}))?\s*(am|pm)?$", t)
    if not m:
        raise ValueError(f"time not understood: {v!r}")
    h, mnt, ap = int(m.group(1)), int(m.group(2) or 0), m.group(3)
    if ap == "pm" and h < 12:
        h += 12
    if ap == "am" and h == 12:
        h = 0
    if h > 23 or mnt > 59:
        raise ValueError(f"time not understood: {v!r}")
    return f"{h:02d}:{mnt:02d}"


def _bool_loose(v):
    t = (v or "").strip().lower()
    if t in ("", "1", "y", "yes", "true", "eligible", "allowed", "ok", "e"):
        return True
    if t in ("0", "n", "no", "false", "not eligible", "detained", "ne", "barred", "not allowed"):
        return False
    raise ValueError(f"eligible must be yes or no, got {v!r}")


LOOSE = {_int: _int_loose, _date: _date_loose, _time: _time_loose, _bool: _bool_loose}


def _name_key(name: str) -> str:
    """'Dr. S.Rukmani' and 'Rukmani S' give the same key."""
    t = re.sub(r"\b(dr|mr|mrs|ms|miss|prof|smt|shri|sri)\b\.?", " ", (name or "").lower())
    return " ".join(sorted(re.findall(r"[a-z]+", t)))


def import_rows(db: Session, table: str, rows: list[dict], *, dry_run: bool = False,
                code_prefix: str = "FAC", match_names: bool = True) -> dict:
    """Validate and save rows of {field: text}. With dry_run nothing is saved; every row gets
    a status (new / update / error) so the admin can check before importing."""
    model, columns, keys, optional = TABLES[table]
    results, inserted, updated = [], 0, 0
    seen = set()
    by_name = {}
    next_no = 0
    if table == "faculty":
        existing = list(db.scalars(select(Faculty)))
        by_name = {_name_key(f.name): f for f in existing}
        prefix = (code_prefix or "FAC").strip().upper()
        nums = [int(m.group(1)) for f in existing if (m := re.match(rf"^{re.escape(prefix)}(\d+)$", f.staff_code))]
        next_no = max(nums, default=0)
    for i, raw in enumerate(rows):
        r = {k: ("" if v is None else str(v)) for k, v in raw.items()}
        try:
            target = None
            if table == "faculty" and not r.get("staff_code", "").strip():
                match = by_name.get(_name_key(r.get("name", ""))) if match_names else None
                if match:
                    r["staff_code"], target = match.staff_code, match
                else:
                    next_no += 1
                    r["staff_code"] = f"{prefix}{next_no:03d}"
            values = {c: LOOSE.get(p, p)(r.get(c)) for c, p in columns.items()}
            values.update({c: LOOSE.get(p, p)(r.get(c)) for c, p in optional.items() if c in r})
            key = tuple(values[k] for k in keys)
            if key in seen:
                raise ValueError("repeats an earlier row in this file")
            seen.add(key)
            obj = target or db.scalar(select(model).filter_by(**{k: values[k] for k in keys}))
            status = "update" if obj else "new"
            if not dry_run:
                if obj:
                    for c, v in values.items():
                        setattr(obj, c, v)
                    updated += 1
                else:
                    db.add(model(**values))
                    inserted += 1
            results.append({"row": i, "status": status, "values": {k: str(v) for k, v in values.items()}})
        except ValueError as e:
            results.append({"row": i, "status": "error", "error": str(e)})
    if not dry_run:
        db.flush()
    return {
        "inserted": inserted,
        "updated": updated,
        "new": sum(1 for x in results if x["status"] == "new"),
        "updates": sum(1 for x in results if x["status"] == "update"),
        "errors": sum(1 for x in results if x["status"] == "error"),
        "results": results,
    }


def seed_if_empty(db: Session) -> None:
    for table in ("students", "rooms", "faculty", "exams"):
        model = TABLES[table][0]
        path = SEED_DIR / f"{table}.csv"
        if path.exists() and not db.scalar(select(func.count()).select_from(model)):
            import_csv(db, table, path.read_text(encoding="utf-8"))
