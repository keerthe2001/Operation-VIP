from collections import Counter

ALL = ["BCA", "BCOM", "BSC"]


def allocate(client, auth, date="2026-12-15", shift=2, depts=ALL):
    return client.post("/api/allocate", json={"date": date, "shift": shift, "depts": depts}, headers=auth)


def test_seed_loads(client, auth):
    s = client.get("/api/stats", headers=auth).json()
    assert (s["students"], s["rooms"], s["faculty"], s["exams"]) == (360, 18, 40, 9)


def test_admin_endpoints_need_login(client):
    assert client.get("/api/students").status_code == 401
    assert client.post("/api/login", json={"password": "nope"}).status_code == 401


def test_done_when_scenario(client, auth):
    r = allocate(client, auth)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["students"] == 240
    assert len(body["rooms"]) == 8
    assert body["warnings"] == []
    for room in body["rooms"]:
        assert room["filled"] == 30
        assert room["by_dept"] == {"BCA": 10, "BCOM": 10, "BSC": 10}
        assert room["invigilator"] is not None

    report = client.get("/api/report", params={"date": "2026-12-15", "shift": 2}, headers=auth).json()
    first = report["rooms"][0]["seats"]
    assert [s["dept"] for s in first[:6]] == ["BCA", "BCOM", "BSC"] * 2
    assert first[0]["reg_no"] == "25BCA001"  # within a dept, sorted by reg_no
    invigilators = [r["invigilator"]["staff_code"] for r in report["rooms"]]
    assert len(set(invigilators)) == 8


def test_duties_spread_and_rerun_replaces(client, auth):
    allocate(client, auth)
    allocate(client, auth, date="2026-12-16")
    allocate(client, auth)  # re-run replaces, does not stack duties
    faculty = client.get("/api/faculty", headers=auth).json()
    duties = Counter(f["duties"] for f in faculty)
    assert sum(f["duties"] for f in faculty) == 8 + 4
    assert max(f["duties"] for f in faculty) == 1
    assert duties[1] == 12
    slots = client.get("/api/slots", headers=auth).json()
    assert [(s["students"], s["rooms"]) for s in slots] == [(240, 8), (120, 4)]


def test_prefers_faculty_outside_room_depts(client, auth):
    r = allocate(client, auth, depts=["BCA", "BCOM"])
    assert r.status_code == 200
    body = r.json()
    assert body["students"] == 160
    for room in body["rooms"]:
        assert room["invigilator"]["dept"] == "BSC"


def test_not_enough_seats_saves_nothing(client, auth):
    rooms = client.get("/api/rooms", headers=auth).json()
    for room in rooms[7:]:
        client.delete(f"/api/rooms/{room['id']}", headers=auth)
    r = allocate(client, auth)
    assert r.status_code == 400
    assert "Not enough seats" in r.json()["detail"]
    assert client.get("/api/slots", headers=auth).json() == []


def test_clash_keeps_first_exam(client, auth):
    client.post(
        "/api/exams",
        json={"subject_code": "BCA102", "subject_name": "Maths", "dept": "BCA", "year": 1,
              "exam_date": "2026-12-15", "shift": 2},
        headers=auth,
    )
    body = allocate(client, auth).json()
    clashes = [w for w in body["warnings"] if w.startswith("Clash")]
    assert len(clashes) == 40
    assert body["students"] == 240
    me = client.get("/api/student/26BCA001").json()
    assert [a["subject_code"] for a in me["allocations"]] == ["BCA101"]


def test_not_enough_faculty_warns(client, auth):
    for f in client.get("/api/faculty", headers=auth).json()[5:]:
        client.delete(f"/api/faculty/{f['id']}", headers=auth)
    body = allocate(client, auth).json()
    assert any("Not enough faculty" in w for w in body["warnings"])
    assert sum(1 for r in body["rooms"] if r["invigilator"]) == 5


def test_lookups_and_clear(client, auth):
    allocate(client, auth)
    s = client.get("/api/student/26bca001").json()
    assert len(s["allocations"]) == 1
    a = s["allocations"][0]
    assert a["subject_code"] == "BCA101" and a["building"] and a["seat_no"] >= 1

    report = client.get("/api/report", params={"date": "2026-12-15", "shift": 2}, headers=auth).json()
    code = report["rooms"][0]["invigilator"]["staff_code"]
    f = client.get(f"/api/faculty/{code}").json()
    assert f["duties"][0]["subjects"] == ["BCA201", "BSC201", "COM201"]  # 25xxx reg_nos sort first

    csv_text = client.get("/api/report/csv", params={"date": "2026-12-15", "shift": 2}, headers=auth).text
    assert len(csv_text.strip().splitlines()) == 241

    assert client.delete("/api/allocate", params={"date": "2026-12-15", "shift": 2}, headers=auth).status_code == 200
    assert client.get("/api/student/26BCA001").json()["allocations"] == []
    assert client.get("/api/student/NOPE").status_code == 404


def test_crud_and_import(client, auth):
    r = client.post("/api/rooms", json={"building": "Main Block", "room_no": "101", "capacity": 10}, headers=auth)
    assert r.status_code == 409
    csv_body = "reg_no,name,dept,year,shift\n26BCA001,Swetha Renamed,BCA,1,2\n27BCA001,New Kid,bca,1,2\nbad,row\n"
    r = client.post("/api/import/students", files={"file": ("s.csv", csv_body, "text/csv")}, headers=auth)
    assert r.json()["inserted"] == 1 and r.json()["updated"] == 1 and len(r.json()["errors"]) == 1
    found = client.get("/api/students", params={"q": "27BCA"}, headers=auth).json()
    assert found[0]["dept"] == "BCA"
