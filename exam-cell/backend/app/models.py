from datetime import date, datetime

from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, func, true
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


class Student(Base):
    __tablename__ = "students"
    id: Mapped[int] = mapped_column(primary_key=True)
    reg_no: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(100))
    dept: Mapped[str] = mapped_column(String(20), index=True)
    year: Mapped[int] = mapped_column(Integer)
    shift: Mapped[int] = mapped_column(Integer)
    # Students who are not eligible (e.g. attendance shortage) are never seated.
    eligible: Mapped[bool] = mapped_column(Boolean, default=True, server_default=true())


class Room(Base):
    __tablename__ = "rooms"
    __table_args__ = (UniqueConstraint("building", "room_no"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    building: Mapped[str] = mapped_column(String(60))
    room_no: Mapped[str] = mapped_column(String(20))
    capacity: Mapped[int] = mapped_column(Integer)
    floor: Mapped[str] = mapped_column(String(30), default="", server_default="")


class Faculty(Base):
    __tablename__ = "faculty"
    id: Mapped[int] = mapped_column(primary_key=True)
    staff_code: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(100))
    dept: Mapped[str] = mapped_column(String(20))
    designation: Mapped[str] = mapped_column(String(100), default="", server_default="")
    qualification: Mapped[str] = mapped_column(String(150), default="", server_default="")


class Exam(Base):
    __tablename__ = "exams"
    id: Mapped[int] = mapped_column(primary_key=True)
    subject_code: Mapped[str] = mapped_column(String(30))
    subject_name: Mapped[str] = mapped_column(String(150))
    dept: Mapped[str] = mapped_column(String(20))
    year: Mapped[int] = mapped_column(Integer)
    exam_date: Mapped[date] = mapped_column(Date, index=True)
    shift: Mapped[int] = mapped_column(Integer)
    start_time: Mapped[str] = mapped_column(String(5), default="", server_default="")  # "HH:MM"
    end_time: Mapped[str] = mapped_column(String(5), default="", server_default="")


class Allocation(Base):
    __tablename__ = "allocations"
    __table_args__ = (
        UniqueConstraint("student_id", "exam_date", "shift"),
        UniqueConstraint("room_id", "exam_date", "shift", "seat_no"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    exam_id: Mapped[int] = mapped_column(ForeignKey("exams.id", ondelete="CASCADE"))
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id", ondelete="CASCADE"))
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"))
    seat_no: Mapped[int] = mapped_column(Integer)
    exam_date: Mapped[date] = mapped_column(Date, index=True)
    shift: Mapped[int] = mapped_column(Integer)

    exam: Mapped[Exam] = relationship(lazy="joined")
    student: Mapped[Student] = relationship(lazy="joined")
    room: Mapped[Room] = relationship(lazy="joined")


class Invigilation(Base):
    __tablename__ = "invigilations"
    __table_args__ = (
        UniqueConstraint("faculty_id", "exam_date", "shift"),
        UniqueConstraint("room_id", "exam_date", "shift"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    faculty_id: Mapped[int] = mapped_column(ForeignKey("faculty.id", ondelete="CASCADE"))
    room_id: Mapped[int] = mapped_column(ForeignKey("rooms.id", ondelete="CASCADE"))
    exam_date: Mapped[date] = mapped_column(Date, index=True)
    shift: Mapped[int] = mapped_column(Integer)

    faculty: Mapped[Faculty] = relationship(lazy="joined")
    room: Mapped[Room] = relationship(lazy="joined")


class Setting(Base):
    """Key/value settings changed from the admin settings page (password hash, branding...)."""

    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(60), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class ActivityLog(Base):
    __tablename__ = "activity_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    action: Mapped[str] = mapped_column(String(60))
    detail: Mapped[str] = mapped_column(Text, default="")
