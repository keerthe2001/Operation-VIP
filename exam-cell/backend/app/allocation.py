"""Seat and invigilator allocation for one exam slot (date + shift).

Pure functions over plain objects so the rules can be tested without a database.
"""

from collections import defaultdict
from dataclasses import dataclass, field

DEPT_ORDER = ["BCA", "BCOM", "BSC"]


def dept_sort_key(dept: str):
    return (DEPT_ORDER.index(dept), "") if dept in DEPT_ORDER else (len(DEPT_ORDER), dept)


class AllocationError(Exception):
    pass


@dataclass
class Seat:
    room: object
    seat_no: int
    student: object
    exam: object


@dataclass
class Plan:
    seats: list[Seat] = field(default_factory=list)
    invigilators: dict = field(default_factory=dict)  # room.id -> faculty
    rooms_used: list = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def assign_exams(exams, students):
    """Map each student to the one exam they sit in this slot.

    A student matches an exam on dept, year and shift. When a student matches two
    exams, the first (by dept order, year, subject code) is kept and a clash warning
    is raised.
    """
    warnings = []
    chosen = {}  # student.id -> (student, exam)
    ordered = sorted(exams, key=lambda e: (dept_sort_key(e.dept), e.year, e.subject_code, e.id))
    for exam in ordered:
        for s in students:
            if s.dept != exam.dept or s.year != exam.year or s.shift != exam.shift:
                continue
            if s.id in chosen:
                kept = chosen[s.id][1]
                warnings.append(
                    f"Clash: {s.reg_no} has {kept.subject_code} and {exam.subject_code} "
                    f"in the same slot. Kept {kept.subject_code}."
                )
                continue
            chosen[s.id] = (s, exam)
    return list(chosen.values()), warnings


def round_robin(pairs):
    """Interleave (student, exam) pairs across departments: BCA, BCOM, BSC, BCA...

    Within a department students are sorted by reg_no.
    """
    by_dept = defaultdict(list)
    for s, e in pairs:
        by_dept[s.dept].append((s, e))
    queues = [sorted(by_dept[d], key=lambda p: p[0].reg_no) for d in sorted(by_dept, key=dept_sort_key)]
    out = []
    i = 0
    while any(queues):
        q = queues[i % len(queues)]
        if q:
            out.append(q.pop(0))
        i += 1
    return out


def pick_invigilators(rooms_used, room_depts, faculty, duty_counts):
    """One invigilator per room.

    Fewest total duties first; among those, prefer faculty whose dept is not sitting
    in the room; then staff_code. Each faculty member gets at most one room per slot.
    """
    counts = dict(duty_counts)
    taken = set()
    result = {}
    for room in rooms_used:
        candidates = [f for f in faculty if f.id not in taken]
        if not candidates:
            break
        best = min(
            candidates,
            key=lambda f: (counts.get(f.id, 0), f.dept in room_depts[room.id], f.staff_code),
        )
        result[room.id] = best
        taken.add(best.id)
        counts[best.id] = counts.get(best.id, 0) + 1
    return result


def plan_slot(exams, students, rooms, faculty, duty_counts) -> Plan:
    plan = Plan()
    pairs, plan.warnings = assign_exams(exams, students)
    if not pairs:
        raise AllocationError("No students are taking the selected exams in this slot.")

    total_seats = sum(r.capacity for r in rooms)
    if total_seats < len(pairs):
        raise AllocationError(
            f"Not enough seats: {len(pairs)} students but only {total_seats} seats in "
            f"{len(rooms)} rooms. Nothing was saved."
        )

    queue = round_robin(pairs)
    room_depts = defaultdict(set)
    pos = 0
    for room in rooms:
        if pos >= len(queue):
            break
        take = queue[pos : pos + room.capacity]
        for i, (s, e) in enumerate(take, start=1):
            plan.seats.append(Seat(room=room, seat_no=i, student=s, exam=e))
            room_depts[room.id].add(s.dept)
        plan.rooms_used.append(room)
        pos += len(take)

    plan.invigilators = pick_invigilators(plan.rooms_used, room_depts, faculty, duty_counts)
    missing = len(plan.rooms_used) - len(plan.invigilators)
    if missing:
        plan.warnings.append(
            f"Not enough faculty: {missing} room(s) have no invigilator "
            f"({len(faculty)} faculty for {len(plan.rooms_used)} rooms)."
        )
    return plan
