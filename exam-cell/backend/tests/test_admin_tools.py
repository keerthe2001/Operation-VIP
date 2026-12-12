import io
import json

import pytest

from app import importer


def test_password_change_signs_out_old_sessions(client, auth):
    r = client.post("/api/settings/password", json={"current": "wrong", "new": "newpass123"}, headers=auth)
    assert r.status_code == 400
    r = client.post("/api/settings/password", json={"current": "secret", "new": "newpass123"}, headers=auth)
    assert r.status_code == 200
    new = {"Authorization": f"Bearer {r.json()['token']}"}
    assert client.get("/api/stats", headers=auth).status_code == 401  # old token no longer works
    assert client.get("/api/stats", headers=new).status_code == 200
    assert client.post("/api/login", json={"password": "secret"}).status_code == 401
    assert client.post("/api/login", json={"password": "newpass123"}).status_code == 200
    s = client.get("/api/settings", headers=new).json()
    assert s["password_source"] == "custom"
    log = client.get("/api/activity", headers=new).json()
    assert any(a["action"] == "Password changed" for a in log)


def test_branding_settings(client, auth):
    assert client.get("/api/settings/public").json()["college_name"] == "SSS Jain College"
    body = {**client.get("/api/settings", headers=auth).json(), "college_name": "Test College", "admin_name": "Ravi"}
    r = client.put("/api/settings", json=body, headers=auth)
    assert r.status_code == 200 and r.json()["admin_name"] == "Ravi"
    pub = client.get("/api/settings/public").json()
    assert pub["college_name"] == "Test College" and "admin_name" not in pub
    assert client.put("/api/settings", json=body).status_code == 401


def test_bulk_update_and_delete(client, auth):
    students = client.get("/api/students", params={"q": "BCA"}, headers=auth).json()
    ids = [s["id"] for s in students[:5]]
    r = client.post("/api/students/bulk-update", json={"ids": ids, "values": {"eligible": False}}, headers=auth)
    assert r.json()["updated"] == 5
    assert client.get("/api/stats", headers=auth).json()["ineligible"] == 5
    bad = client.post("/api/students/bulk-update", json={"ids": ids, "values": {"reg_no": "X"}}, headers=auth)
    assert bad.status_code == 400
    total = client.get("/api/stats", headers=auth).json()["students"]
    r = client.post("/api/students/bulk-delete", json={"ids": ids}, headers=auth)
    assert r.json()["deleted"] == 5
    assert client.get("/api/stats", headers=auth).json()["students"] == total - 5


def test_bulk_delete_rooms_with_allocations(client, auth):
    client.post("/api/allocate", json={"date": "2026-12-15", "shift": 2, "depts": ["BCA", "BCOM", "BSC"]}, headers=auth)
    rooms = client.get("/api/rooms", headers=auth).json()
    r = client.post("/api/rooms/bulk-update", json={"ids": [rooms[0]["id"]], "values": {"capacity": 5}}, headers=auth)
    assert r.status_code == 400  # seats above 5 are in use
    r = client.post("/api/rooms/bulk-delete", json={"ids": [x["id"] for x in rooms[:2]]}, headers=auth)
    assert r.json()["deleted"] == 2


def preview(client, auth, table, name, data):
    return client.post(f"/api/import/{table}/preview", files={"file": (name, data)}, headers=auth)


def test_preview_csv_with_odd_headers(client, auth):
    csv_text = "Sl. No,Register Number,Student Name,Course,Year of Study,Session\n1,26BCA900,Asha,BCA,I,1\n2,26BCA901,Ravi,BCA,II,1\n"
    r = preview(client, auth, "students", "list.csv", csv_text.encode())
    assert r.status_code == 200, r.text
    p = r.json()
    fields = {c["header"]: c["field"] for c in p["columns"]}
    assert fields["Register Number"] == "reg_no"
    assert fields["Student Name"] == "name"
    assert fields["Course"] == "dept"
    assert fields["Year of Study"] == "year"
    assert fields["Session"] == "shift"
    assert p["columns"][0]["serial"] is True
    assert len(p["rows"]) == 2

    rows = [{"reg_no": "26BCA900", "name": "Asha", "dept": "BCA", "year": "I", "shift": "1"}]
    dry = client.post("/api/import/students/commit", json={"rows": rows, "dry_run": True}, headers=auth).json()
    assert dry["new"] == 1 and dry["inserted"] == 0
    assert not client.get("/api/students", params={"q": "26BCA900"}, headers=auth).json()
    done = client.post("/api/import/students/commit", json={"rows": rows, "dry_run": False}, headers=auth).json()
    assert done["inserted"] == 1
    s = client.get("/api/students", params={"q": "26BCA900"}, headers=auth).json()[0]
    assert s["year"] == 1


def test_preview_xlsx_with_sections(client, auth):
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.append(["LIST OF TEACHING STAFF"])
    ws.append(["Department of Computer Applications"])
    ws.append(["S.No", "Name of the Faculty", "Designation", "Qualification"])
    ws.append([1, "Dr. A. Kumar", "HOD", "MCA, Ph.D"])
    ws.append([2, "Ms. B. Devi", "Assistant Professor", "MCA"])
    ws.append(["Department of Commerce"])
    ws.append(["S.No", "Name of the Faculty", "Designation", "Qualification"])
    ws.append([3, "Mr. C. Raj", "Associate Professor", "M.Com"])
    buf = io.BytesIO()
    wb.save(buf)
    p = preview(client, auth, "faculty", "staff.xlsx", buf.getvalue()).json()
    assert p["method"] == "excel"
    assert [r["section"] for r in p["rows"]] == [
        "Department of Computer Applications", "Department of Computer Applications", "Department of Commerce"
    ]
    assert p["suggestions"]["dept"] == "section"
    assert p["suggestions"]["staff_code"] == "generate"
    codes = {d["text"]: d["code"] for d in p["dept_map"]}
    assert codes == {"Department of Computer Applications": "BCA", "Department of Commerce": "BCOM"}

    rows = [
        {"name": "Dr. A. Kumar", "dept": "BCA", "designation": "HOD", "qualification": "MCA, Ph.D"},
        {"name": "Ms. B. Devi", "dept": "BCA", "designation": "Assistant Professor", "qualification": "MCA"},
    ]
    out = client.post("/api/import/faculty/commit", json={"rows": rows, "dry_run": False, "code_prefix": "IMP"}, headers=auth).json()
    assert out["inserted"] == 2
    got = client.get("/api/faculty", params={"q": "IMP"}, headers=auth).json()
    assert sorted(f["staff_code"] for f in got) == ["IMP001", "IMP002"]
    assert got[0]["designation"]
    # Importing the same people again updates them (matched by name) instead of duplicating.
    rows[0]["name"] = "Kumar A"
    rows[0]["designation"] = "Principal"
    again = client.post("/api/import/faculty/commit", json={"rows": rows, "dry_run": False, "code_prefix": "IMP"}, headers=auth).json()
    assert again["updated"] == 2 and again["inserted"] == 0
    f = client.get("/api/faculty", params={"q": "IMP001"}, headers=auth).json()[0]
    assert f["designation"] == "Principal"


def test_preview_text_pdf(client, auth):
    pytest.importorskip("reportlab")
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph
    from reportlab.lib.styles import getSampleStyleSheet

    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4)
    data = [["S.No", "Building", "Room No", "Capacity", "Floor"]]
    for i in range(1, 13):
        data.append([str(i), "Main Block" if i < 7 else "New Block", f"{100 + i}", "30", "First floor" if i % 2 else "Ground floor"])
    t = Table(data)
    t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, "black")]))
    doc.build([Paragraph("Exam halls", getSampleStyleSheet()["Title"]), t])
    p = preview(client, auth, "rooms", "halls.pdf", buf.getvalue()).json()
    assert p["method"] == "pdf-text"
    fields = {c["field"] for c in p["columns"]}
    assert {"building", "room_no", "capacity", "floor"} <= fields
    assert len(p["rows"]) == 12
    col = {c["field"]: c["index"] for c in p["columns"]}
    assert p["rows"][0]["cells"][col["room_no"]] == "101"
    assert p["rows"][11]["cells"][col["building"]] == "New Block"


def test_commit_reports_bad_rows(client, auth):
    rows = [
        {"building": "Lab", "room_no": "L1", "capacity": "abc"},
        {"building": "Lab", "room_no": "L2", "capacity": "20", "floor": "2"},
        {"building": "Lab", "room_no": "L2", "capacity": "25"},
    ]
    out = client.post("/api/import/rooms/commit", json={"rows": rows, "dry_run": False}, headers=auth).json()
    assert out["inserted"] == 1 and out["errors"] == 2
    assert "repeats" in out["results"][2]["error"]


def test_exam_dates_in_indian_format(client, auth):
    rows = [{"subject_code": "X1", "subject_name": "Test", "dept": "BCA", "year": "1", "exam_date": "20-12-2026",
             "shift": "Shift 2", "start_time": "1.30 pm", "end_time": "4:30 PM"}]
    out = client.post("/api/import/exams/commit", json={"rows": rows, "dry_run": False}, headers=auth).json()
    assert out["inserted"] == 1, out
    e = [x for x in client.get("/api/exams").json() if x["subject_code"] == "X1"][0]
    assert (e["exam_date"], e["shift"], e["start_time"], e["end_time"]) == ("2026-12-20", 2, "13:30", "16:30")


def test_xlsx_export_and_template(client, auth):
    from openpyxl import load_workbook

    r = client.post("/api/export/xlsx", json={"headers": ["a", "b"], "rows": [[1, "x"]], "filename": "t"}, headers=auth)
    assert r.status_code == 200
    ws = load_workbook(io.BytesIO(r.content)).active
    assert [c.value for c in ws[2]] == [1, "x"]
    t = client.get("/api/import/template/faculty", headers=auth)
    assert load_workbook(io.BytesIO(t.content)).active["A1"].value == "staff_code"


def test_backup_and_restore(client, auth):
    client.post("/api/allocate", json={"date": "2026-12-15", "shift": 2, "depts": ["BCA", "BCOM", "BSC"]}, headers=auth)
    data = client.get("/api/backup", headers=auth).content
    before = client.get("/api/stats", headers=auth).json()
    students = client.get("/api/students", headers=auth).json()
    client.post("/api/students/bulk-delete", json={"ids": [s["id"] for s in students]}, headers=auth)
    assert client.get("/api/stats", headers=auth).json()["students"] == 0
    r = client.post("/api/restore", files={"file": ("b.json", data)}, headers=auth)
    assert r.status_code == 200, r.text
    after = client.get("/api/stats", headers=auth).json()
    assert after["students"] == before["students"] and after["slots"] == before["slots"]
    # New records still get fresh ids after a restore.
    ok = client.post("/api/rooms", json={"building": "X", "room_no": "1", "capacity": 10}, headers=auth)
    assert ok.status_code == 200
    bad = client.post("/api/restore", files={"file": ("b.json", json.dumps({"x": 1}).encode())}, headers=auth)
    assert bad.status_code == 400


def test_serial_gap_repair():
    anchors = [[100, 20], [200, 21], [300, 96], [400, 23], [500, 24], [700, 26]]
    out = importer._fill_serial_gaps(anchors)
    assert [a[1] for a in out] == [20, 21, 22, 23, 24, 25, 26]
    assert out[2][0] == pytest.approx(300)


@pytest.mark.parametrize("table", ["students", "rooms", "faculty", "exams"])
def test_filled_template_imports(client, auth, table):
    import datetime
    from openpyxl import load_workbook

    from app.templates_xlsx import TEMPLATES

    r = client.get(f"/api/import/template/{table}", headers=auth)
    assert r.status_code == 200
    wb = load_workbook(io.BytesIO(r.content))
    assert wb.sheetnames[1] == "Instructions"
    ws = wb.worksheets[0]
    cols = [c[0] for c in TEMPLATES[table]["cols"]]
    assert [c.value for c in ws[1]] == cols
    filled = {
        "students": [["26XYZ001", "Asha R", "BCA", 1, 2, "no"], ["26XYZ002", "Ravi K", "BCOM", 2, 1, None]],
        "rooms": [["Annexe", "A1", 24, "First floor"], ["Annexe", "A2", 30, None]],
        "faculty": [[None, "Dr. Zubair Quentin", "BCOM", "HOD", "M.Com"], ["T900", "Mr. S. Ram", "BCA", None, None]],
        "exams": [["ZZ101", "Statistics", "BSC", 1, datetime.date(2026, 12, 21), 1, datetime.time(9, 30), datetime.time(12, 30)],
                  ["ZZ102", "Accounts", "BCOM", 2, "22-12-2026", 2, None, None]],
    }[table]
    for n, row in enumerate(filled, start=2):
        for c, v in enumerate(row, start=1):
            ws.cell(row=n, column=c, value=v)
    buf = io.BytesIO()
    wb.save(buf)
    p = preview(client, auth, table, "filled.xlsx", buf.getvalue()).json()
    assert [c["field"] for c in p["columns"]] == cols
    assert len(p["rows"]) == 2
    rows = [dict(zip(cols, r["cells"])) for r in p["rows"]]
    out = client.post(f"/api/import/{table}/commit", json={"rows": rows, "dry_run": False}, headers=auth).json()
    assert out["inserted"] == 2 and out["errors"] == 0, out
