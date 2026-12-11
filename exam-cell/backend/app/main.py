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
from .auth import check_password, make_token, require_admin
from .csv_io import TABLES, import_csv, seed_if_empty
from .models import Allocation, Exam, Faculty, Invigilation, Room, Student


@asynccontextmanager
async def lifespan(_app):
    dbmod.Base.metadata.create_all(dbmod.engine)
    if os.environ.get("SEED", "1") != "0":
        with dbmod.SessionLocal() as s:
            seed_if_empty(s)
    yield


app = FastAPI(title="SSS Jain College Exam Cell", lifespan=lifespan)
get_db = dbmod.get_db
admin = [Depends(require_admin)]


# ---------- schemas ----------


class Clean(BaseModel):
    @field_validator("*", mode="before")
    @classmethod
    def strip(cls, v):
        return v.strip() if isinstance(v, str) else v


class LoginIn(BaseModel):
    password: str


class StudentIn(Clean):
    reg_no: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=100)
    dept: str = Field(min_length=1, max_length=20)
    year: int = Field(ge=1, le=10)
    shift: int = Field(ge=1, le=10)


class RoomIn(Clean):
    building: str = Field(min_length=1, max_length=60)
    room_no: str = Field(min_length=1, max_length=20)
    capacity: int = Field(ge=1, le=1000)


class FacultyIn(Clean):
    staff_code: str = Field(min_length=1, max_length=30)
    name: str = Field(min_length=1, max_length=100)
    dept: str = Field(min_length=1, max_length=20)


class ExamIn(Clean):
    subject_code: str = Field(min_length=1, max_length=30)
    subject_name: str = Field(min_length=1, max_length=150)
    dept: str = Field(min_length=1, max_length=20)
    year: int = Field(ge=1, le=10)
    exam_date: date
    shift: int = Field(ge=1, le=10)


class AllocateIn(BaseModel):
    date: date
    shift: int
    depts: list[str]


def row(obj, *cols):
    return {c: getattr(obj, c) for c in ("id", *cols)}


STUDENT_COLS = ("reg_no", "name", "dept", "year", "shift")
ROOM_COLS = ("building", "room_no", "capacity")
FACULTY_COLS = ("staff_code", "name", "dept")
EXAM_COLS = ("subject_code", "subject_name", "dept", "year", "exam_date", "shift")

# ---------- auth ----------


@app.post("/api/login")
def login(body: LoginIn):
    if not check_password(body.password):
        raise HTTPException(401, "Wrong password")
    return {"token": make_token()}


# ---------- CRUD ----------


def _create(db: Session, obj, what: str):
    db.add(obj)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, f"That {what} already exists")
    return obj


def _delete(db: Session, model, id_: int):
    obj = db.get(model, id_)
    if not obj:
        raise HTTPException(404, "Not found")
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
    data = body.model_dump()
    data["reg_no"] = data["reg_no"].upper()
    data["dept"] = data["dept"].upper()
    return row(_create(db, Student(**data), "register number"), *STUDENT_COLS)


@app.delete("/api/students/{id_}", dependencies=admin)
def delete_student(id_: int, db: Session = Depends(get_db)):
    return _delete(db, Student, id_)


@app.get("/api/rooms", dependencies=admin)
def list_rooms(q: str = "", db: Session = Depends(get_db)):
    stmt = select(Room).order_by(Room.id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Room.building.ilike(like), Room.room_no.ilike(like)))
    return [row(r, *ROOM_COLS) for r in db.scalars(stmt)]


@app.post("/api/rooms", dependencies=admin)
def add_room(body: RoomIn, db: Session = Depends(get_db)):
    return row(_create(db, Room(**body.model_dump()), "room"), *ROOM_COLS)


@app.delete("/api/rooms/{id_}", dependencies=admin)
def delete_room(id_: int, db: Session = Depends(get_db)):
    return _delete(db, Room, id_)


@app.get("/api/faculty", dependencies=admin)
def list_faculty(q: str = "", db: Session = Depends(get_db)):
    duties = dict(
        db.execute(
            select(Invigilation.faculty_id, func.count()).group_by(Invigilation.faculty_id)
        ).all()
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
    data = body.model_dump()
    data["staff_code"] = data["staff_code"].upper()
    data["dept"] = data["dept"].upper()
    return row(_create(db, Faculty(**data), "staff code"), *FACULTY_COLS)


@app.delete("/api/faculty/{id_}", dependencies=admin)
def delete_faculty(id_: int, db: Session = Depends(get_db)):
    return _delete(db, Faculty, id_)


@app.get("/api/exams")
def list_exams(db: Session = Depends(get_db)):
    stmt = select(Exam).order_by(Exam.exam_date, Exam.shift, Exam.dept, Exam.year, Exam.subject_code)
    return [row(e, *EXAM_COLS) for e in db.scalars(stmt)]


@app.post("/api/exams", dependencies=admin)
def add_exam(body: ExamIn, db: Session = Depends(get_db)):
    data = body.model_dump()
    data["subject_code"] = data["subject_code"].upper()
    data["dept"] = data["dept"].upper()
    return row(_create(db, Exam(**data), "exam"), *EXAM_COLS)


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
    return import_csv(db, table, text)


# ---------- dashboard ----------


@app.get("/api/stats", dependencies=admin)
def stats(db: Session = Depends(get_db)):
    count = lambda m: db.scalar(select(func.count()).select_from(m))  # noqa: E731
    return {
        "students": count(Student),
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

    students = list(db.scalars(select(Student).where(Student.dept.in_(depts))))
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
    db.commit()

    summary = _slot_summary(db, body.date, body.shift)
    summary["warnings"] = plan.warnings
    summary["depts"] = depts
    return summary


@app.delete("/api/allocate", dependencies=admin)
def clear_allocation(date_: date = Query(alias="date"), shift: int = Query(...), db: Session = Depends(get_db)):
    _clear_slot(db, date_, shift)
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
    rooms = {}
    for a in allocs:
        r = rooms.setdefault(
            a.room_id,
            {
                "building": a.room.building,
                "room_no": a.room.room_no,
                "capacity": a.room.capacity,
                "invigilator": None,
                "seats": [],
            },
        )
        r["seats"].append(
            {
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
            r["invigilator"] = {"staff_code": f.staff_code, "name": f.name, "dept": f.dept}
    return {"date": d, "shift": shift, "rooms": list(rooms.values())}


@app.get("/api/report", dependencies=admin)
def report(date_: date = Query(alias="date"), shift: int = Query(...), db: Session = Depends(get_db)):
    return _report(db, date_, shift)


@app.get("/api/report/csv", dependencies=admin)
def report_csv(date_: date = Query(alias="date"), shift: int = Query(...), db: Session = Depends(get_db)):
    data = _report(db, date_, shift)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(
        ["date", "shift", "building", "room_no", "seat_no", "reg_no", "name", "dept", "year",
         "subject_code", "subject_name", "invigilator_code", "invigilator_name"]
    )
    for r in data["rooms"]:
        inv = r["invigilator"] or {}
        for s in r["seats"]:
            w.writerow(
                [date_, shift, r["building"], r["room_no"], s["seat_no"], s["reg_no"], s["name"],
                 s["dept"], s["year"], s["subject_code"], s["subject_name"],
                 inv.get("staff_code", ""), inv.get("name", "")]
            )
    name = f"allocation_{date_}_shift{shift}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{name}"'},
    )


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
                "subject_code": a.exam.subject_code,
                "subject_name": a.exam.subject_name,
                "building": a.room.building,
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
    if duties:
        for room_id, d, sh, code in db.execute(
            select(Allocation.room_id, Allocation.exam_date, Allocation.shift, Exam.subject_code)
            .join(Exam, Exam.id == Allocation.exam_id)
            .where(Allocation.room_id.in_({x.room_id for x in duties}))
            .distinct()
        ):
            subjects[(room_id, d, sh)].add(code)
    return {
        "faculty": row(f, *FACULTY_COLS),
        "duties": [
            {
                "date": x.exam_date,
                "shift": x.shift,
                "building": x.room.building,
                "room_no": x.room.room_no,
                "subjects": sorted(subjects[(x.room_id, x.exam_date, x.shift)]),
            }
            for x in duties
        ],
    }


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
