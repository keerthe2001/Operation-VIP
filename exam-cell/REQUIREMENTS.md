# SSS Jain College – Exam Room Allocation & Faculty Duty System

## 1. Goal
A web app for the college exam cell that:
1. Allocates exam rooms and seats to students.
2. Generates the faculty invigilation duty list.

Keep it simple. No overengineering.

## 2. Tech stack
- Backend: Python (FastAPI or Flask), holds the allocation logic
- Frontend: React (Vite), clean modern UI, mobile friendly
- Database: PostgreSQL (MySQL is also acceptable)

## 3. Users
| Role | Access |
|---|---|
| Admin (exam cell) | Login; manage data; run allocation; print reports |
| Student | Search by register number and see date, room, seat |
| Faculty | Search by staff code and see duty dates and rooms |

## 4. Data model
- **students**: id, reg_no (unique), name, dept, year, shift
- **rooms**: id, building, room_no, capacity (unique on building + room_no)
- **faculty**: id, staff_code (unique), name, dept
- **exams**: id, subject_code, subject_name, dept, year, exam_date, shift
- **allocations**: id, exam_id, student_id, room_id, seat_no, exam_date, shift
- **invigilations**: id, faculty_id, room_id, exam_date, shift

Sample data is in `students.csv`, `rooms.csv`, `faculty.csv` and `exams.csv`. Load these as seed data.

## 5. Allocation rules
1. The admin picks the date and shift, and ticks **department checkboxes**. Only exams from the ticked departments are allocated.
2. Students taking those exams on that date and shift get seats.
3. **Departments are mixed equally** in each room. Seat students round robin across departments, in the order BCA, BCOM, BSC, BCA… Within a department, sort by reg_no.
4. Fill rooms in order. Never go over a room's capacity.
5. If total seats are fewer than the number of students, show an error and save nothing.
6. If a student has 2 exams in the same slot, show a clash warning and keep only the first one.
7. **1 invigilator per room.**
   - Pick the faculty member with the fewest total duties.
   - Prefer faculty whose department is not sitting in that room.
   - A faculty member can have only one room per slot.
   - If there are not enough faculty, show a warning.
8. Re-running a slot replaces its old allocation. The admin can also clear a slot.

## 6. Screens
1. **Student portal**: search by reg no; table of date, shift, subject, building, room, seat.
2. **Faculty portal**: search by staff code; table of date, shift, building, room, subjects.
3. **Admin login**: simple password, set through an environment variable.
4. **Admin dashboard**: counts of students, rooms, faculty and exams; the exam schedule; add and delete exams.
5. **Allocate**: date, shift, department checkboxes, and an Allocate button. Show the result and any warnings.
6. **Reports**: one printable page per room, showing the invigilator and a seat list. Export to CSV and print.
7. **Manage data**: list, search, add and delete students, rooms and faculty. Import from CSV.

## 7. API (suggested)
- `POST /api/login`
- `GET/POST/DELETE /api/students|rooms|faculty|exams`
- `POST /api/import/{table}` (CSV upload)
- `POST /api/allocate` with body `{date, shift, depts:[...]}`
- `DELETE /api/allocate?date=&shift=`
- `GET /api/report?date=&shift=`
- `GET /api/student/{reg_no}`
- `GET /api/faculty/{staff_code}`

## 8. Done when
- The seed data loads.
- Allocating 2026-12-15, shift 2, with all departments places 240 students in 8 rooms of 30 seats, with each department filling a third of every room.
- Each room has exactly 1 invigilator, and duties are spread evenly.
- Students and faculty can look up their results.
- Reports print cleanly, one room per page.
