# SSS Jain College – Exam Room Allocation & Faculty Duty System

A web app for the exam cell. It seats students in exam rooms and builds the faculty invigilation duty list.
The full brief is in [`REQUIREMENTS.md`](REQUIREMENTS.md).

- **Backend:** Python, FastAPI and SQLAlchemy (`backend/`). The allocation rules are in `backend/app/allocation.py`.
- **Frontend:** React and Vite (`frontend/`). Works on phones and prints one room per page.
- **Database:** PostgreSQL. The tests also run on SQLite.

## Run with Docker (recommended)

```bash
cp .env.example .env        # then set ADMIN_PASSWORD
docker compose up --build
```

Open http://localhost:8000. The sample CSVs in `backend/seed/` load automatically the first time, when the tables are empty.

## Run for development

```bash
# Database
createuser -P examcell        # password: examcell
createdb -O examcell examcell

# Backend (http://localhost:8000)
cd backend
python -m venv .venv && . .venv/bin/activate
pip install -r requirements-dev.txt
ADMIN_PASSWORD=change-me uvicorn app.main:app --reload

# Frontend (http://localhost:5173, sends /api to the backend)
cd frontend
npm install
npm run dev
```

If `frontend/dist` exists (after `npm run build`), the backend serves the built site as well.

Reading scanned PDFs and photos needs Tesseract on the machine (`apt install tesseract-ocr` / `brew install tesseract`; the Docker image includes it). Everything else works without it.

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `ADMIN_PASSWORD` | `admin` (logs a warning) | Exam cell login password |
| `SECRET_KEY` | random per start | Signs login tokens. Set it so admins stay logged in across restarts |
| `DATABASE_URL` | `postgresql+psycopg://examcell:examcell@localhost:5432/examcell` | Database |
| `SEED` | `1` | Set to `0` to skip loading the sample CSVs |

## Tests

```bash
cd backend
pytest -q                                   # SQLite
TEST_DATABASE_URL=postgresql+psycopg://examcell:examcell@localhost:5432/examcell_test pytest -q
```

The tests cover the "done when" checks, editing, eligibility, seat moves and swaps, invigilator changes, occupancy, date-range export, upgrading an older database, and: 240 students in 8 full rooms with 10 from each department, one invigilator per room, an even spread of duties, the clash and capacity rules, lookups, the CSV export and CSV import.

## Screens

| Path | Who | What |
|---|---|---|
| `/` | Everyone | Student and faculty search, exam schedule |
| `/student` | Students | Date, shift, subject, building, room and seat for a register number |
| `/faculty` | Faculty | Duty dates, rooms and subjects for a staff code |
| `/admin` | Exam cell | Counts, allocated slots, exam schedule (add and delete) |
| `/admin/allocate` | Exam cell | Pick date, shift and departments, then allocate or clear |
| `/admin/reports` | Exam cell | Hall occupancy (full / partly filled / free), find a student, one printable page per room, CSV export for a slot or a date range. **Edit seating** moves or swaps students and changes invigilators |
| `/admin/data` | Exam cell | Students, rooms, faculty and exams: search, filters, sorting, pages; tick rows (or all matching rows) to delete them or set a field in one go; export to Excel or CSV; **Import file…** (see below) |
| `/admin/settings` | Exam cell | Change the admin password, admin profile, college name and slip note, staff code prefix, backup and restore, activity log |

Students can print a one-page **seat slip** from the student portal. Exams can carry start and end times, and rooms a floor; both show on the portals, slips and reports.

## Smart import

**Import file…** on the Manage data page takes Excel, CSV, PDF (typed or scanned) or a photo of a printed list:

1. **Reading.** Excel and CSV are read as they are. PDFs with text are read from their text layer. Scanned PDFs and photos are cleaned up (shading evened out, table lines found and removed) and read with Tesseract OCR, one table column at a time, so tilted or curved pages still line up.
2. **Rows and columns.** The header row (“S.No | Name of the Faculty | Designation…”) and the table's ruling lines fix the columns. Serial numbers anchor the rows, so a name or designation written over two lines stays one record, and numbers OCR missed are filled in.
3. **Headings.** Lines such as “Department of Commerce (Honours)” or “Shift 1” above a group are carried down onto every row in that group, so a staff list grouped by department imports its departments.
4. **Matching fields.** Each column is matched to a field by its heading (many spellings: “Register Number”, “Roll No”, “Hall No”, “Seats”…) and by what the values look like.
5. **Preview.** Every cell can be corrected; hard-to-read cells are highlighted. Rows can be left out. Missing fields can come from the headings, from the register number (26BCA001 → BCA), a fixed value, or (staff codes) be generated with the prefix from Settings. Department names are turned into short codes you can change. The extracted table can be downloaded as Excel.
6. **Check, then import.** A dry run marks each row new, update or problem. Only then is anything saved. Staff already on the list are matched by name, so importing the same list again updates them.

## How allocation works

1. Exams are the ones on the chosen date and shift from the ticked departments.
2. A student sits an exam when their dept, year and shift match it. If a student matches two exams in the slot, the first (by department order, year, then subject code) is kept and a clash warning is shown.
3. Students are queued round robin across departments in the order BCA, BCOM, BSC. Within a department they are sorted by reg_no.
4. Rooms are filled in the order they were added, up to capacity. If there are not enough seats, an error is shown and nothing is saved.
5. Each room used gets one invigilator: fewest total duties first, then faculty whose department is not sitting in that room, then staff code. Nobody gets two rooms in one slot. If faculty run out, a warning is shown.
6. Students marked **not eligible** are never seated; the result lists them.
7. Allocating a slot again replaces its old seats and duties. **Clear slot** removes them. After allocating, the exam cell can still move single students or change an invigilator on the Reports page.

The admin password starts as `ADMIN_PASSWORD`. Once it is changed on the Settings page it is stored as a salted PBKDF2 hash in the database and `ADMIN_PASSWORD` no longer works (delete the `admin_password_hash` row in the `settings` table to go back to it).

When the app starts it adds any new columns to an existing database, so upgrades need no manual migration.

## API

| Method | Path | Auth |
|---|---|---|
| POST | `/api/login` `{password}` → `{token}` | – |
| GET/POST | `/api/students`, `/api/rooms`, `/api/faculty` (`?q=` search) | admin |
| PUT/DELETE | `/api/students/{id}`, `/api/rooms/{id}`, `/api/faculty/{id}` | admin |
| GET | `/api/exams` | – |
| POST | `/api/exams` | admin |
| PUT/DELETE | `/api/exams/{id}` | admin |
| POST | `/api/import/{students\|rooms\|faculty\|exams}` (multipart `file`) | admin |
| POST | `/api/allocate` `{date, shift, depts:[...]}` | admin |
| DELETE | `/api/allocate?date=&shift=` | admin |
| GET | `/api/report?date=&shift=`, `/api/report/csv?date=&shift=` | admin |
| GET | `/api/export/csv?from=&to=` (all slots in a date range) | admin |
| PUT | `/api/allocations/{id}` `{room_id, seat_no}` (move; swaps if the seat is taken) | admin |
| PUT | `/api/invigilation` `{date, shift, room_id, faculty_id}` (`null` removes) | admin |
| GET | `/api/stats`, `/api/slots` | admin |
| GET | `/api/student/{reg_no}`, `/api/faculty/{staff_code}` | – |
| POST | `/api/{table}/bulk-delete` `{ids}`, `/api/{table}/bulk-update` `{ids, values}` | admin |
| POST | `/api/import/{table}/preview` (multipart `file`: xlsx, csv, pdf, image) | admin |
| POST | `/api/import/{table}/commit` `{rows:[{field: value}], dry_run, code_prefix, match_names}` | admin |
| GET | `/api/import/template/{table}` (Excel template), `/api/import/schema` | admin |
| POST | `/api/export/xlsx` `{headers, rows, filename}` | admin |
| GET/PUT | `/api/settings`; GET `/api/settings/public` (college name etc.) | admin / – |
| POST | `/api/settings/password` `{current, new}` → new token; other sessions are signed out | admin |
| GET | `/api/activity`, `/api/backup`; POST `/api/restore` (multipart `file`) | admin |

Admin calls send `Authorization: Bearer <token>`. Interactive docs are at `/docs`.
