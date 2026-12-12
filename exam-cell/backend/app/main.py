import csv
import io
import os
from collections import Counter, defaultdict
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import db as dbmod
from .allocation import AllocationError, dept_sort_key, plan_slot
from .admin_api import log_action, router as admin_router
from .auth import check_password, make_token, require_admin
from .csv_io import TABLES, import_csv, seed_if_empty
from .models import Allocation, Exam, Faculty, Invigilation, Room, Student


@asynccontextmanager
async def lifespan(_app):
    dbmod.Base.metadata.create_all(dbmod.engine)
    dbmod.add_missing_columns(dbmod.engine)
    if os.environ.get("SEED", "1") != "0":
        with dbmod.SessionLocal() as s:
            seed_if_empty(s)
    yield


app = FastAPI(title="Exam Cell", lifespan=lifespan)
app.include_router(admin_router)
get_db = dbmod.get_db
admin = [Depends(require_admin)]


# ---------- schemas ----------


class Clean(BaseModel):
    @field_validator("*", mode="before")
    @classmethod
    def strip(cls, v):
        return v.strip() if isinstance(v, str) else v


TIME = r"^$|^([01]\d|2[0-3]):[0-5]\d$"


class LoginIn(BaseModel):
    password: str


class StudentIn(Clean):
    reg_no: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=100)
    dept: str = Field(min_length=1, max_length=20)
    year: int = Field(ge=1, le=10)
    shift: int = Field(ge=1, le=10)
    eligible: bool = True


class RoomIn(Clean):
    building: str = Field(min_length=1, max_length=60)
    room_no: str = Field(min_length=1, max_length=20)
    capacity: int = Field(ge=1, le=1000)
    floor: str = Field(default="", max_length=30)


class FacultyIn(Clean):
    staff_code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=100)
    dept: str = Field(min_length=1, max_length=20)
    designation: str = Field(default="", max_length=100)
    qualification: str = Field(default="", max_length=150)


class ExamIn(Clean):
    subject_code: str = Field(min_length=1, max_length=30)
    subject_name: str = Field(min_length=1, max_length=150)
    dept: str = Field(min_length=1, max_length=20)
    year: int = Field(ge=1, le=10)
    exam_date: date
    shift: int = Field(ge=1, le=10)
    start_time: str = Field(default="", pattern=TIME)
    end_time: str = Field(default="", pattern=TIME)


class AllocateIn(BaseModel):
    date: date
    shift: int
    depts: list[str]


class SeatMoveIn(BaseModel):
    room_id: int
    seat_no: int = Field(ge=1)


class InvigilatorIn(BaseModel):
    date: date
    shift: int
    room_id: int
    faculty_id: int | None = None


def row(obj, *cols):
    return {c: getattr(obj, c) for c in ("id", *cols)}


STUDENT_COLS = ("reg_no", "name", "dept", "year", "shift", "eligible")
ROOM_COLS = ("building", "room_no", "floor", "capacity")
FACULTY_COLS = ("staff_code", "name", "dept", "designation", "qualification")
EXAM_COLS = ("subject_code", "subject_name", "dept", "year", "exam_date", "shift", "start_time", "end_time")
UPPER = ("reg_no", "staff_code", "subject_code", "dept")


def _data(body: BaseModel) -> dict:
    data = body.model_dump()
    for k in UPPER:
        if k in data:
            data[k] = data[k].upper()
    return data


# ---------- auth ----------


@app.post("/api/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    if not check_password(db, body.password):
        log_action(db, "Failed login", "")
        db.commit()
        raise HTTPException(401, "Wrong password")
    log_action(db, "Admin login", "")
    db.commit()
    return {"token": make_token(db)}


# ---------- CRUD ----------


def _commit(db: Session, what: str):
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, f"That {what} already exists")


def _label(obj) -> str:
    for attr in ("reg_no", "staff_code", "subject_code"):
        if hasattr(obj, attr):
            return f"{getattr(obj, attr)} {getattr(obj, 'name', '') or getattr(obj, 'subject_name', '')}".strip()
    return f"{getattr(obj, 'building', '')} {getattr(obj, 'room_no', '')}".strip()


def _create(db: Session, obj, what: str):
    db.add(obj)
    log_action(db, f"Added {obj.__tablename__.rstrip('s')}", _label(obj))
    _commit(db, what)
    return obj


def _update(db: Session, model, id_: int, data: dict, what: str):
    obj = db.get(model, id_)
    if not obj:
        raise HTTPException(404, "Not found")
    for k, v in data.items():
        setattr(obj, k, v)
    log_action(db, f"Edited {obj.__tablename__.rstrip('s')}", _label(obj))
    _commit(db, what)
    return obj


def _delete(db: Session, model, id_: int):
    obj = db.get(model, id_)
    if not obj:
        raise HTTPException(404, "Not found")
    log_action(db, f"Deleted {obj.__tablename__.rstrip('s')}", _label(obj))
    db.delete(obj)
    db.commit()
    return {"ok": True}


@app.get("/api/students", dependencies=admin)
def list_students(q: str = "", db: Session = Depends(get_db)):
    stmt = select(Student).order_by(Student.reg_no)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(Student.reg_no.ilike(like), Student.name.ilike(like), Student.dept.ilike(like))
        )
    return [row(s, *STUDENT_COLS) for s in db.scalars(stmt)]


@app.post("/api/students", dependencies=admin)
def add_student(body: StudentIn, db: Session = Depends(get_db)):
    return row(_create(db, Student(**_data(body)), "register number"), *STUDENT_COLS)


@app.put("/api/students/{id_}", dependencies=admin)
def edit_student(id_: int, body: StudentIn, db: Session = Depends(get_db)):
    return row(_update(db, Student, id_, _data(body), "register number"), *STUDENT_COLS)


@app.delete("/api/students/{id_}", dependencies=admin)
def delete_student(id_: int, db: Session = Depends(get_db)):
    return _delete(db, Student, id_)


@app.get("/api/rooms", dependencies=admin)
def list_rooms(q: str = "", db: Session = Depends(get_db)):
    stmt = select(Room).order_by(Room.id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Room.building.ilike(like), Room.room_no.ilike(like), Room.floor.ilike(like)))
    return [row(r, *ROOM_COLS) for r in db.scalars(stmt)]


@app.post("/api/rooms", dependencies=admin)
def add_room(body: RoomIn, db: Session = Depends(get_db)):
    return row(_create(db, Room(**_data(body)), "room"), *ROOM_COLS)


@app.put("/api/rooms/{id_}", dependencies=admin)
def edit_room(id_: int, body: RoomIn, db: Session = Depends(get_db)):
    used = db.scalar(select(func.max(Allocation.seat_no)).where(Allocation.room_id == id_)) or 0
    if body.capacity < used:
        raise HTTPException(400, f"Seat {used} is in use in this room. Clear or move those students first.")
    return row(_update(db, Room, id_, _data(body), "room"), *ROOM_COLS)


@app.delete("/api/rooms/{id_}", dependencies=admin)
def delete_room(id_: int, db: Session = Depends(get_db)):
    return _delete(db, Room, id_)


@app.get("/api/faculty", dependencies=admin)
def list_faculty(q: str = "", db: Session = Depends(get_db)):
    duties = dict(
        db.execute(select(Invigilation.faculty_id, func.count()).group_by(Invigilation.faculty_id)).all()
    )
    stmt = select(Faculty).order_by(Faculty.staff_code)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(
            or_(Faculty.staff_code.ilike(like), Faculty.name.ilike(like), Faculty.dept.ilike(like))
        )
    return [{**row(f, *FACULTY_COLS), "duties": duties.get(f.id, 0)} for f in db.scalars(stmt)]


@app.post("/api/faculty", dependencies=admin)
def add_faculty(body: FacultyIn, db: Session = Depends(get_db)):
    return row(_create(db, Faculty(**_data(body)), "staff code"), *FACULTY_COLS)


@app.put("/api/faculty/{id_}", dependencies=admin)
def edit_faculty(id_: int, body: FacultyIn, db: Session = Depends(get_db)):
    return row(_update(db, Faculty, id_, _data(body), "staff code"), *FACULTY_COLS)


@app.delete("/api/faculty/{id_}", dependencies=admin)
def delete_faculty(id_: int, db: Session = Depends(get_db)):
    return _delete(db, Faculty, id_)


@app.get("/api/exams")
def list_exams(db: Session = Depends(get_db)):
    stmt = select(Exam).order_by(Exam.exam_date, Exam.shift, Exam.dept, Exam.year, Exam.subject_code)
    return [row(e, *EXAM_COLS) for e in db.scalars(stmt)]


@app.post("/api/exams", dependencies=admin)
def add_exam(body: ExamIn, db: Session = Depends(get_db)):
    return row(_create(db, Exam(**_data(body)), "exam"), *EXAM_COLS)


@app.put("/api/exams/{id_}", dependencies=admin)
def edit_exam(id_: int, body: ExamIn, db: Session = Depends(get_db)):
    exam = db.get(Exam, id_)
    if exam and (exam.exam_date, exam.shift) != (body.exam_date, body.shift):
        if db.scalar(select(func.count()).select_from(Allocation).where(Allocation.exam_id == id_)):
            raise HTTPException(
                400, "This exam is already allocated. Clear its slot before changing the date or shift."
            )
    return row(_update(db, Exam, id_, _data(body), "exam"), *EXAM_COLS)


@app.delete("/api/exams/{id_}", dependencies=admin)
def delete_exam(id_: int, db: Session = Depends(get_db)):
    return _delete(db, Exam, id_)


@app.post("/api/import/{table}", dependencies=admin)
async def import_table(table: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    if table not in TABLES:
        raise HTTPException(404, f"Unknown table. Use one of: {', '.join(TABLES)}")
    raw = await file.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise HTTPException(400, "The file must be a UTF-8 CSV")
    out = import_csv(db, table, text)
    log_action(db, f"Imported {table} (CSV)", f"{out['inserted']} new, {out['updated']} updated")
    db.commit()
    return out


# ---------- dashboard ----------


@app.get("/api/stats", dependencies=admin)
def stats(db: Session = Depends(get_db)):
    count = lambda m, *w: db.scalar(select(func.count()).select_from(m).where(*w))  # noqa: E731
    return {
        "students": count(Student),
        "ineligible": count(Student, Student.eligible.is_(False)),
        "rooms": count(Room),
        "faculty": count(Faculty),
        "exams": count(Exam),
        "seats": db.scalar(select(func.coalesce(func.sum(Room.capacity), 0))),
        "slots": list_slots(db),
    }


def list_slots(db: Session):
    rows = db.execute(
        select(Allocation.exam_date, Allocation.shift, func.count(), func.count(Allocation.room_id.distinct()))
        .group_by(Allocation.exam_date, Allocation.shift)
        .order_by(Allocation.exam_date, Allocation.shift)
    ).all()
    return [{"date": d, "shift": s, "students": n, "rooms": r} for d, s, n, r in rows]


@app.get("/api/slots", dependencies=admin)
def slots(db: Session = Depends(get_db)):
    return list_slots(db)


# ---------- allocation ----------


def _clear_slot(db: Session, d: date, shift: int):
    db.execute(delete(Allocation).where(Allocation.exam_date == d, Allocation.shift == shift))
    db.execute(delete(Invigilation).where(Invigilation.exam_date == d, Invigilation.shift == shift))


@app.post("/api/allocate", dependencies=admin)
def allocate(body: AllocateIn, db: Session = Depends(get_db)):
    depts = sorted({d.strip().upper() for d in body.depts if d.strip()}, key=dept_sort_key)
    if not depts:
        raise HTTPException(400, "Tick at least one department.")
    exams = list(
        db.scalars(
            select(Exam).where(
                Exam.exam_date == body.date, Exam.shift == body.shift, Exam.dept.in_(depts)
            )
        )
    )
    if not exams:
        raise HTTPException(400, "No exams for the ticked departments on this date and shift.")

    in_depts = list(db.scalars(select(Student).where(Student.dept.in_(depts))))
    students = [s for s in in_depts if s.eligible]
    sits = {(e.dept, e.year, e.shift) for e in exams}
    not_eligible = sorted(s.reg_no for s in in_depts if not s.eligible and (s.dept, s.year, s.shift) in sits)
    rooms = list(db.scalars(select(Room).order_by(Room.id)))
    faculty = list(db.scalars(select(Faculty).order_by(Faculty.staff_code)))
    # Duties from every other slot; this slot's old duties are about to be replaced.
    duty_counts = dict(
        db.execute(
            select(Invigilation.faculty_id, func.count())
            .where(or_(Invigilation.exam_date != body.date, Invigilation.shift != body.shift))
            .group_by(Invigilation.faculty_id)
        ).all()
    )

    try:
        plan = plan_slot(exams, students, rooms, faculty, duty_counts)
    except AllocationError as e:
        raise HTTPException(400, str(e))

    _clear_slot(db, body.date, body.shift)
    for seat in plan.seats:
        db.add(
            Allocation(
                exam_id=seat.exam.id,
                student_id=seat.student.id,
                room_id=seat.room.id,
                seat_no=seat.seat_no,
                exam_date=body.date,
                shift=body.shift,
            )
        )
    for room_id, f in plan.invigilators.items():
        db.add(Invigilation(faculty_id=f.id, room_id=room_id, exam_date=body.date, shift=body.shift))
    log_action(db, "Allocated", f"{body.date} shift {body.shift}: {len(plan.seats)} students, {', '.join(depts)}")
    db.commit()

    warnings = list(plan.warnings)
    if not_eligible:
        shown = ", ".join(not_eligible[:10]) + (" …" if len(not_eligible) > 10 else "")
        warnings.append(f"{len(not_eligible)} student(s) marked not eligible were not seated: {shown}")
    summary = _slot_summary(db, body.date, body.shift)
    summary["warnings"] = warnings
    summary["depts"] = depts
    return summary


@app.delete("/api/allocate", dependencies=admin)
def clear_allocation(date_: date = Query(alias="date"), shift: int = Query(...), db: Session = Depends(get_db)):
    _clear_slot(db, date_, shift)
    log_action(db, "Cleared allocation", f"{date_} shift {shift}")
    db.commit()
    return {"ok": True}


@app.put("/api/allocations/{id_}", dependencies=admin)
def move_seat(id_: int, body: SeatMoveIn, db: Session = Depends(get_db)):
    """Move one student to another room/seat in the same slot. An occupied seat is swapped."""
    a = db.get(Allocation, id_)
    if not a:
        raise HTTPException(404, "Not found")
    room = db.get(Room, body.room_id)
    if not room:
        raise HTTPException(404, "Room not found")
    if body.seat_no > room.capacity:
        raise HTTPException(400, f"{room.building} {room.room_no} has only {room.capacity} seats.")
    other = db.scalar(
        select(Allocation).where(
            Allocation.exam_date == a.exam_date,
            Allocation.shift == a.shift,
            Allocation.room_id == room.id,
            Allocation.seat_no == body.seat_no,
        )
    )
    if other and other.id == a.id:
        return {"ok": True, "swapped": None}
    old_room, old_seat = a.room_id, a.seat_no
    a.seat_no = -a.id  # step aside so the unique (room, slot, seat) check never trips mid-swap
    db.flush()
    swapped = None
    if other:
        swapped = other.student.reg_no
        other.room_id, other.seat_no = old_room, old_seat
        db.flush()
    a.room_id, a.seat_no = room.id, body.seat_no
    db.commit()
    return {"ok": True, "swapped": swapped}


@app.put("/api/invigilation", dependencies=admin)
def set_invigilator(body: InvigilatorIn, db: Session = Depends(get_db)):
    """Change (or remove, with faculty_id null) the invigilator of one room in a slot."""
    if not db.get(Room, body.room_id):
        raise HTTPException(404, "Room not found")
    slot = (Invigilation.exam_date == body.date, Invigilation.shift == body.shift)
    current = db.scalar(select(Invigilation).where(*slot, Invigilation.room_id == body.room_id))
    if body.faculty_id is None:
        if current:
            db.delete(current)
            db.commit()
        return {"ok": True}
    if not db.get(Faculty, body.faculty_id):
        raise HTTPException(404, "Faculty not found")
    busy = db.scalar(
        select(Invigilation).where(
            *slot, Invigilation.faculty_id == body.faculty_id, Invigilation.room_id != body.room_id
        )
    )
    if busy:
        raise HTTPException(
            400, f"{busy.faculty.name} already invigilates {busy.room.building} {busy.room.room_no} in this slot."
        )
    if current:
        current.faculty_id = body.faculty_id
    else:
        db.add(
            Invigilation(faculty_id=body.faculty_id, room_id=body.room_id, exam_date=body.date, shift=body.shift)
        )
    db.commit()
    return {"ok": True}


def _slot_summary(db: Session, d: date, shift: int):
    report = _report(db, d, shift)
    rooms = []
    for r in report["rooms"]:
        by_dept = Counter(s["dept"] for s in r["seats"])
        rooms.append(
            {
                "building": r["building"],
                "room_no": r["room_no"],
                "floor": r["floor"],
                "capacity": r["capacity"],
                "filled": len(r["seats"]),
                "by_dept": dict(sorted(by_dept.items(), key=lambda kv: dept_sort_key(kv[0]))),
                "invigilator": r["invigilator"],
            }
        )
    return {
        "date": d,
        "shift": shift,
        "students": sum(r["filled"] for r in rooms),
        "rooms": rooms,
    }


# ---------- reports ----------


def _report(db: Session, d: date, shift: int):
    allocs = db.scalars(
        select(Allocation)
        .where(Allocation.exam_date == d, Allocation.shift == shift)
        .order_by(Allocation.room_id, Allocation.seat_no)
    ).all()
    invig = {
        i.room_id: i.faculty
        for i in db.scalars(
            select(Invigilation).where(Invigilation.exam_date == d, Invigilation.shift == shift)
        )
    }
    times = next(((a.exam.start_time, a.exam.end_time) for a in allocs if a.exam.start_time), ("", ""))
    rooms = {}
    for a in allocs:
        r = rooms.setdefault(
            a.room_id,
            {
                "room_id": a.room_id,
                "building": a.room.building,
                "room_no": a.room.room_no,
                "floor": a.room.floor,
                "capacity": a.room.capacity,
                "invigilator": None,
                "seats": [],
            },
        )
        r["seats"].append(
            {
                "id": a.id,
                "seat_no": a.seat_no,
                "reg_no": a.student.reg_no,
                "name": a.student.name,
                "dept": a.student.dept,
                "year": a.student.year,
                "subject_code": a.exam.subject_code,
                "subject_name": a.exam.subject_name,
            }
        )
    for room_id, r in rooms.items():
        f = invig.get(room_id)
        if f:
            r["invigilator"] = {"id": f.id, "staff_code": f.staff_code, "name": f.name, "dept": f.dept}

    # Every room's status in this slot, so the exam cell can see which halls are full, partly used or free.
    occupancy = []
    for room in db.scalars(select(Room).order_by(Room.id)):
        filled = len(rooms[room.id]["seats"]) if room.id in rooms else 0
        f = invig.get(room.id)
        occupancy.append(
            {
                "room_id": room.id,
                "building": room.building,
                "room_no": room.room_no,
                "floor": room.floor,
                "capacity": room.capacity,
                "filled": filled,
                "status": "Full" if filled >= room.capacity else ("Empty" if filled == 0 else "Partly filled"),
                "invigilator": f.name if f else None,
            }
        )
    return {
        "date": d,
        "shift": shift,
        "start_time": times[0],
        "end_time": times[1],
        "rooms": list(rooms.values()),
        "occupancy": occupancy,
    }


@app.get("/api/report", dependencies=admin)
def report(date_: date = Query(alias="date"), shift: int = Query(...), db: Session = Depends(get_db)):
    return _report(db, date_, shift)


CSV_HEADER = [
    "date", "shift", "start_time", "end_time", "building", "floor", "room_no", "seat_no", "reg_no", "name",
    "dept", "year", "subject_code", "subject_name", "invigilator_code", "invigilator_name",
]


def _csv_rows(db: Session, start: date, end: date, shift: int | None = None):
    stmt = select(Allocation).where(Allocation.exam_date >= start, Allocation.exam_date <= end)
    if shift is not None:
        stmt = stmt.where(Allocation.shift == shift)
    stmt = stmt.order_by(Allocation.exam_date, Allocation.shift, Allocation.room_id, Allocation.seat_no)
    invig = {
        (i.exam_date, i.shift, i.room_id): i.faculty
        for i in db.scalars(
            select(Invigilation).where(Invigilation.exam_date >= start, Invigilation.exam_date <= end)
        )
    }
    out = []
    for a in db.scalars(stmt):
        f = invig.get((a.exam_date, a.shift, a.room_id))
        out.append([
            a.exam_date, a.shift, a.exam.start_time, a.exam.end_time, a.room.building, a.room.floor,
            a.room.room_no, a.seat_no, a.student.reg_no, a.student.name, a.student.dept, a.student.year,
            a.exam.subject_code, a.exam.subject_name, f.staff_code if f else "", f.name if f else "",
        ])
    return out


def _csv_response(rows, name: str):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(CSV_HEADER)
    w.writerows(rows)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


@app.get("/api/report/csv", dependencies=admin)
def report_csv(date_: date = Query(alias="date"), shift: int = Query(...), db: Session = Depends(get_db)):
    return _csv_response(_csv_rows(db, date_, date_, shift), f"allocation_{date_}_shift{shift}.csv")


@app.get("/api/export/csv", dependencies=admin)
def export_range(
    start: date = Query(alias="from"), end: date = Query(alias="to"), db: Session = Depends(get_db)
):
    """All seats in a date range, e.g. one day or a whole month of exams."""
    if end < start:
        raise HTTPException(400, "The 'to' date is before the 'from' date.")
    return _csv_response(_csv_rows(db, start, end), f"allocation_{start}_to_{end}.csv")


# ---------- public lookups ----------


@app.get("/api/student/{reg_no}")
def student_lookup(reg_no: str, db: Session = Depends(get_db)):
    s = db.scalar(select(Student).where(func.upper(Student.reg_no) == reg_no.strip().upper()))
    if not s:
        raise HTTPException(404, "No student with that register number")
    allocs = db.scalars(
        select(Allocation).where(Allocation.student_id == s.id).order_by(Allocation.exam_date, Allocation.shift)
    ).all()
    return {
        "student": row(s, *STUDENT_COLS),
        "allocations": [
            {
                "date": a.exam_date,
                "shift": a.shift,
                "start_time": a.exam.start_time,
                "end_time": a.exam.end_time,
                "subject_code": a.exam.subject_code,
                "subject_name": a.exam.subject_name,
                "building": a.room.building,
                "floor": a.room.floor,
                "room_no": a.room.room_no,
                "seat_no": a.seat_no,
            }
            for a in allocs
        ],
    }


@app.get("/api/faculty/{staff_code}")
def faculty_lookup(staff_code: str, db: Session = Depends(get_db)):
    f = db.scalar(select(Faculty).where(func.upper(Faculty.staff_code) == staff_code.strip().upper()))
    if not f:
        raise HTTPException(404, "No faculty member with that staff code")
    duties = db.scalars(
        select(Invigilation).where(Invigilation.faculty_id == f.id).order_by(Invigilation.exam_date, Invigilation.shift)
    ).all()
    subjects = defaultdict(set)
    times = {}
    if duties:
        for room_id, d, sh, code, st, et in db.execute(
            select(
                Allocation.room_id, Allocation.exam_date, Allocation.shift, Exam.subject_code,
                Exam.start_time, Exam.end_time,
            )
            .join(Exam, Exam.id == Allocation.exam_id)
            .where(Allocation.room_id.in_({x.room_id for x in duties}))
            .distinct()
        ):
            subjects[(room_id, d, sh)].add(code)
            if st:
                times.setdefault((room_id, d, sh), (st, et))
    out = []
    for x in duties:
        key = (x.room_id, x.exam_date, x.shift)
        st, et = times.get(key, ("", ""))
        out.append(
            {
                "date": x.exam_date,
                "shift": x.shift,
                "start_time": st,
                "end_time": et,
                "building": x.room.building,
                "floor": x.room.floor,
                "room_no": x.room.room_no,
                "subjects": sorted(subjects[key]),
            }
        )
    return {"faculty": row(f, *FACULTY_COLS), "duties": out}


# ---------- frontend (production build) ----------

DIST = Path(os.environ.get("FRONTEND_DIST", Path(__file__).resolve().parents[2] / "frontend" / "dist"))
if (DIST / "index.html").exists():
    app.mount("/assets", StaticFiles(directory=DIST / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def spa(path: str):
        if path.startswith("api/"):
            raise HTTPException(404, "Not found")
        f = (DIST / path).resolve()
        if path and f.is_file() and DIST.resolve() in f.parents:
            return FileResponse(f)
        return FileResponse(DIST / "index.html")
