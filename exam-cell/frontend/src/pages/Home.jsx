import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, fmtDate, shiftLabel, useSettings } from "../api.js";
import { DeptTag, Empty } from "../components.jsx";

function QuickLookup({ title, text, placeholder, to, icon }) {
  const [value, setValue] = useState("");
  const nav = useNavigate();
  return (
    <form
      className="card lookup-card"
      onSubmit={(e) => {
        e.preventDefault();
        if (value.trim()) nav(`${to}?q=${encodeURIComponent(value.trim())}`);
      }}
    >
      <div className="lookup-icon" aria-hidden="true">{icon}</div>
      <h2>{title}</h2>
      <p className="muted">{text}</p>
      <div className="search-box">
        <input
          aria-label={placeholder}
          placeholder={placeholder}
          value={value}
          onChange={(e) => setValue(e.target.value)}
          autoCapitalize="characters"
          spellCheck={false}
        />
        <button className="btn btn-primary" disabled={!value.trim()}>Find</button>
      </div>
    </form>
  );
}

export default function Home() {
  const brand = useSettings();
  const [exams, setExams] = useState(null);
  useEffect(() => {
    api.get("/exams").then(setExams).catch(() => setExams([]));
  }, []);

  const slots = {};
  for (const e of exams || []) (slots[`${e.exam_date}|${e.shift}`] ||= []).push(e);

  return (
    <>
      <section className="hero">
        <div className="container hero-inner">
          <p className="eyebrow">{brand.exam_cell_name}</p>
          <h1>Find your exam hall, seat and duty in seconds.</h1>
          <p className="hero-sub">
            Seating plans and invigilation duties for every exam session at {brand.college_name},
            published by the exam cell.
          </p>
        </div>
      </section>

      <section className="container lookup-grid">
        <QuickLookup
          title="Students"
          text="Enter your register number to see your date, room and seat."
          placeholder="e.g. 26BCA001"
          to="/student"
          icon="🎓"
        />
        <QuickLookup
          title="Faculty"
          text="Enter your staff code to see your invigilation duties."
          placeholder="e.g. ST001"
          to="/faculty"
          icon="📋"
        />
      </section>

      <section className="container section">
        <div className="section-head">
          <h2>Exam schedule</h2>
          <Link to="/admin" className="link">Exam cell login →</Link>
        </div>
        {exams === null ? (
          <p className="muted">Loading…</p>
        ) : exams.length === 0 ? (
          <Empty title="No exams scheduled yet" />
        ) : (
          <div className="schedule">
            {Object.entries(slots).map(([key, list]) => {
              const [d, s] = key.split("|");
              return (
                <div className="card schedule-slot" key={key}>
                  <div className="slot-date">
                    <strong>{fmtDate(d)}</strong>
                    <span className="pill">{shiftLabel(s)}</span>
                  </div>
                  <ul>
                    {list.map((e) => (
                      <li key={e.id}>
                        <DeptTag dept={e.dept} />
                        <span className="mono">{e.subject_code}</span>
                        <span>{e.subject_name}</span>
                        <span className="muted small">Year {e.year}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              );
            })}
          </div>
        )}
      </section>
    </>
  );
}
