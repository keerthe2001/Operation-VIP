import { useCallback, useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, shiftLabel, timeRange } from "../api.js";
import { Alert, DeptTag, Empty } from "../components.jsx";

const BLANK = { subject_code: "", subject_name: "", dept: "", year: 1, exam_date: "", shift: 1, start_time: "", end_time: "" };

export default function Dashboard() {
  const [stats, setStats] = useState(null);
  const [exams, setExams] = useState([]);
  const [form, setForm] = useState(BLANK);
  const [editing, setEditing] = useState(null); // exam being edited, "new", or null
  const [msg, setMsg] = useState({});
  const formRef = useRef();

  const load = useCallback(() => {
    api.get("/stats").then(setStats).catch((e) => setMsg({ error: e.message }));
    api.get("/exams").then(setExams);
  }, []);
  useEffect(load, [load]);

  function startEdit(x) {
    setForm(Object.fromEntries(Object.keys(BLANK).map((k) => [k, x[k] ?? ""])));
    setEditing(x);
    setTimeout(() => formRef.current?.scrollIntoView({ behavior: "smooth", block: "center" }), 0);
  }

  async function save(e) {
    e.preventDefault();
    const body = { ...form, year: +form.year, shift: +form.shift };
    try {
      if (editing === "new") await api.post("/exams", body);
      else await api.put(`/exams/${editing.id}`, body);
      setMsg({ ok: editing === "new" ? "Exam added." : "Exam updated." });
      setForm(BLANK);
      setEditing(null);
      load();
    } catch (err) {
      setMsg({ error: err.message });
    }
  }

  async function removeExam(x) {
    if (!confirm(`Delete ${x.subject_code} on ${fmtDate(x.exam_date)}? Its seat allocations are removed too.`)) return;
    try {
      await api.del(`/exams/${x.id}`);
      setMsg({ ok: `${x.subject_code} deleted.` });
      load();
    } catch (err) {
      setMsg({ error: err.message });
    }
  }

  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });
  const cards = stats && [
    ["Students", stats.students, "/admin/data?tab=students", stats.ineligible ? `${stats.ineligible} not eligible` : null],
    ["Rooms", stats.rooms, "/admin/data?tab=rooms", `${stats.seats} seats`],
    ["Faculty", stats.faculty, "/admin/data?tab=faculty"],
    ["Exams", stats.exams, null, `${stats.slots.length} slot(s) allocated`],
  ];

  return (
    <>
      <header className="page-head row">
        <div>
          <p className="eyebrow">Admin</p>
          <h1>Dashboard</h1>
        </div>
        <Link to="/admin/allocate" className="btn btn-primary">Allocate a slot</Link>
      </header>

      <div className="stats">
        {cards?.map(([label, n, to, sub]) => {
          const body = (
            <>
              <span className="stat-label">{label}</span>
              <span className="stat-num">{n}</span>
              {sub && <span className="muted small">{sub}</span>}
            </>
          );
          return to ? (
            <Link key={label} to={to} className="card stat">{body}</Link>
          ) : (
            <div key={label} className="card stat">{body}</div>
          );
        })}
      </div>

      <Alert kind="error" onClose={() => setMsg({})}>{msg.error}</Alert>
      <Alert kind="success" onClose={() => setMsg({})}>{msg.ok}</Alert>

      {stats?.slots.length > 0 && (
        <section className="section">
          <h2>Allocated slots</h2>
          <div className="chips">
            {stats.slots.map((s) => (
              <Link key={`${s.date}-${s.shift}`} className="chip" to={`/admin/reports?date=${s.date}&shift=${s.shift}`}>
                <strong>{fmtDate(s.date)}</strong> · {shiftLabel(s.shift)}
                <span className="muted"> — {s.students} students, {s.rooms} rooms</span>
              </Link>
            ))}
          </div>
        </section>
      )}

      <section className="section">
        <div className="section-head">
          <h2>Exam schedule</h2>
          <button
            className="btn btn-secondary"
            onClick={() => {
              setForm(BLANK);
              setEditing(editing === "new" ? null : "new");
            }}
          >
            {editing === "new" ? "Cancel" : "+ Add exam"}
          </button>
        </div>

        {editing !== null && (
          <form ref={formRef} className="card form-grid" onSubmit={save}>
            <h3 className="form-title">{editing === "new" ? "Add exam" : `Edit ${editing.subject_code}`}</h3>
            <label className="field"><span>Subject code</span><input required value={form.subject_code} onChange={set("subject_code")} /></label>
            <label className="field span-2"><span>Subject name</span><input required value={form.subject_name} onChange={set("subject_name")} /></label>
            <label className="field"><span>Department</span><input required value={form.dept} onChange={set("dept")} placeholder="BCA" /></label>
            <label className="field"><span>Year</span><input required type="number" min="1" max="10" value={form.year} onChange={set("year")} /></label>
            <label className="field"><span>Date</span><input required type="date" value={form.exam_date} onChange={set("exam_date")} /></label>
            <label className="field"><span>Shift</span><input required type="number" min="1" max="10" value={form.shift} onChange={set("shift")} /></label>
            <label className="field"><span>Starts <em className="muted">(optional)</em></span><input type="time" value={form.start_time} onChange={set("start_time")} /></label>
            <label className="field"><span>Ends <em className="muted">(optional)</em></span><input type="time" value={form.end_time} onChange={set("end_time")} /></label>
            <div className="form-actions">
              <button className="btn btn-primary">{editing === "new" ? "Save exam" : "Save changes"}</button>
              <button type="button" className="btn btn-ghost" onClick={() => setEditing(null)}>Cancel</button>
            </div>
          </form>
        )}

        {exams.length === 0 ? (
          <Empty title="No exams yet" />
        ) : (
          <div className="table-wrap card flush">
            <table>
              <thead>
                <tr><th>Date</th><th>Shift</th><th>Time</th><th>Dept</th><th>Year</th><th>Code</th><th>Subject</th><th></th></tr>
              </thead>
              <tbody>
                {exams.map((x) => (
                  <tr key={x.id} className={editing?.id === x.id ? "row-editing" : ""}>
                    <td className="nowrap">{fmtDate(x.exam_date)}</td>
                    <td>{x.shift}</td>
                    <td className="nowrap">{timeRange(x.start_time, x.end_time) || <span className="muted">—</span>}</td>
                    <td><DeptTag dept={x.dept} /></td>
                    <td>{x.year}</td>
                    <td className="mono">{x.subject_code}</td>
                    <td>{x.subject_name}</td>
                    <td className="right nowrap">
                      <button className="btn btn-secondary btn-sm" onClick={() => startEdit(x)}>Edit</button>{" "}
                      <button className="btn btn-danger-ghost btn-sm" onClick={() => removeExam(x)}>Delete</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </>
  );
}
