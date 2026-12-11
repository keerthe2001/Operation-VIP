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

The tests cover the "done when" checks: 240 students in 8 full rooms with 10 from each department, one invigilator per room, an even spread of duties, the clash and capacity rules, lookups, the CSV export and CSV import.

## Screens

| Path | Who | What |
|---|---|---|
| `/` | Everyone | Student and faculty search, exam schedule |
| `/student` | Students | Date, shift, subject, building, room and seat for a register number |
| `/faculty` | Faculty | Duty dates, rooms and subjects for a staff code |
| `/admin` | Exam cell | Counts, allocated slots, exam schedule (add and delete) |
| `/admin/allocate` | Exam cell | Pick date, shift and departments, then allocate or clear |
| `/admin/reports` | Exam cell | One printable page per room with the invigilator and seat list; CSV export |
| `/admin/data` | Exam cell | Search, add, delete and CSV-import students, rooms and faculty |

## How allocation works

1. Exams are the ones on the chosen date and shift from the ticked departments.
2. A student sits an exam when their dept, year and shift match it. If a student matches two exams in the slot, the first (by department order, year, then subject code) is kept and a clash warning is shown.
3. Students are queued round robin across departments in the order BCA, BCOM, BSC. Within a department they are sorted by reg_no.
4. Rooms are filled in the order they were added, up to capacity. If there are not enough seats, an error is shown and nothing is saved.
5. Each room used gets one invigilator: fewest total duties first, then faculty whose department is not sitting in that room, then staff code. Nobody gets two rooms in one slot. If faculty run out, a warning is shown.
6. Allocating a slot again replaces its old seats and duties. **Clear slot** removes them.

## API

| Method | Path | Auth |
|---|---|---|
| POST | `/api/login` `{password}` → `{token}` | – |
| GET/POST | `/api/students`, `/api/rooms`, `/api/faculty` (`?q=` search) | admin |
| DELETE | `/api/students/{id}`, `/api/rooms/{id}`, `/api/faculty/{id}` | admin |
| GET | `/api/exams` | – |
| POST/DELETE | `/api/exams`, `/api/exams/{id}` | admin |
| POST | `/api/import/{students\|rooms\|faculty\|exams}` (multipart `file`) | admin |
| POST | `/api/allocate` `{date, shift, depts:[...]}` | admin |
| DELETE | `/api/allocate?date=&shift=` | admin |
| GET | `/api/report?date=&shift=`, `/api/report/csv?date=&shift=` | admin |
| GET | `/api/stats`, `/api/slots` | admin |
| GET | `/api/student/{reg_no}`, `/api/faculty/{staff_code}` | – |

Admin calls send `Authorization: Bearer <token>`. Interactive docs are at `/docs`.
