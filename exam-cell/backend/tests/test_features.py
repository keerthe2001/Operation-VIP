from sqlalchemy import create_engine, inspect, text

from app.db import Base, add_missing_columns

SLOT = {"date": "2026-12-15", "shift": 2}


def allocate(client, auth, depts=("BCA", "BCOM", "BSC")):
    return client.post("/api/allocate", json={**SLOT, "depts": list(depts)}, headers=auth)


def report(client, auth):
    return client.get("/api/report", params=SLOT, headers=auth).json()


def test_edit_records(client, auth):
    room = client.get("/api/rooms", headers=auth).json()[0]
    r = client.put(f"/api/rooms/{room['id']}", json={**room, "floor": "Ground floor"}, headers=auth)
    assert r.status_code == 200 and r.json()["floor"] == "Ground floor"

    exam = client.get("/api/exams").json()[0]
    r = client.put(f"/api/exams/{exam['id']}", json={**exam, "start_time": "13:30", "end_time": "16:30"}, headers=auth)
    assert r.json()["start_time"] == "13:30"
    bad = client.put(f"/api/exams/{exam['id']}", json={**exam, "start_time": "1pm"}, headers=auth)
    assert bad.status_code == 422

    f = client.get("/api/faculty", headers=auth).json()[0]
    r = client.put(f"/api/faculty/{f['id']}", json={**f, "name": "Lakshmi Thangaraj"}, headers=auth)
    assert r.json()["name"] == "Lakshmi Thangaraj"

    s = client.get("/api/students", params={"q": "26BCA001"}, headers=auth).json()[0]
    other = client.get("/api/students", params={"q": "26BCA002"}, headers=auth).json()[0]
    dup = client.put(f"/api/students/{s['id']}", json={**s, "reg_no": other["reg_no"]}, headers=auth)
    assert dup.status_code == 409

    # Lookups show the new floor and time.
    allocate(client, auth)
    a = client.get("/api/student/25BCA001").json()["allocations"][0]
    assert a["floor"] == "Ground floor"


def test_ineligible_students_are_not_seated(client, auth):
    s = client.get("/api/students", params={"q": "26BCA001"}, headers=auth).json()[0]
    client.put(f"/api/students/{s['id']}", json={**s, "eligible": False}, headers=auth)
    body = allocate(client, auth).json()
    assert body["students"] == 239
    assert any("not eligible" in w and "26BCA001" in w for w in body["warnings"])
    assert client.get("/api/student/26BCA001").json()["allocations"] == []
    assert client.get("/api/stats", headers=auth).json()["ineligible"] == 1


def test_eligible_column_in_csv_import(client, auth):
    body = "reg_no,name,dept,year,shift,eligible\n26BCA002,Hari N,BCA,1,2,no\n"
    r = client.post("/api/import/students", files={"file": ("s.csv", body, "text/csv")}, headers=auth)
    assert r.json()["updated"] == 1
    s = client.get("/api/students", params={"q": "26BCA002"}, headers=auth).json()[0]
    assert s["eligible"] is False
    # A file without the column leaves eligibility alone.
    body = "reg_no,name,dept,year,shift\n26BCA002,Hari N,BCA,1,2\n"
    client.post("/api/import/students", files={"file": ("s.csv", body, "text/csv")}, headers=auth)
    assert client.get("/api/students", params={"q": "26BCA002"}, headers=auth).json()[0]["eligible"] is False


def test_move_and_swap_seats(client, auth):
    allocate(client, auth)
    rep = report(client, auth)
    first, second = rep["rooms"][0], rep["rooms"][1]
    a, b = first["seats"][0], second["seats"][4]

    r = client.put(f"/api/allocations/{a['id']}", json={"room_id": second["room_id"], "seat_no": 5}, headers=auth)
    assert r.status_code == 200 and r.json()["swapped"] == b["reg_no"]
    rep = report(client, auth)
    seats = {s["reg_no"]: (room["room_id"], s["seat_no"]) for room in rep["rooms"] for s in room["seats"]}
    assert seats[a["reg_no"]] == (second["room_id"], 5)
    assert seats[b["reg_no"]] == (first["room_id"], 1)

    # Moving into an empty room is allowed, beyond its capacity is not.
    empty = next(o for o in rep["occupancy"] if o["status"] == "Empty")
    ok = client.put(f"/api/allocations/{a['id']}", json={"room_id": empty["room_id"], "seat_no": 1}, headers=auth)
    assert ok.status_code == 200
    too_far = client.put(f"/api/allocations/{a['id']}", json={"room_id": empty["room_id"], "seat_no": 31}, headers=auth)
    assert too_far.status_code == 400


def test_occupancy_shows_full_and_empty_rooms(client, auth):
    allocate(client, auth, depts=["BCA"])  # 80 students: 2 full rooms + 1 with 20
    occ = report(client, auth)["occupancy"]
    assert [o["status"] for o in occ[:4]] == ["Full", "Full", "Partly filled", "Empty"]
    assert len(occ) == 18 and occ[2]["filled"] == 20


def test_change_invigilator(client, auth):
    allocate(client, auth)
    rep = report(client, auth)
    room0, room1 = rep["rooms"][0], rep["rooms"][1]
    spare = next(f for f in client.get("/api/faculty", headers=auth).json() if f["duties"] == 0)

    r = client.put("/api/invigilation", json={**SLOT, "room_id": room0["room_id"], "faculty_id": spare["id"]}, headers=auth)
    assert r.status_code == 200
    assert report(client, auth)["rooms"][0]["invigilator"]["staff_code"] == spare["staff_code"]

    # The same person cannot take a second room in the slot.
    clash = client.put("/api/invigilation", json={**SLOT, "room_id": room1["room_id"], "faculty_id": spare["id"]}, headers=auth)
    assert clash.status_code == 400

    client.put("/api/invigilation", json={**SLOT, "room_id": room0["room_id"], "faculty_id": None}, headers=auth)
    assert report(client, auth)["rooms"][0]["invigilator"] is None


def test_export_date_range(client, auth):
    allocate(client, auth)
    client.post("/api/allocate", json={"date": "2026-12-16", "shift": 2, "depts": ["BCA", "BCOM", "BSC"]}, headers=auth)
    lines = client.get("/api/export/csv", params={"from": "2026-12-01", "to": "2026-12-31"}, headers=auth).text
    assert len(lines.strip().splitlines()) == 1 + 240 + 120
    one_day = client.get("/api/export/csv", params={"from": "2026-12-16", "to": "2026-12-16"}, headers=auth).text
    assert len(one_day.strip().splitlines()) == 1 + 120
    assert client.get("/api/export/csv", params={"from": "2026-12-16", "to": "2026-12-01"}, headers=auth).status_code == 400


def test_old_database_gets_new_columns(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/old.db")
    with engine.begin() as c:
        c.execute(text("CREATE TABLE students (id INTEGER PRIMARY KEY, reg_no VARCHAR(30), name VARCHAR(100), "
                       "dept VARCHAR(20), year INTEGER, shift INTEGER)"))
        c.execute(text("INSERT INTO students VALUES (1, 'X1', 'Old', 'BCA', 1, 2)"))
        c.execute(text("CREATE TABLE rooms (id INTEGER PRIMARY KEY, building VARCHAR(60), room_no VARCHAR(20), capacity INTEGER)"))
    Base.metadata.create_all(engine)
    add_missing_columns(engine)
    cols = {c["name"] for c in inspect(engine).get_columns("students")}
    assert "eligible" in cols
    assert "floor" in {c["name"] for c in inspect(engine).get_columns("rooms")}
    with engine.connect() as c:
        assert c.execute(text("SELECT eligible FROM students")).scalar() == 1
    add_missing_columns(engine)  # running again is harmless
