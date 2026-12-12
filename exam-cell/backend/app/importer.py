"""Smart import: read CSV, Excel, PDF (text or scanned) and images into table rows,
then guess which column holds which field.

Pipeline
1. Read the file into *records*: rows of cells, each marked header / section / data.
   - CSV and Excel are already tables.
   - PDFs with a text layer give words with positions (pdfplumber).
   - Scanned PDFs and photos are cleaned (binarized, ruling lines removed) and read by
     Tesseract OCR, which also gives words with positions.
   Words are rebuilt into rows and columns: the header line fixes the columns, the table's
   ruling lines (or the serial-number column) fix where one row ends and the next begins.
2. Section headings such as "Department of Commerce" or "Shift 1" are carried down onto
   the rows beneath them, so a list grouped by department still imports its department.
3. Each column is matched to a field by its header words and, failing that, by what its
   values look like (register numbers, staff codes, small numbers...).

The result is a preview the admin checks and corrects before anything is saved.
"""

from __future__ import annotations

import csv
import difflib
import io
import re
import shutil
import subprocess
from dataclasses import dataclass, field

# ---------- field definitions ----------

FIELDS = {
    "students": [
        {"name": "reg_no", "label": "Register no.", "required": True},
        {"name": "name", "label": "Name", "required": True},
        {"name": "dept", "label": "Department", "required": True},
        {"name": "year", "label": "Year", "required": True},
        {"name": "shift", "label": "Shift", "required": True},
        {"name": "eligible", "label": "Eligible", "required": False},
    ],
    "rooms": [
        {"name": "building", "label": "Building", "required": True},
        {"name": "room_no", "label": "Room no.", "required": True},
        {"name": "capacity", "label": "Capacity", "required": True},
        {"name": "floor", "label": "Floor", "required": False},
    ],
    "faculty": [
        {"name": "staff_code", "label": "Staff code", "required": True},
        {"name": "name", "label": "Name", "required": True},
        {"name": "dept", "label": "Department", "required": True},
        {"name": "designation", "label": "Designation", "required": False},
        {"name": "qualification", "label": "Qualification", "required": False},
    ],
    "exams": [
        {"name": "subject_code", "label": "Subject code", "required": True},
        {"name": "subject_name", "label": "Subject name", "required": True},
        {"name": "dept", "label": "Department", "required": True},
        {"name": "year", "label": "Year", "required": True},
        {"name": "exam_date", "label": "Exam date", "required": True},
        {"name": "shift", "label": "Shift", "required": True},
        {"name": "start_time", "label": "Start time", "required": False},
        {"name": "end_time", "label": "End time", "required": False},
    ],
}

# Header words people use for each field (lower case, punctuation stripped).
SYNONYMS = {
    "reg_no": ["reg no", "register no", "register number", "registration no", "registration number", "reg number",
               "roll no", "roll number", "enrollment no", "enrolment no", "usn", "admission no", "reg", "regno"],
    "staff_code": ["staff code", "staff id", "staff no", "emp id", "emp code", "employee id", "employee code",
                   "employee no", "faculty id", "faculty code", "code", "id"],
    "name": ["name", "student name", "name of the student", "name of student", "faculty name", "name of the faculty",
             "name of faculty", "staff name", "name of the staff", "full name", "candidate name"],
    "dept": ["department", "dept", "course", "programme", "program", "branch", "class", "discipline", "major"],
    "year": ["year", "yr", "year of study", "study year", "class year"],
    "shift": ["shift", "session", "batch shift"],
    "eligible": ["eligible", "eligibility", "status", "allowed", "detained"],
    "building": ["building", "block", "bldg", "wing"],
    "room_no": ["room", "room no", "room number", "hall", "hall no", "hall number", "classroom", "class room", "lab"],
    "capacity": ["capacity", "seats", "seating capacity", "strength", "no of seats", "benches", "max students"],
    "floor": ["floor", "level", "storey"],
    "designation": ["designation", "post", "position", "role", "title", "rank"],
    "qualification": ["qualification", "qualifications", "degree", "degrees", "education"],
    "subject_code": ["subject code", "paper code", "course code", "code", "sub code"],
    "subject_name": ["subject", "subject name", "paper", "paper name", "course name", "title"],
    "exam_date": ["date", "exam date", "date of exam", "examination date"],
    "start_time": ["start", "start time", "from", "time from"],
    "end_time": ["end", "end time", "to", "time to"],
}
SERIAL = ["s no", "sno", "sl no", "slno", "serial no", "serial", "sr no", "no", "s n", "si no"]
SECTION_WORDS = re.compile(
    r"\b(department|dept|shift|block|floor|year|semester|sem|class|programme|program|course|section|batch|wing)\b",
    re.I,
)
TITLE_WORDS = re.compile(r"\b(list|staff|students?|faculty|teaching|details|college|university)\b", re.I)


def norm(s: str) -> str:
    s = (s or "").lower().replace("&", " and ")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def header_score(text: str, field_name: str) -> float:
    t = norm(text)
    if not t:
        return 0.0
    best = 0.0
    for syn in SYNONYMS.get(field_name, []):
        if t == syn:
            return 1.0
        if re.search(rf"\b{re.escape(syn)}\b", t):
            best = max(best, 0.85 if len(syn) > 3 else 0.6)
        best = max(best, difflib.SequenceMatcher(None, t, syn).ratio() * 0.8)
    return best


def is_serial_header(text: str) -> bool:
    t = norm(text)
    return t in SERIAL or difflib.get_close_matches(t, SERIAL, n=1, cutoff=0.8) != []


# ---------- value patterns (used when headers are missing or unclear) ----------

PATTERNS = {
    "reg_no": re.compile(r"^\d{2}[A-Z]{2,6}\d{2,5}$|^[A-Z]{2,5}\d{5,10}$"),
    "staff_code": re.compile(r"^[A-Z]{1,5}[-/]?\d{2,6}$"),
    "year": re.compile(r"^(1|2|3|4|5|I|II|III|IV|V)$"),
    "shift": re.compile(r"^(1|2|3|I|II|III)$"),
    "capacity": re.compile(r"^\d{1,4}$"),
    "exam_date": re.compile(r"^\d{4}-\d{2}-\d{2}$|^\d{1,2}[./-]\d{1,2}[./-]\d{2,4}$"),
    "start_time": re.compile(r"^\d{1,2}[:.]\d{2}\s*(am|pm)?$", re.I),
    "name": re.compile(r"^(?:(?:dr|mr|ms|mrs|prof|miss)\.?\s*)?[A-Za-z][A-Za-z .']{2,}$", re.I),
    "eligible": re.compile(r"^(yes|no|y|n|eligible|not eligible|detained|true|false)$", re.I),
}


def value_score(values: list[str], field_name: str) -> float:
    vals = [v.strip() for v in values if v and v.strip()][:60]
    if not vals:
        return 0.0
    pat = PATTERNS.get(field_name)
    if not pat:
        return 0.0
    hits = sum(1 for v in vals if pat.match(v.upper() if field_name in ("reg_no", "staff_code") else v))
    return hits / len(vals)


# ---------- records ----------


@dataclass
class Record:
    kind: str  # header | section | data
    cells: list[str]
    conf: list[float | None] = field(default_factory=list)
    page: int = 1


def clean_cell(s: str) -> str:
    s = (s or "").replace("—", "-").replace("–", "-")
    s = re.sub(r"\s+", " ", s).strip()
    s = re.sub(r"^[|_\-~:;,.'\"` ]+(?=\w)", "", s)  # stray marks OCR leaves at the edges
    s = re.sub(r"(?<=\w[.)])?[|_~` ]+$", "", s)
    return s.strip(" |_~")


def classify_tabular(rows: list[list[str]], table: str) -> list[Record]:
    """Mark header/section/data rows of an already-tabular source (CSV, Excel)."""
    out: list[Record] = []
    width = max((len(r) for r in rows), default=0)
    seen_header = False
    for raw in rows:
        cells = [clean_cell(str(c) if c is not None else "") for c in raw] + [""] * (width - len(raw))
        filled = [c for c in cells if c]
        if not filled:
            continue
        hits = sum(1 for c in filled if is_serial_header(c) or max(header_score(c, f["name"]) for f in FIELDS[table]) >= 0.8)
        numeric = any(re.fullmatch(r"[\d.,:/-]+", c) for c in filled)
        if len(filled) >= 2 and not numeric and hits >= max(2, len(filled) // 2):
            out.append(Record("header", cells))
            seen_header = True
            continue
        if len(filled) == 1 and (SECTION_WORDS.search(filled[0]) or (not seen_header and TITLE_WORDS.search(filled[0]))):
            out.append(Record("section", [filled[0]]))
            continue
        out.append(Record("data", cells))
    return out


def read_csv_rows(data: bytes) -> list[list[str]]:
    text = data.decode("utf-8-sig", errors="replace")
    try:
        dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    return [row for row in csv.reader(io.StringIO(text), dialect)]


def read_xlsx_rows(data: bytes) -> list[list[str]]:
    from openpyxl import load_workbook

    wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    rows: list[list[str]] = []
    for ws in wb.worksheets:
        if re.match(r"^\s*(instructions?|read ?me|help|notes?|lists?)\b", ws.title, re.I):
            continue  # guidance sheets, e.g. in the import templates
        for r in ws.iter_rows(values_only=True):
            cells = []
            for v in r:
                if v is None:
                    cells.append("")
                elif hasattr(v, "hour") and not hasattr(v, "year"):  # a time of day
                    cells.append(v.strftime("%H:%M"))
                elif hasattr(v, "strftime"):
                    cells.append(v.strftime("%Y-%m-%d") if not hasattr(v, "hour") or (v.hour, v.minute) == (0, 0) else v.strftime("%H:%M"))
                elif isinstance(v, float) and v.is_integer():
                    cells.append(str(int(v)))
                else:
                    cells.append(str(v))
            rows.append(cells)
    return rows


# ---------- words -> rows (PDF text layer and OCR) ----------
#
# A page arrives as words with boxes plus the table's ruling lines, each line stored as a
# segment with a polynomial (y = f(x) for horizontal lines, x = f(y) for vertical ones), so
# lines on a curved, photographed page are followed along their bend.
#
# 1. Straighten: every word is carried along the nearby horizontal lines to the left edge of
#    the table, giving a "row height" that is the same for all words on one printed row even
#    when the page is tilted or bowed.
# 2. Header lines (S.No | Name | Designation ...) fix the columns; vertical ruling lines, when
#    there are any, give the exact column edges.
# 3. Serial numbers (1, 2, 3 ...) anchor the rows: each word joins the row whose number is
#    nearest, so a name written over two lines stays one record. Missing numbers in a run are
#    filled in. Tables without serial numbers use the ruling lines, then one text line per row.
# 4. A line on its own that names a department, shift, block... becomes a section heading.


@dataclass
class Word:
    x0: float
    y0: float
    x1: float
    y1: float
    text: str
    conf: float = 100.0
    ry: float = 0.0  # straightened centre height

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2

    @property
    def h(self):
        return self.y1 - self.y0


@dataclass
class Seg:
    a0: float  # start along the line (x for horizontal, y for vertical)
    a1: float
    k: tuple  # polynomial coefficients, highest power first

    def at(self, a):
        v = 0.0
        for c in self.k:
            v = v * a + c
        return v

    def slope(self, a):
        n = len(self.k) - 1
        d = 0.0
        for i, c in enumerate(self.k[:-1]):
            d = d * a + c * (n - i)
        return d


def straighten(words: list[Word], hsegs: list[Seg], x_ref: float, line_h: float):
    """Carry each word along the local direction of the horizontal ruling lines to x_ref."""
    if not hsegs:
        for w in words:
            w.ry = w.cy
        return
    step = max(40.0, line_h * 2)

    def slope_at(x, y):
        best, bd = 0.0, None
        for s in hsegs:
            if s.a0 - step <= x <= s.a1 + step:
                d = abs(s.at(min(max(x, s.a0), s.a1)) - y)
                if bd is None or d < bd:
                    bd, best = d, s.slope(min(max(x, s.a0), s.a1))
        if bd is None or bd > line_h * 8:
            return 0.0
        return max(-0.2, min(0.2, best))

    for w in words:
        x, y = w.cx, w.cy
        while abs(x - x_ref) > 1:
            dx = max(-step, min(step, x_ref - x))
            y += slope_at(x, y) * dx
            x += dx
        w.ry = y


def group_lines(words: list[Word]) -> list[list[Word]]:
    """Cluster words into text lines by straightened height."""
    if not words:
        return []
    med_h = sorted(w.h for w in words)[len(words) // 2] or 1
    lines: list[list[Word]] = []
    for w in sorted(words, key=lambda w: w.ry):
        if lines and abs(w.ry - sum(x.ry for x in lines[-1]) / len(lines[-1])) < med_h * 0.6:
            lines[-1].append(w)
        else:
            lines.append([w])
    return [sorted(line, key=lambda w: w.x0) for line in lines]


def chunks(line: list[Word]) -> list[list[Word]]:
    """Split a line into phrases where the gap between words is wide."""
    if not line:
        return []
    med_h = sorted(w.h for w in line)[len(line) // 2] or 1
    out = [[line[0]]]
    for w in line[1:]:
        if w.x0 - out[-1][-1].x1 > med_h * 1.4:
            out.append([w])
        else:
            out[-1].append(w)
    return out


def text_of(ws: list[Word]) -> str:
    return " ".join(w.text for w in ws)


def _label_field(text: str, table: str):
    if is_serial_header(text):
        return "#serial", 1.0
    best = max(((header_score(text, f["name"]), f["name"]) for f in FIELDS[table]), default=(0, ""))
    return best[1], best[0]


def find_header(line: list[Word], table: str):
    """If this line is a column header, return its columns [(label, x0, x1, cx)]."""
    phrases = chunks(line)
    if len(phrases) < 2:
        return None
    cols, hits = [], 0
    if any(re.fullmatch(r"[\d.,:/-]+", text_of(ph).strip()) for ph in phrases):
        return None  # header labels are words; a bare number means a data row
    for ph in phrases:
        t = clean_cell(text_of(ph))
        _, score = _label_field(t, table)
        hits += score >= 0.7
        cols.append((t, ph[0].x0, ph[-1].x1, (ph[0].x0 + ph[-1].x1) / 2, False))
    if hits >= 2 and hits >= len(phrases) * 0.5:
        return cols
    return None


def _header_from_rules(line: list[Word], vsegs: list[Seg], med_h: float, table: str):
    """Columns of a header line taken from the vertical ruling lines around it: one column per
    gap between lines, labelled with the header words inside it. Robust when OCR misreads or
    splits a label, and it ignores marks in the page margin outside the table."""
    y = sum(w.cy for w in line) / len(line)
    xs = []
    for s in vsegs:
        if s.a0 - med_h * 2 <= y <= s.a1 + med_h * 2 and (s.a1 - s.a0) > med_h * 1.5:
            xs.append(s.at(min(max(y, s.a0), s.a1)))
    xs = _dedupe(xs, med_h * 1.5)
    if not xs:
        return None
    lo_w, hi_w = min(w.x0 for w in line) - 1, max(w.x1 for w in line) + 1
    edges = sorted(set([min(lo_w, xs[0] - 1)] + xs + [max(hi_w, xs[-1] + 1)]))
    cols = []
    for n, (left, right) in enumerate(zip(edges, edges[1:])):
        inside = [w for w in line if left <= w.cx < right]
        label = clean_cell(text_of(inside))
        boxed = 0 < n < len(edges) - 2  # a ruling line on both sides: a real column
        score = _label_field(label, table)[1] if label else 0
        cols.append([label, left, right, (left + right) / 2, True, boxed, score])
    if sum(1 for c in cols if c[6] >= 0.6) < 2:
        return None
    # Outside the outer lines only a recognised label counts (else it is margin or gutter).
    while cols and not cols[0][5] and cols[0][6] < 0.6:
        cols.pop(0)
    while cols and not cols[-1][5] and cols[-1][6] < 0.6:
        cols.pop()
    # Before the first known label keep at most one unlabeled column: a narrow one is the
    # serial-number column whose label OCR lost; wider strips are page gutter.
    first = next(k for k, c in enumerate(cols) if c[6] >= 0.6)
    cols = cols[max(0, first - 1):]
    total = cols[-1][2] - cols[0][1]
    if first >= 1 and cols[0][6] < 0.6 and (cols[0][2] - cols[0][1]) < total * 0.14:
        cols[0][0], cols[0][6] = "S.No", 1.0
    for c in cols:  # a misread label in a boxed column: fix it from the closest known label
        if c[0] and c[6] < 0.6:
            c[0] = _guess_label(c[0], table) or c[0]
    return [tuple(c[:5]) for c in cols]


def _guess_label(text: str, table: str):
    t = norm(text)
    best, score = None, 0.0
    for f in FIELDS[table]:
        for syn in SYNONYMS.get(f["name"], []) + [f["label"].lower()]:
            r = difflib.SequenceMatcher(None, t, syn).ratio()
            if r > score:
                best, score = f["label"], r
    for syn in SERIAL:
        r = difflib.SequenceMatcher(None, t, syn).ratio()
        if r > score:
            best, score = "S.No", r
    return best if score >= 0.5 else None


def _dedupe(vals, tol):
    out = []
    for v in sorted(vals):
        if not out or v - out[-1] > tol:
            out.append(v)
    return out


def _complete_header(cols, prev, table):
    """A header read badly by OCR may miss a column; borrow it from the last good header."""
    if not prev or len(cols) >= len(prev):
        return cols
    have = {_label_field(c[0], table)[0] for c in cols}
    extra = [p for p in prev if _label_field(p[0], table)[0] not in have
             and all(abs(p[3] - c[3]) > (p[2] - p[1]) / 2 + 20 for c in cols)]
    return sorted(cols + extra, key=lambda c: c[3])


NOISE_LINE = re.compile(r"scanned (with|by)|camscanner|oken ?scanner|adobe scan|^page \d+( of \d+)?$", re.I)
STRONG_SECTION = re.compile(r"\bdepartment\b|\bshift\s*[-:]?\s*(\d|i{1,3})\b|\bblock\b|\bsemester\b|\bfloor\b", re.I)


def _has_field_column(header, field_name, table):
    return bool(header) and any(_label_field(c[0], table)[0] == field_name for c in header)


SERIAL_TOKEN = re.compile(r"^\W*(\d{1,4})\W*$")


def _serial_value(text: str):
    m = SERIAL_TOKEN.match(text or "")
    return int(m.group(1)) if m else None


def layout_page(page: dict, table: str, prev_header=None, expect=1):
    words: list[Word] = page["words"]
    hsegs: list[Seg] = page.get("hsegs") or []
    vsegs: list[Seg] = page.get("vsegs") or []
    if not words:
        return [], prev_header, expect
    med_h = sorted(w.h for w in words)[len(words) // 2] or 10
    x_ref = min(w.x0 for w in words)
    straighten(words, hsegs, x_ref, med_h)
    lines = group_lines(words)

    # Header lines, section lines and the blocks between them.
    marks = []  # (line index, kind, payload)
    header = start_header = prev_header
    for i, ln in enumerate(lines):
        cols = find_header(ln, table)
        if cols:
            ruled = _header_from_rules(ln, vsegs, med_h, table) if vsegs else None
            cols = ruled or _complete_header(cols, prev_header, table)
            marks.append((i, "header", cols))
            prev_header = header = cols
            continue
        text = clean_cell(text_of(ln))
        if NOISE_LINE.search(text):
            marks.append((i, "skip", text))
            continue
        single = len(chunks(ln)) == 1
        no_serial = not any(_serial_value(w.text) is not None for w in ln[:2])
        if no_serial and (
            (single and (SECTION_WORDS.search(text) or TITLE_WORDS.search(text)))
            or (STRONG_SECTION.search(text) and not _has_field_column(header, "dept", table))
        ):
            marks.append((i, "section", text))

    if start_header:  # a header from the page before: its ruled edges belong to that page
        start_header = [tuple(c[:4]) + (False,) for c in start_header]
    header = start_header
    records: list[Record] = []
    mark_at = {i: (k, p) for i, k, p in marks}
    block: list[list[Word]] = []

    def flush():
        nonlocal block
        nonlocal expect
        if block and header:
            recs, expect = _block_rows(block, header, vsegs, hsegs, table, med_h, expect)
            records.extend(recs)
        elif block:
            for ln in block:  # text before any header: keep it as headings
                t = clean_cell(text_of(ln))
                if t:
                    records.append(Record("section", [t]))
        block = []

    for i, ln in enumerate(lines):
        if i in mark_at:
            flush()
            kind, payload = mark_at[i]
            if kind == "header":
                header = payload
                records.append(Record("header", [c[0] for c in payload]))
            elif kind == "skip":
                pass
            else:
                records.append(Record("section", [payload]))
        else:
            block.append(ln)
    flush()
    return records, prev_header, expect


def _col_bounds(header, vsegs, y, med_h):
    """Column edges at height y: vertical ruling lines where present, else midpoints."""
    centers = [c[3] for c in header]
    bounds = []
    for k in range(len(centers) - 1):
        lo, hi = header[k][2], header[k + 1][1]  # between the end of one label and start of the next
        mid = (centers[k] + centers[k + 1]) / 2
        best = None
        for s in vsegs:
            if s.a0 - med_h * 3 <= y <= s.a1 + med_h * 3:
                x = s.at(min(max(y, s.a0), s.a1))
                if centers[k] < x < centers[k + 1] and (best is None or abs(x - mid) < abs(best - mid)):
                    best = x
        if best is None:
            # No line: labels are usually centred over left-aligned text, so lean left.
            best = (lo + hi) / 2 if hi > lo else mid
            best = min(best, mid)
        bounds.append(best)
    return bounds


def _block_rows(block, header, vsegs, hsegs, table, med_h, expect=None) -> tuple[list[Record], int | None]:
    words = [w for ln in block for w in ln]
    ncol = len(header)
    ruled = len(header[0]) > 4 and header[0][4]
    serial_col = next((k for k, c in enumerate(header) if is_serial_header(c[0])), None)
    if ruled:  # marks outside the table's borders (page gutter, stamps) are not data
        lo, hi = header[0][1] - med_h, header[-1][2] + med_h
        words = [w for w in words if lo <= w.cx <= hi]

    def col_of(w):
        b = _col_bounds(header, vsegs, w.cy, med_h)
        k = sum(1 for x in b if w.cx > x)
        # A serial column holds only numbers: anything else belongs to the next column.
        if serial_col is not None and k == serial_col and _serial_value(w.text) is None and k + 1 < ncol:
            k += 1
        return k

    # Headings OCR could not separate from the table (tilted photos): a text line inside the
    # block that names a department and has no serial number is a heading, not row text.
    sections = []
    for ln in group_lines(words):
        text = text_of(ln)
        if _looks_like_heading(ln, text) and not any(_serial_value(w.text) is not None for w in ln):
            sections.append((sum(w.ry for w in ln) / len(ln), fix_heading(text)))
            ids = {id(w) for w in ln}
            words = [w for w in words if id(w) not in ids]

    cols = [col_of(w) for w in words]

    # Row anchors: the serial numbers.
    anchors = []
    if serial_col is not None:
        for w, k in zip(words, cols):
            v = _serial_value(w.text)
            if k == serial_col and v is not None:
                anchors.append([w.ry, v])
        anchors.sort()
        anchors = _fill_serial_gaps(anchors)
    if anchors:
        gaps = sorted(b[0] - a[0] for a, b in zip(anchors, anchors[1:]))
        pitch = gaps[len(gaps) // 2] if gaps else med_h * 3
        # Numbers OCR missed at the start of a block (e.g. "1" read as a stray mark).
        if expect is not None and 0 < anchors[0][1] - expect <= 3:
            top = min(w.ry for w in words)
            while anchors[0][1] > expect and anchors[0][0] - pitch > top - pitch * 0.25:
                anchors.insert(0, [anchors[0][0] - pitch, anchors[0][1] - 1])
        first, last = anchors[0][0], anchors[-1][0]
        rows = [[] for _ in anchors]
        for w, k in zip(words, cols):
            if w.ry < first - pitch * 0.9 or w.ry > last + max(pitch * 0.9, med_h * 2.5):
                continue  # page numbers, footers, stray marks beyond the table
            j = min(range(len(anchors)), key=lambda j: abs(anchors[j][0] - w.ry))
            rows[j].append((w, k))
    else:
        # No serial numbers: one row per band between ruling lines, else one per text line.
        rows = [[(w, col_of(w)) for w in ln if not ruled or w in words] for ln in block]
        rows = [r for r in rows if r]
        if hsegs and len(rows) > 1:
            rows = _merge_by_rules(rows, hsegs)

    out = []
    row_y = []
    for n, entry in enumerate(rows):
        cells = [[] for _ in range(ncol)]
        for w, k in entry:
            cells[min(k, ncol - 1)].append(w)
        texts = [clean_cell(" ".join(text_of(l) for l in group_lines(c))) for c in cells]
        if not any(t for k, t in enumerate(texts) if k != serial_col):
            continue
        if serial_col is not None and anchors:
            texts[serial_col] = str(anchors[n][1])  # numbers from the anchors repair OCR slips
        confs = [min((w.conf for w in c), default=None) for c in cells]
        out.append(Record("data", texts, confs))
        row_y.append(anchors[n][0] if anchors else min(w.ry for w, _ in entry))
    nxt = anchors[-1][1] + 1 if anchors else expect
    if sections:  # put the headings back between the rows, in page order
        items = [(y, 1, r) for y, r in zip(row_y, out)] + [(y, 0, Record("section", [t])) for y, t in sections]
        out = [r for _, _, r in sorted(items, key=lambda x: (x[0], x[1]))]
    return out, nxt


HEADING_WORDS = ("department", "shift", "semester", "programme")


def _looks_like_heading(line: list[Word], text: str) -> bool:
    if STRONG_SECTION.search(text):
        return True
    for w in line:
        t = re.sub(r"[^a-z]", "", w.text.lower())
        if len(t) >= 5 and any(difflib.SequenceMatcher(None, t, h).ratio() >= 0.75 for h in HEADING_WORDS):
            return True
    return False


def fix_heading(text: str) -> str:
    """Tidy OCR slips in a heading: 'Depart nent 0; Commerce' -> 'Department of Commerce'."""
    t = re.sub(r"\bDe?part\s*[mn]e?nt\b", "Department", text, flags=re.I)
    words = []
    for w in t.split():
        core = re.sub(r"[^A-Za-z]", "", w).lower()
        if core != "department" and len(core) >= 6 and difflib.SequenceMatcher(None, core, "department").ratio() >= 0.75:
            w = "Department"
        if w.lower() in ("0f", "0;", "o;", "of;", "0f;", "oj"):
            w = "of"
        words.append(w)
    t = " ".join(words)
    t = re.sub(r"^[^A-Za-z(]+", "", t)
    if t.count("(") > t.count(")"):
        t += ")"
    return clean_cell(t)


def _fill_serial_gaps(anchors):
    """Keep serial numbers that run in order; add rows for numbers OCR missed."""
    if not anchors:
        return anchors
    # Longest run of increasing numbers (drops misreads such as 96 among 23..30).
    n = len(anchors)
    prev = [-1] * n
    length = [1] * n
    for i in range(n):
        for j in range(i):
            if 0 < anchors[i][1] - anchors[j][1] <= (i - j) + 3 and length[j] + 1 > length[i]:
                length[i], prev[i] = length[j] + 1, j
    i = max(range(n), key=lambda i: length[i])
    best = []
    while i >= 0:
        best.append(anchors[i])
        i = prev[i]
    best.reverse()
    out = [list(best[0])]
    for a in best[1:]:
        gap = a[1] - out[-1][1]
        if 1 < gap <= 4:  # spread missing rows evenly between their neighbours
            y0, v0 = out[-1]
            for g in range(1, gap):
                out.append([y0 + (a[0] - y0) * g / gap, v0 + g])
        out.append(list(a))
    return out


def _merge_by_rules(rows, hsegs):
    def band(entry):
        if not entry:
            return None
        w = entry[0][0]
        return sum(1 for s in hsegs if s.a0 - 20 <= w.cx <= s.a1 + 20 and s.at(min(max(w.cx, s.a0), s.a1)) < w.cy)

    out, last = [], None
    for entry in rows:
        b = band(entry)
        if out and b is not None and b == last:
            out[-1].extend(entry)
        else:
            out.append(list(entry))
        last = b
    return out


def words_to_records(pages: list[dict], table: str) -> list[Record]:
    records: list[Record] = []
    header, expect = None, 1
    for pno, page in enumerate(pages, start=1):
        recs, header, expect = layout_page(page, table, header, expect)
        for r in recs:
            r.page = pno
        records.extend(recs)
    return records


# ---------- PDF and image reading ----------


def pdf_text_pages(data: bytes):
    import pdfplumber

    pages = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for p in pdf.pages:
            words = [Word(w["x0"], w["top"], w["x1"], w["bottom"], w["text"]) for w in p.extract_words()]
            hsegs = [Seg(e["x0"], e["x1"], (0.0, e["top"])) for e in p.horizontal_edges if e["x1"] - e["x0"] > 20]
            vsegs = [Seg(e["top"], e["bottom"], (0.0, e["x0"])) for e in p.vertical_edges if e["bottom"] - e["top"] > 8]
            pages.append({"words": words, "hsegs": hsegs, "vsegs": vsegs})
    return pages


def ocr_available() -> bool:
    return shutil.which("tesseract") is not None


def _segments(mask, horizontal: bool, min_len: float):
    import numpy as np
    import cv2

    n, lab, st, _ = cv2.connectedComponentsWithStats(mask, 8)
    segs = []
    for i in range(1, n):
        x, y, ww, hh, _a = st[i]
        length = ww if horizontal else hh
        if length < min_len:
            continue
        ys, xs = np.where(lab[y:y + hh, x:x + ww] == i)
        a, b = (xs + x, ys + y) if horizontal else (ys + y, xs + x)
        if len(a) > 4000:
            pick = np.linspace(0, len(a) - 1, 4000).astype(int)
            a, b = a[pick], b[pick]
        deg = 2 if length > min_len * 4 else 1
        k = tuple(float(c) for c in np.polyfit(a, b, deg))
        segs.append(Seg(float(a.min()), float(a.max()), k))
    return segs


def _column_cuts(vsegs: list[Seg], h: int, w: int):
    """Group vertical ruling lines into column edges; return per-row x of each edge."""
    import numpy as np

    groups: list[list[Seg]] = []
    for s in sorted(vsegs, key=lambda s: s.at((s.a0 + s.a1) / 2)):
        x = s.at((s.a0 + s.a1) / 2)
        if groups and abs(x - groups[-1][-1].at((groups[-1][-1].a0 + groups[-1][-1].a1) / 2)) < w * 0.03:
            groups[-1].append(s)
        else:
            groups.append([s])
    cuts, groups_kept = [], []
    covered = np.zeros(h, bool)
    ys = np.arange(h, dtype=float)
    for g in groups:
        if sum(s.a1 - s.a0 for s in g) < h * 0.12:
            continue  # stray short marks, not a column edge
        pts_y, pts_x = [], []
        for s in g:
            yy = np.linspace(s.a0, s.a1, 20)
            pts_y.extend(yy)
            pts_x.extend(s.at(v) for v in yy)
        order = np.argsort(pts_y)
        groups_kept.append(g)
        cuts.append(np.interp(ys, np.array(pts_y)[order], np.array(pts_x)[order]))
    # Rows where inner column lines run (outer borders often continue through headings).
    inner = groups_kept[1:-1] if len(groups_kept) > 2 else groups_kept
    for g in inner:
        for s in g:
            if s.a1 - s.a0 > h * 0.01:
                covered[max(0, int(s.a0) - 4): int(s.a1) + 4] = True
    return cuts, covered


def _tesseract_words(img, dx=0, dy=0, digits=False) -> list[Word]:
    import cv2

    ok, png = cv2.imencode(".png", img)
    extra = ["-c", "tessedit_char_whitelist=0123456789."] if digits else []
    proc = subprocess.run(
        ["tesseract", "stdin", "stdout", "--psm", "6", *extra, "tsv"],
        input=png.tobytes(), capture_output=True, timeout=240,
    )
    words = []
    for row in csv.DictReader(io.StringIO(proc.stdout.decode("utf-8", "replace")), delimiter="\t", quoting=csv.QUOTE_NONE):
        t = (row.get("text") or "").strip()
        try:
            conf = float(row.get("conf") or -1)
            x, y, ww, hh = (int(row[k]) for k in ("left", "top", "width", "height"))
        except (TypeError, ValueError):
            continue
        if t and conf >= 0:
            words.append(Word(x + dx, y + dy, x + ww + dx, y + hh + dy, t, conf))
    return words


def _merge_numbers(first: list[Word], digits: list[Word]) -> list[Word]:
    out = [x for x in first if _serial_value(x.text) is None and len(x.text) > 3]
    nums = [x for x in first if _serial_value(x.text) is not None]
    for d in digits:
        twin = next((x for x in nums if abs(x.cy - d.cy) < max(d.h, x.h) * 0.7), None)
        if twin is None:
            nums.append(d)
        elif len(str(_serial_value(d.text) or "")) > len(str(_serial_value(twin.text))):
            nums[nums.index(twin)] = d
    return out + nums


def ocr_image(pil_img) -> dict:
    """Clean a scanned page and OCR it: words with boxes plus the table's ruling lines.

    Each column of the table (found from its vertical ruling lines) is read on its own:
    a narrow strip keeps OCR's text lines straight even on a tilted or bowed photo."""
    import numpy as np
    import cv2

    gray = np.array(pil_img.convert("L"))
    h, w = gray.shape
    if w < 1800:  # small photos: upscale so letters are big enough for OCR
        f = 2400 / w
        gray = cv2.resize(gray, None, fx=f, fy=f, interpolation=cv2.INTER_CUBIC)
        h, w = gray.shape
    bw = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 41, 15)
    inv = 255 - bw
    horiz = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (w // 40, 1)))
    vert = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, h // 60)))
    hsegs = _segments(cv2.dilate(horiz, cv2.getStructuringElement(cv2.MORPH_RECT, (15, 3))), True, w * 0.06)
    vsegs = _segments(cv2.dilate(vert, cv2.getStructuringElement(cv2.MORPH_RECT, (3, 15))), False, h * 0.02)

    # Paint the ruling lines white on the grey image; OCR does its own thresholding, which
    # copes with shaded columns better than a fixed threshold.
    # Even out shading (book gutters, shadows) by dividing by the page background.
    bg = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (31, 31)))
    bg = cv2.GaussianBlur(bg, (31, 31), 0)
    page = np.clip(gray.astype(np.float32) / np.maximum(bg, 1) * 255, 0, 255).astype(np.uint8)
    lines = cv2.dilate(cv2.bitwise_or(horiz, vert), np.ones((7, 7), np.uint8), 1)
    page[lines > 0] = 255

    cuts, covered = _column_cuts(vsegs, h, w)
    words: list[Word] = []
    if not cuts:
        words = _tesseract_words(page)
    else:
        # Rows without column lines (titles, department headings across the table) are read
        # from the whole page so they are not cut into pieces.
        words = [x for x in _tesseract_words(page) if not covered[int(min(max(x.cy, 0), h - 1))]]
        xs = np.arange(w)[None, :]
        edges = [np.zeros(h)] + cuts + [np.full(h, float(w))]
        for left, right in zip(edges, edges[1:]):
            lo = int(max(0, left.min() - 2))
            hi = int(min(w, right.max() + 2))
            if hi - lo < 30:
                continue
            strip = page[:, lo:hi].copy()
            sx = xs[:, : hi - lo] + lo
            outside = (sx < left[:, None] + 4) | (sx > right[:, None] - 4)
            strip[outside] = 255
            rows = np.where((strip < 128).any(axis=1))[0]
            if len(rows) == 0:
                continue
            # Read the strip in pieces cut at row lines: OCR keeps lines straighter on a
            # short piece, and no text crosses a row line.
            mid = (lo + hi) / 2
            rule_ys = sorted(s.at(mid) for s in hsegs if s.a0 - 20 <= mid <= s.a1 + 20)
            pieces, start = [], max(0, rows[0] - 10)
            end_all = min(h, rows[-1] + 10)
            for ry in rule_ys:
                if ry - start >= 450 and ry < end_all - 150:
                    pieces.append((start, int(ry)))
                    start = int(ry)
            pieces.append((start, end_all))
            narrow = hi - lo < w * 0.12
            if narrow:  # numbers are short and far apart: one piece reads them best
                pieces = [(max(0, rows[0] - 10), end_all)]
            got = []
            for y0, y1 in pieces:
                got.extend(_tesseract_words(strip[y0:y1], lo, y0))
            numeric = [x for x in got if _serial_value(x.text) is not None]
            if narrow and len(numeric) >= max(3, len(got) * 0.3):
                # A narrow column of numbers (S.No): read again for digits only, and keep the
                # better reading of each number.
                again = []
                for y0, y1 in pieces:
                    again.extend(x for x in _tesseract_words(strip[y0:y1], lo, y0, digits=True) if x.text.strip("."))
                got = _merge_numbers(got, again)
            words.extend(x for x in got if covered[int(min(max(x.cy, 0), h - 1))])
    return {"words": _filter_noise(words), "hsegs": hsegs, "vsegs": vsegs}


def _filter_noise(words: list[Word]) -> list[Word]:
    if not words:
        return words
    hs = sorted(w.h for w in words if re.search(r"[A-Za-z0-9]", w.text))
    med = hs[len(hs) // 2] if hs else 1
    out = []
    for w in words:
        if not re.search(r"[A-Za-z0-9]", w.text):
            continue  # punctuation and line remains
        core = re.sub(r"\W", "", w.text)
        if not core.isdigit() and (w.conf < 35 or (w.conf < 60 and len(core) <= 3 and not re.match(r"^[A-Z]\.?$", w.text))):
            continue  # low-confidence specks and shading read as letters
        if w.h < med * 0.4 or w.h > med * 3:
            continue
        out.append(w)
    return out


def pdf_pages(data: bytes, use_ocr: str = "auto") -> tuple[list[dict], str]:
    """Text layer when the PDF has one; OCR for scans. Returns pages and the method used."""
    pages = pdf_text_pages(data)
    if use_ocr != "always" and sum(len(p["words"]) for p in pages) >= 20:
        return pages, "pdf-text"
    if not ocr_available():
        raise ImportProblem("This PDF is a scan (pictures of pages) and the OCR engine is not installed on the server.")
    import pypdfium2 as pdfium

    pdf = pdfium.PdfDocument(data)
    out = [ocr_image(pdf[i].render(scale=300 / 72).to_pil()) for i in range(min(len(pdf), 30))]
    return out, "pdf-ocr"


def image_pages(data: bytes) -> tuple[list[dict], str]:
    from PIL import Image, ImageOps

    if not ocr_available():
        raise ImportProblem("Reading photos needs the OCR engine, which is not installed on the server.")
    img = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
    return [ocr_image(img)], "image-ocr"


class ImportProblem(Exception):
    pass


# ---------- analysis: columns -> fields ----------


def read_records(data: bytes, filename: str, table: str) -> tuple[list[Record], str]:
    name = (filename or "").lower()
    if name.endswith((".xlsx", ".xlsm")) or data[:2] == b"PK":
        return classify_tabular(read_xlsx_rows(data), table), "excel"
    if name.endswith(".xls"):
        raise ImportProblem("Old .xls files are not supported. Open it in Excel and save as .xlsx or CSV.")
    if name.endswith(".pdf") or data[:4] == b"%PDF":
        pages, method = pdf_pages(data)
        return words_to_records(pages, table), method
    if name.endswith((".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp")):
        pages, method = image_pages(data)
        return words_to_records(pages, table), method
    return classify_tabular(read_csv_rows(data), table), "csv"


DEPT_HINTS = [
    (re.compile(r"comput\w*\s+applic|\bb\.?\s?c\.?\s?a\b|\bbca\b", re.I), "BCA"),
    (re.compile(r"commerce|\bb\.?\s?com\b|\bbcom\b", re.I), "BCOM"),
    (re.compile(r"\bb\.?\s?sc\b|\bbsc\b|\bscience\b|physics|chemistry|mathematics|maths", re.I), "BSC"),
]
STRIP_DEPT = re.compile(r"\b(pg|ug|and|research|department|dept|of|the|&)\b", re.I)


def suggest_code(text: str, known: list[str]) -> str:
    t = (text or "").strip()
    if not t:
        return ""
    if t.upper() in known:
        return t.upper()
    for pat, code in DEPT_HINTS:
        if pat.search(t):
            return code
    core = STRIP_DEPT.sub(" ", re.sub(r"\(.*?\)", " ", t))
    words = [w for w in re.findall(r"[A-Za-z]+", core)]
    if not words:
        return t.upper()[:10]
    if len(words) == 1:
        return words[0].upper()[:10]
    return "".join(w[0] for w in words).upper()[:10]


ROMAN = {"I": 1, "II": 2, "III": 3, "IV": 4, "V": 5}


def year_from_text(text: str):
    m = re.search(r"\b(I{1,3}|IV|V)\b(?=\s*(year|yr|b\.?|m\.?|bca|bcom|bsc|ba|ma|-|$))", text or "")
    if m:
        return ROMAN[m.group(1)]
    m = re.search(r"\b([1-5])\s*(st|nd|rd|th)?\s*(year|yr)\b", text or "", re.I)
    return int(m.group(1)) if m else None


def shift_from_text(text: str):
    m = re.search(r"\bshift\s*[-:]?\s*(\d|I{1,3})\b", text or "", re.I)
    if not m:
        return None
    v = m.group(1)
    return int(v) if v.isdigit() else ROMAN.get(v)


def analyze(records: list[Record], table: str, known_depts: list[str]) -> dict:
    fields = FIELDS[table]
    header = next((r for r in records if r.kind == "header"), None)
    data = [r for r in records if r.kind == "data"]
    width = max([len(header.cells) if header else 0] + [len(r.cells) for r in data] or [0])
    # Lists repeat their header row; use the clearest label seen for each column.
    from collections import Counter

    labels = [Counter() for _ in range(width)]
    for r in records:
        if r.kind == "header":
            for i, c in enumerate(r.cells[:width]):
                if c:
                    labels[i][c] += 1 + (_label_field(c, table)[1] >= 0.8)
    headers = [(lab.most_common(1)[0][0] if lab else "") or f"Column {i + 1}" for i, lab in enumerate(labels)]

    # Section context carried down onto data rows.
    rows, section, shift_ctx = [], "", None
    for r in records:
        if r.kind == "section":
            text = r.cells[0]
            s = shift_from_text(text)
            if s is not None and len(norm(text).split()) <= 3:
                shift_ctx = s
            elif SECTION_WORDS.search(text) or not TITLE_WORDS.search(text):
                section = text
            continue
        if r.kind != "data":
            continue
        cells = (r.cells + [""] * width)[:width]
        confs = ((r.conf or []) + [None] * width)[:width]
        rows.append({"cells": cells, "conf": confs, "section": section, "shift": shift_ctx})

    has_section = any(r["section"] for r in rows)
    has_shift = any(r["shift"] is not None for r in rows)

    # Score each column against each field.
    columns = []
    for i in range(width):
        vals = [r["cells"][i] for r in rows]
        serial = is_serial_header(headers[i]) or (
            sum(1 for v in vals if re.match(r"^\d{1,4}\.?$", v or "")) >= 0.8 * max(1, len([v for v in vals if v]))
            and _increasing(vals)
            and not header_score(headers[i], "capacity") and not header_score(headers[i], "year")
        )
        scores = {}
        for f in fields:
            hs = header_score(headers[i], f["name"]) if header else 0
            vs = value_score(vals, f["name"])
            scores[f["name"]] = max(hs, vs * 0.7) if header else vs
        columns.append({"index": i, "header": headers[i], "serial": serial, "scores": scores})

    # Greedy: best (column, field) pairs first, each field and column used once.
    pairs = sorted(
        ((c["scores"][f["name"]], c["index"], f["name"]) for c in columns if not c["serial"] for f in fields),
        reverse=True,
    )
    used_cols, used_fields, mapping = set(), set(), {}
    for score, ci, fname in pairs:
        if score < 0.45 or ci in used_cols or fname in used_fields:
            continue
        mapping[ci] = fname
        used_cols.add(ci)
        used_fields.add(fname)

    out_cols = [
        {
            "index": c["index"],
            "header": c["header"],
            "field": mapping.get(c["index"], ""),
            "confidence": round(c["scores"].get(mapping.get(c["index"], ""), 0), 2),
            "serial": c["serial"],
        }
        for c in columns
    ]

    # Where values for missing fields can come from.
    suggestions = {}
    names = {f["name"] for f in fields}
    if "dept" in names and "dept" not in used_fields and has_section:
        suggestions["dept"] = "section"
    if "shift" in names and "shift" not in used_fields and has_shift:
        suggestions["shift"] = "heading-shift"
    if "year" in names and "year" not in used_fields and has_section and any(year_from_text(r["section"]) for r in rows):
        suggestions["year"] = "section-year"
    if table == "students" and "dept" not in used_fields and "dept" not in suggestions and "reg_no" in used_fields:
        suggestions["dept"] = "from-reg-no"
    if table == "faculty" and "staff_code" not in used_fields:
        suggestions["staff_code"] = "generate"

    # Department mapping: each distinct department text -> a short code.
    dept_texts = []
    if "dept" in used_fields:
        ci = next(k for k, v in mapping.items() if v == "dept")
        dept_texts = [r["cells"][ci] for r in rows]
    elif suggestions.get("dept") == "section":
        dept_texts = [r["section"] for r in rows]
    distinct = list(dict.fromkeys(t for t in dept_texts if t))
    dept_map = [{"text": t, "code": suggest_code(t, known_depts), "count": dept_texts.count(t)} for t in distinct]

    low_conf = sum(1 for r in rows for c in r["conf"] if c is not None and c < 60)
    return {
        "fields": fields,
        "columns": out_cols,
        "rows": [
            {
                "cells": r["cells"],
                "low": [i for i, c in enumerate(r["conf"]) if c is not None and c < 60],
                "section": r["section"],
                "shift": r["shift"],
                "section_year": year_from_text(r["section"]) if r["section"] else None,
            }
            for r in rows
        ],
        "has_section": has_section,
        "has_shift": has_shift,
        "suggestions": suggestions,
        "dept_map": dept_map,
        "low_confidence_cells": low_conf,
    }


def _increasing(vals: list[str]) -> bool:
    nums = [int(v.rstrip(".")) for v in vals if re.match(r"^\d{1,4}\.?$", v or "")]
    if len(nums) < 3:
        return False
    ups = sum(1 for a, b in zip(nums, nums[1:]) if b > a)
    return ups >= 0.7 * (len(nums) - 1)
