"""Excel templates people fill in and bring back to the import wizard.

Each workbook has a data sheet (headers only, with drop-downs and checks) and an
"Instructions" sheet that the importer skips."""

from __future__ import annotations

import io

from openpyxl import Workbook
from openpyxl.comments import Comment
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

NAVY, GOLD, SOFT = "13294B", "C8962E", "F6ECD7"
DEPTS = ["BCA", "BCOM", "BSC"]
ROWS = 1000  # rows prepared with drop-downs and formats

# column: (heading, required, width, help text, example, rule)
# rule: ("list", [...]) | ("whole", lo, hi) | ("text",) | ("date",) | ("time",) | None
TEMPLATES = {
    "students": {
        "title": "Students",
        "file": "Students_Template.xlsx",
        "cols": [
            ("reg_no", True, 16, "Register number, unique for each student.", "26BCA001", ("text",)),
            ("name", True, 28, "Student's full name.", "Asha R", None),
            ("dept", True, 10, "Department code. Pick from the list or type another code.", "BCA", ("list", DEPTS)),
            ("year", True, 8, "Year of study: 1, 2, 3 …", 1, ("whole", 1, 6)),
            ("shift", True, 8, "College shift: 1 or 2.", 1, ("whole", 1, 3)),
            ("eligible", False, 10, "yes or no. 'no' = not seated in exams (e.g. attendance shortage). Blank means yes.", "yes", ("list", ["yes", "no"])),
        ],
    },
    "rooms": {
        "title": "Rooms",
        "file": "Rooms_Template.xlsx",
        "cols": [
            ("building", True, 20, "Building or block name.", "Main Block", None),
            ("room_no", True, 12, "Room / hall number. Building + room number must be unique.", "101", ("text",)),
            ("capacity", True, 10, "Number of exam seats in the room.", 30, ("whole", 1, 1000)),
            ("floor", False, 16, "Floor, shown on seat slips (optional).", "Ground floor", ("list", ["Ground floor", "First floor", "Second floor", "Third floor"])),
        ],
    },
    "faculty": {
        "title": "Staff",
        "file": "Staff_Template.xlsx",
        "cols": [
            ("staff_code", True, 14, "Staff code, unique. Leave blank to have codes created (FAC001, FAC002 …); staff already in the system are matched by name.", "FAC001", ("text",)),
            ("name", True, 28, "Full name with title.", "Dr. K. Priya", None),
            ("dept", True, 10, "Department code. Pick from the list or type another code.", "BCOM", ("list", DEPTS)),
            ("designation", False, 24, "Designation (optional).", "Assistant Professor", ("list", ["Principal", "Vice Principal", "HOD", "Professor", "Associate Professor", "Assistant Professor", "Guest Lecturer"])),
            ("qualification", False, 28, "Qualifications (optional).", "M.Com., M.Phil., Ph.D.", None),
        ],
    },
    "exams": {
        "title": "Exams",
        "file": "Exams_Template.xlsx",
        "cols": [
            ("subject_code", True, 14, "Subject / paper code.", "BCA101", ("text",)),
            ("subject_name", True, 30, "Subject name.", "Programming in C", None),
            ("dept", True, 10, "Department sitting this paper.", "BCA", ("list", DEPTS)),
            ("year", True, 8, "Year sitting this paper.", 1, ("whole", 1, 6)),
            ("exam_date", True, 13, "Exam date (DD-MM-YYYY or a date cell).", "15-12-2026", ("date",)),
            ("shift", True, 8, "Exam session / shift: 1 or 2.", 1, ("whole", 1, 3)),
            ("start_time", False, 11, "Start time, e.g. 09:30 (optional).", "09:30", ("time",)),
            ("end_time", False, 11, "End time, e.g. 12:30 (optional).", "12:30", ("time",)),
        ],
    },
}


def build_template(table: str, college: str = "") -> bytes:
    spec = TEMPLATES[table]
    wb = Workbook()
    ws = wb.active
    ws.title = spec["title"]
    thin = Side(style="thin", color="C9D2DE")

    for i, (name, required, width, help_text, _ex, rule) in enumerate(spec["cols"], start=1):
        c = ws.cell(row=1, column=i, value=name)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=NAVY if required else "5D6B7F")
        c.alignment = Alignment(horizontal="center", vertical="center")
        c.border = Border(bottom=Side(style="medium", color=GOLD))
        c.comment = Comment(("Required. " if required else "Optional. ") + help_text, "Exam Cell", width=260, height=110)
        col = get_column_letter(i)
        ws.column_dimensions[col].width = width
        rng = f"{col}2:{col}{ROWS + 1}"
        if rule:
            kind = rule[0]
            if kind == "list":
                dv = DataValidation(type="list", formula1='"' + ",".join(rule[1]) + '"', allow_blank=True)
                dv.errorStyle = "warning"  # other values are still allowed
                dv.error = "Not in the list. Keep it anyway?"
            elif kind == "whole":
                dv = DataValidation(type="whole", operator="between", formula1=str(rule[1]), formula2=str(rule[2]), allow_blank=True)
                dv.error = f"Enter a whole number from {rule[1]} to {rule[2]}."
            elif kind == "date":
                dv = None
                for r in range(2, ROWS + 2):
                    ws.cell(row=r, column=i).number_format = "DD-MM-YYYY"
            elif kind == "time":
                dv = None
                for r in range(2, ROWS + 2):
                    ws.cell(row=r, column=i).number_format = "HH:MM"
            else:  # text: keep leading zeros and codes as typed
                dv = None
                for r in range(2, ROWS + 2):
                    ws.cell(row=r, column=i).number_format = "@"
            if dv is not None:
                dv.prompt = help_text
                dv.showInputMessage = True
                dv.showErrorMessage = True
                ws.add_data_validation(dv)
                dv.add(rng)
        for r in range(2, ROWS + 2):
            ws.cell(row=r, column=i).border = Border(bottom=thin)
    ws.freeze_panes = "A2"
    ws.row_dimensions[1].height = 22

    # Instructions sheet (skipped by the importer).
    info = wb.create_sheet("Instructions")
    info.column_dimensions["A"].width = 16
    info.column_dimensions["B"].width = 12
    info.column_dimensions["C"].width = 70
    info.column_dimensions["D"].width = 22
    title = f"{college + ' – ' if college else ''}{spec['title']} import template"
    info["A1"] = title
    info["A1"].font = Font(bold=True, size=14, color=NAVY)
    steps = [
        f"1. Fill one row per {spec['title'].lower().rstrip('s')} on the '{spec['title']}' sheet, starting in row 2. Do not change the headings in row 1.",
        "2. Dark headings are required; grey headings are optional and may be left empty.",
        "3. Hover over a heading for help. Cells with a drop-down accept other values too.",
        "4. In the exam cell site: Admin → Manage data → choose the tab → Import file… → choose this file.",
        "5. Check the preview, press Check, then Import. Rows that already exist are updated, not duplicated.",
    ]
    for n, s in enumerate(steps, start=3):
        info.cell(row=n, column=1, value=s)
        info.merge_cells(start_row=n, start_column=1, end_row=n, end_column=4)
    head = len(steps) + 4
    for i, h in enumerate(["Column", "Required", "What to enter", "Example"], start=1):
        c = info.cell(row=head, column=i, value=h)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor=NAVY)
    for n, (name, required, _w, help_text, example, _rule) in enumerate(spec["cols"], start=head + 1):
        info.cell(row=n, column=1, value=name).font = Font(bold=True)
        info.cell(row=n, column=2, value="Yes" if required else "No")
        info.cell(row=n, column=3, value=help_text).alignment = Alignment(wrap_text=True, vertical="top")
        info.cell(row=n, column=4, value=example)
        if n % 2:
            for col in range(1, 5):
                info.cell(row=n, column=col).fill = PatternFill("solid", fgColor=SOFT)

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
