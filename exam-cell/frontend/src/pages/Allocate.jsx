import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, shiftLabel, sortDepts } from "../api.js";
import { Alert, DeptTag, Empty } from "../components.jsx";

export default function Allocate() {
  const [exams, setExams] = useState([]);
  const [slots, setSlots] = useState([]);
  const [date, setDate] = useState("");
  const [shift, setShift] = useState("");
  const [depts, setDepts] = useState([]);
  const [result, setResult] = useState(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);

  const loadSlots = () => api.get("/slots").then(setSlots);
  useEffect(() => {
    api.get("/exams").then((list) => {
      setExams(list);
      if (list.length) {
        setDate(list[0].exam_date);
        setShift(String(list[0].shift));
      }
    });
    loadSlots();
  }, []);

  const dates = useMemo(() => [...new Set(exams.map((e) => e.exam_date))], [exams]);
  const shifts = useMemo(
    () => [...new Set(exams.filter((e) => e.exam_date === date).map((e) => String(e.shift)))].sort(),
    [exams, date]
  );
  const slotExams = exams.filter((e) => e.exam_date === date && String(e.shift) === shift);
  const slotDepts = sortDepts([...new Set(slotExams.map((e) => e.dept))]);
  const existing = slots.find((s) => s.date === date && String(s.shift) === shift);

  // Tick every department whenever the slot changes.
  const slotKey = `${date}|${shift}|${slotDepts.join(",")}`;
  useEffect(() => {
    setDepts(slotDepts);
    setResult(null);
    setError("");
    setNotice("");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [slotKey]);

  function pickDate(d) {
    setDate(d);
    const s = [...new Set(exams.filter((e) => e.exam_date === d).map((e) => String(e.shift)))].sort();
    if (!s.includes(shift)) setShift(s[0] || "");
  }

  const toggle = (d) => setDepts(depts.includes(d) ? depts.filter((x) => x !== d) : sortDepts([...depts, d]));

  async function run() {
    setBusy(true);
    setError("");
    setNotice("");
    setResult(null);
    try {
      setResult(await api.post("/allocate", { date, shift: +shift, depts }));
      loadSlots();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function clear() {
    if (!confirm(`Clear all seats and duties for ${fmtDate(date)}, ${shiftLabel(shift)}?`)) return;
    try {
      await api.del("/allocate", { date, shift });
      setResult(null);
      setNotice("Slot cleared.");
      loadSlots();
    } catch (e) {
      setError(e.message);
    }
  }

  return (
    <>
      <header className="page-head">
        <p className="eyebrow">Admin</p>
        <h1>Allocate rooms &amp; invigilators</h1>
        <p className="muted">
          Students are seated round robin across departments (BCA, BCOM, BSC…), filling rooms in order. One
          invigilator per room, spreading duties evenly.
        </p>
      </header>

      {exams.length === 0 ? (
        <Empty title="No exams scheduled">Add exams on the dashboard first.</Empty>
      ) : (
        <div className="card allocate-form">
          <div className="form-row">
            <label className="field">
              <span>Exam date</span>
              <select value={date} onChange={(e) => pickDate(e.target.value)}>
                {dates.map((d) => (
                  <option key={d} value={d}>{fmtDate(d)}</option>
                ))}
              </select>
            </label>
            <label className="field">
              <span>Shift</span>
              <select value={shift} onChange={(e) => setShift(e.target.value)}>
                {shifts.map((s) => (
                  <option key={s} value={s}>{shiftLabel(s)}</option>
                ))}
              </select>
            </label>
          </div>

          <fieldset className="dept-boxes">
            <legend>Departments</legend>
            {slotDepts.map((d) => (
              <label key={d} className={depts.includes(d) ? "dept-box on" : "dept-box"}>
                <input type="checkbox" checked={depts.includes(d)} onChange={() => toggle(d)} />
                <span className="dept-name">{d}</span>
                <span className="muted small">
                  {slotExams.filter((e) => e.dept === d).map((e) => `${e.subject_code} (Y${e.year})`).join(", ")}
                </span>
              </label>
            ))}
          </fieldset>

          {existing && (
            <Alert kind="info">
              This slot already has {existing.students} students seated in {existing.rooms} rooms. Allocating again
              replaces it.
            </Alert>
          )}

          <div className="form-actions">
            <button className="btn btn-primary" onClick={run} disabled={busy || !depts.length}>
              {busy ? "Allocating…" : "Allocate"}
            </button>
            {existing && (
              <button className="btn btn-danger-ghost" onClick={clear}>Clear slot</button>
            )}
          </div>
        </div>
      )}

      <Alert kind="error">{error}</Alert>
      <Alert kind="success">{notice}</Alert>

      {result && (
        <section className="section">
          <div className="result-banner">
            <div>
              <strong>{result.students}</strong> students placed in <strong>{result.rooms.length}</strong> rooms
              <span className="muted"> · {fmtDate(result.date)}, {shiftLabel(result.shift)}</span>
            </div>
            <Link className="btn btn-secondary" to={`/admin/reports?date=${result.date}&shift=${result.shift}`}>
              Open report
            </Link>
          </div>
          {result.warnings.length > 0 && (
            <Alert kind="warning">
              <strong>{result.warnings.length} warning(s)</strong>
              <ul className="warn-list">
                {result.warnings.map((w, i) => <li key={i}>{w}</li>)}
              </ul>
            </Alert>
          )}
          <div className="room-grid">
            {result.rooms.map((r) => (
              <div className="card room-card" key={`${r.building}-${r.room_no}`}>
                <div className="room-top">
                  <div>
                    <span className="muted small">{r.building}{r.floor && ` · ${r.floor}`}</span>
                    <strong className="room-no">Room {r.room_no}</strong>
                  </div>
                  <span className="pill">{r.filled}/{r.capacity}</span>
                </div>
                <div className="dept-bar" aria-hidden="true">
                  {Object.entries(r.by_dept).map(([d, n]) => (
                    <span key={d} className={`seg seg-${d.toLowerCase()}`} style={{ flex: n }} />
                  ))}
                </div>
                <div className="dept-counts">
                  {Object.entries(r.by_dept).map(([d, n]) => (
                    <span key={d}><DeptTag dept={d} /> {n}</span>
                  ))}
                </div>
                <div className="invig">
                  {r.invigilator ? (
                    <>
                      <span className="muted small">Invigilator</span>
                      <span>{r.invigilator.name} <span className="mono small">({r.invigilator.staff_code}, {r.invigilator.dept})</span></span>
                    </>
                  ) : (
                    <span className="text-warn">No invigilator</span>
                  )}
                </div>
              </div>
            ))}
          </div>
        </section>
      )}
    </>
  );
}
