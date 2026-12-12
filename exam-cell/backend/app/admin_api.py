"""Admin tools: settings and password, activity log, bulk edit/delete, smart import,
Excel export and full backup / restore."""

from __future__ import annotations

import io
import json
from datetime import date, datetime

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import db as dbmod
from . import importer
from .auth import ENV_PASSWORD, check_password, make_token, require_admin, set_password, stored_hash
from .csv_io import TABLES, import_rows
from .models import ActivityLog, Allocation, Exam, Faculty, Invigilation, Room, Setting, Student

router = APIRouter()
admin = [Depends(require_admin)]
get_db = dbmod.get_db

# ---------- settings ----------

PUBLIC_SETTINGS = {
    "college_name": "SSS Jain College",
    "exam_cell_name": "Exam Cell",
    "tagline": "Exam room allocation & faculty duty system",
    "contact": "",
    "slip_note": "Bring this slip and your college ID card. Be seated 15 minutes before the exam starts.",
}
PRIVATE_SETTINGS = {"admin_name": "Administrator", "admin_email": "", "faculty_code_prefix": "FAC"}


def get_settings(db: Session, keys: dict) -> dict:
    stored = {s.key: s.value for s in db.scalars(select(Setting).where(Setting.key.in_(list(keys))))}
    return {k: stored.get(k, default) for k, default in keys.items()}


def log_action(db: Session, action: str, detail: str = "") -> None:
    db.add(ActivityLog(action=action, detail=detail[:2000]))


class SettingsIn(BaseModel):
    college_name: str = Field(min_length=1, max_length=120)
    exam_cell_name: str = Field(default="Exam Cell", max_length=80)
    tagline: str = Field(default="", max_length=160)
    contact: str = Field(default="", max_length=200)
    slip_note: str = Field(default="", max_length=400)
    admin_name: str = Field(default="", max_length=80)
    admin_email: str = Field(default="", max_length=120)
    faculty_code_prefix: str = Field(default="FAC", pattern=r"^[A-Za-z]{1,6}$")


class PasswordIn(BaseModel):
    current: str
    new: str = Field(min_length=8, max_length=128)


@router.get("/api/settings/public")
def public_settings(db: Session = Depends(get_db)):
    return get_settings(db, PUBLIC_SETTINGS)


@router.get("/api/settings", dependencies=admin)
def all_settings(db: Session = Depends(get_db)):
    return {
        **get_settings(db, PUBLIC_SETTINGS),
        **get_settings(db, PRIVATE_SETTINGS),
        "password_source": "custom" if stored_hash(db) else ("default" if ENV_PASSWORD == "admin" else "environment"),
        "ocr_available": importer.ocr_available(),
    }


@router.put("/api/settings", dependencies=admin)
def save_settings(body: SettingsIn, db: Session = Depends(get_db)):
    data = body.model_dump()
    data["faculty_code_prefix"] = data["faculty_code_prefix"].upper()
    for k, v in data.items():
        s = db.get(Setting, k)
        if s:
            s.value = v.strip()
        else:
            db.add(Setting(key=k, value=v.strip()))
    log_action(db, "Settings saved", ", ".join(sorted(data)))
    db.commit()
    return all_settings(db)


@router.post("/api/settings/password", dependencies=admin)
def change_password(body: PasswordIn, db: Session = Depends(get_db)):
    if not check_password(db, body.current):
        raise HTTPException(400, "The current password is wrong.")
    if body.new == body.current:
        raise HTTPException(400, "The new password must be different.")
    set_password(db, body.new)
    log_action(db, "Password changed", "Other sessions were signed out.")
    db.commit()
    return {"token": make_token(db)}


@router.get("/api/activity", dependencies=admin)
def activity(limit: int = 200, db: Session = Depends(get_db)):
    rows = db.scalars(select(ActivityLog).order_by(ActivityLog.id.desc()).limit(min(max(limit, 1), 1000)))
    return [{"id": a.id, "at": a.at, "action": a.action, "detail": a.detail} for a in rows]


# ---------- bulk edit / delete ----------

MODELS = {"students": Student, "rooms": Room, "faculty": Faculty, "exams": Exam}
BULK_FIELDS = {
    "students": {"dept": str, "year": int, "shift": int, "eligible": bool},
    "rooms": {"building": str, "floor": str, "capacity": int},
    "faculty": {"dept": str, "designation": str, "qualification": str},
    "exams": {"exam_date": date, "shift": int, "start_time": str, "end_time": str},
}


class IdsIn(BaseModel):
    ids: list[int] = Field(min_length=1, max_length=20000)


class BulkUpdateIn(IdsIn):
    values: dict


def _model(table: str):
    if table not in MODELS:
        raise HTTPException(404, "Unknown table")
    return MODELS[table]


@router.post("/api/{table}/bulk-delete", dependencies=admin)
def bulk_delete(table: str, body: IdsIn, db: Session = Depends(get_db)):
    model = _model(table)
    ids = list(set(body.ids))
    # Children first, so SQLite without cascading deletes behaves like PostgreSQL.
    if model is Student:
        db.execute(delete(Allocation).where(Allocation.student_id.in_(ids)))
    elif model is Room:
        db.execute(delete(Allocation).where(Allocation.room_id.in_(ids)))
        db.execute(delete(Invigilation).where(Invigilation.room_id.in_(ids)))
    elif model is Faculty:
        db.execute(delete(Invigilation).where(Invigilation.faculty_id.in_(ids)))
    elif model is Exam:
        db.execute(delete(Allocation).where(Allocation.exam_id.in_(ids)))
    n = db.execute(delete(model).where(model.id.in_(ids))).rowcount
    log_action(db, f"Deleted {table}", f"{n} record(s)")
    db.commit()
    return {"deleted": n}


@router.post("/api/{table}/bulk-update", dependencies=admin)
def bulk_update(table: str, body: BulkUpdateIn, db: Session = Depends(get_db)):
    model = _model(table)
    allowed = BULK_FIELDS[table]
    values = {}
    for k, v in body.values.items():
        if k not in allowed:
            raise HTTPException(400, f"{k} cannot be changed in bulk")
        kind = allowed[k]
        try:
            if kind is int:
                v = int(v)
                if v < 1:
                    raise ValueError
            elif kind is bool:
                v = v if isinstance(v, bool) else str(v).lower() in ("1", "true", "yes")
            elif kind is date:
                v = date.fromisoformat(str(v))
            else:
                v = str(v).strip()
                if k == "dept":
                    v = v.upper()
                    if not v:
                        raise ValueError
        except ValueError:
            raise HTTPException(400, f"Bad value for {k}")
        values[k] = v
    if not values:
        raise HTTPException(400, "Nothing to change")
    objs = list(db.scalars(select(model).where(model.id.in_(body.ids))))
    if model is Room and "capacity" in values:
        used = dict(
            db.execute(
                select(Allocation.room_id, func.max(Allocation.seat_no))
                .where(Allocation.room_id.in_(body.ids))
                .group_by(Allocation.room_id)
            ).all()
        )
        too_small = [f"{r.building} {r.room_no}" for r in objs if used.get(r.id, 0) > values["capacity"]]
        if too_small:
            raise HTTPException(400, f"Seats above {values['capacity']} are in use in: {', '.join(too_small[:8])}")
    if model is Exam and ({"exam_date", "shift"} & values.keys()):
        if db.scalar(select(func.count()).select_from(Allocation).where(Allocation.exam_id.in_(body.ids))):
            raise HTTPException(400, "Some of these exams are allocated. Clear their slots first.")
    for o in objs:
        for k, v in values.items():
            setattr(o, k, v)
    log_action(db, f"Bulk edit {table}", f"{len(objs)} record(s): " + ", ".join(f"{k}={v}" for k, v in values.items()))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "That change would create duplicates.")
    return {"updated": len(objs)}


# ---------- smart import ----------

MAX_UPLOAD = 25 * 1024 * 1024


@router.get("/api/import/schema", dependencies=admin)
def import_schema():
    return {"fields": importer.FIELDS, "ocr_available": importer.ocr_available()}


@router.post("/api/import/{table}/preview", dependencies=admin)
def import_preview(table: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    # A plain (non-async) endpoint: OCR runs in a worker thread and the site stays responsive.
    if table not in importer.FIELDS:
        raise HTTPException(404, "Unknown table")
    data = file.file.read()
    if len(data) > MAX_UPLOAD:
        raise HTTPException(400, "The file is larger than 25 MB.")
    if not data:
        raise HTTPException(400, "The file is empty.")
    try:
        records, method = importer.read_records(data, file.filename or "", table)
    except importer.ImportProblem as e:
        raise HTTPException(400, str(e))
    except Exception as e:  # damaged or unusual files
        raise HTTPException(400, f"Could not read this file ({type(e).__name__}). Try saving it again as PDF, Excel or CSV.")
    known = sorted(
        {d for (d,) in db.execute(select(Student.dept).distinct())}
        | {d for (d,) in db.execute(select(Faculty.dept).distinct())}
        | {d for (d,) in db.execute(select(Exam.dept).distinct())}
    )
    result = importer.analyze(records, table, known)
    if not result["rows"]:
        raise HTTPException(400, "No table rows were found in this file.")
    result.update({"method": method, "filename": file.filename, "known_depts": known})
    return result


class CommitIn(BaseModel):
    rows: list[dict] = Field(max_length=20000)
    dry_run: bool = True
    code_prefix: str = ""
    match_names: bool = True
    filename: str = ""


@router.post("/api/import/{table}/commit", dependencies=admin)
def import_commit(table: str, body: CommitIn, db: Session = Depends(get_db)):
    if table not in TABLES:
        raise HTTPException(404, "Unknown table")
    prefix = body.code_prefix or get_settings(db, PRIVATE_SETTINGS)["faculty_code_prefix"]
    try:
        out = import_rows(db, table, body.rows, dry_run=body.dry_run, code_prefix=prefix, match_names=body.match_names)
        if body.dry_run:
            db.rollback()
        else:
            log_action(
                db, f"Imported {table}",
                f"{out['inserted']} new, {out['updated']} updated, {out['errors']} skipped"
                + (f" from {body.filename}" if body.filename else ""),
            )
            db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Some rows clash with existing records (duplicate keys). Check the preview.")
    return out


# ---------- Excel ----------


def xlsx_response(headers: list[str], rows: list[list], filename: str, sheet: str = "Sheet1"):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    ws = wb.active
    ws.title = sheet[:31] or "Sheet1"
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="13294B")
        c.alignment = Alignment(vertical="center")
    for r in rows:
        ws.append(["" if v is None else v for v in r])
    for i, h in enumerate(headers, start=1):
        width = max([len(str(h))] + [len(str(r[i - 1])) for r in rows[:500] if i - 1 < len(r)])
        ws.column_dimensions[get_column_letter(i)].width = min(max(10, width + 2), 60)
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    safe = "".join(ch for ch in filename if ch.isalnum() or ch in "._- ") or "export.xlsx"
    if not safe.endswith(".xlsx"):
        safe += ".xlsx"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{safe}"'},
    )


class XlsxIn(BaseModel):
    headers: list[str] = Field(min_length=1, max_length=100)
    rows: list[list] = Field(max_length=50000)
    filename: str = "export.xlsx"


@router.post("/api/export/xlsx", dependencies=admin)
def export_xlsx(body: XlsxIn):
    return xlsx_response(body.headers, body.rows, body.filename)


@router.get("/api/import/template/{table}", dependencies=admin)
def import_template(table: str):
    if table not in importer.FIELDS:
        raise HTTPException(404, "Unknown table")
    fields = importer.FIELDS[table]
    examples = {
        "students": ["26BCA001", "Asha R", "BCA", "1", "1", "yes"],
        "rooms": ["Main Block", "101", "30", "Ground floor"],
        "faculty": ["FAC001", "Dr. K. Priya", "BCOM", "Assistant Professor", "M.Com., Ph.D."],
        "exams": ["BCA101", "Programming in C", "BCA", "1", "2026-12-15", "1", "09:30", "12:30"],
    }[table]
    return xlsx_response([f["name"] for f in fields], [examples], f"{table}_template.xlsx", table)


# ---------- backup / restore ----------

BACKUP_ORDER = [
    ("students", Student), ("rooms", Room), ("faculty", Faculty), ("exams", Exam),
    ("allocations", Allocation), ("invigilations", Invigilation), ("settings", Setting),
]


def _plain(v):
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v


@router.get("/api/backup", dependencies=admin)
def backup(db: Session = Depends(get_db)):
    out = {"app": "exam-cell", "version": 1, "created": datetime.now().isoformat(timespec="seconds"), "tables": {}}
    for name, model in BACKUP_ORDER:
        cols = [c.name for c in model.__table__.columns]
        out["tables"][name] = [{c: _plain(getattr(o, c)) for c in cols} for o in db.scalars(select(model))]
    log_action(db, "Backup downloaded", "")
    db.commit()
    stamp = datetime.now().strftime("%Y-%m-%d_%H%M")
    return StreamingResponse(
        iter([json.dumps(out, ensure_ascii=False, indent=1)]),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="examcell_backup_{stamp}.json"'},
    )


@router.post("/api/restore", dependencies=admin)
async def restore(file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Replace all data with a backup file. Everything is checked before anything changes."""
    try:
        data = json.loads((await file.read()).decode("utf-8"))
        tables = data["tables"]
        assert data.get("app") == "exam-cell"
    except Exception:
        raise HTTPException(400, "This is not an exam cell backup file.")
    for name, model in reversed(BACKUP_ORDER):
        db.execute(delete(model))
    counts = {}
    for name, model in BACKUP_ORDER:
        cols = {c.name: c for c in model.__table__.columns}
        rows = tables.get(name, [])
        for r in rows:
            vals = {}
            for k, v in r.items():
                if k not in cols:
                    continue
                pytype = getattr(cols[k].type, "python_type", None)
                if v is not None and pytype is date:
                    v = date.fromisoformat(v)
                elif v is not None and pytype is datetime:
                    v = datetime.fromisoformat(v)
                vals[k] = v
            db.add(model(**vals))
        counts[name] = len(rows)
        db.flush()
    log_action(db, "Backup restored", ", ".join(f"{k}: {v}" for k, v in counts.items()))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(400, "The backup has conflicting records and was not restored.")
    _reset_sequences(db)
    return {"restored": counts}


def _reset_sequences(db: Session):
    """After inserting rows with their ids, PostgreSQL's id counters must move past them."""
    if db.bind.dialect.name != "postgresql":
        return
    from sqlalchemy import text

    for _name, model in BACKUP_ORDER:
        if "id" not in model.__table__.columns:
            continue
        t = model.__tablename__
        db.execute(text(f"SELECT setval(pg_get_serial_sequence('{t}', 'id'), COALESCE((SELECT MAX(id) FROM {t}), 0) + 1, false)"))
    db.commit()
