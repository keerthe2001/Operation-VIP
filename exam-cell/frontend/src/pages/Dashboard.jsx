import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtDate, shiftLabel } from "../api.js";
import { Alert, DeptTag, Empty } from "../components.jsx";

const BLANK = { subject_code: "", subject_name: "", dept: "", year: 1, exam_date: "", shift: 1 };

export default function Dashboard() {
  const [stats, setStats] = useState(null);
  const [exams, setExams] = useState([]);
  const [form, setForm] = useState(BLANK);
  const [showForm, setShowForm] = useState(false);
  const [msg, setMsg] = useState({});

  const load = useCallback(() => {
    api.get("/stats").then(setStats).catch((e) => setMsg({ error: e.message }));
    api.get("/exams").then(setExams);
  }, []);
  useEffect(load, [load]);

  async function addExam(e) {
    e.preventDefault();
    try {
      await api.post("/exams", { ...form, year: +form.year, shift: +form.shift });
      setForm(BLANK);
      setShowForm(false);
      setMsg({ ok: "Exam added." });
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
    ["Students", stats.students, "/admin/data?tab=students"],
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
          <button className="btn btn-secondary" onClick={() => setShowForm(!showForm)}>
            {showForm ? "Cancel" : "+ Add exam"}
          </button>
        </div>

        {showForm && (
          <form className="card form-grid" onSubmit={addExam}>
            <label className="field"><span>Subject code</span><input required value={form.subject_code} onChange={set("subject_code")} /></label>
            <label className="field span-2"><span>Subject name</span><input required value={form.subject_name} onChange={set("subject_name")} /></label>
            <label className="field"><span>Department</span><input required value={form.dept} onChange={set("dept")} placeholder="BCA" /></label>
            <label className="field"><span>Year</span><input required type="number" min="1" max="10" value={form.year} onChange={set("year")} /></label>
            <label className="field"><span>Date</span><input required type="date" value={form.exam_date} onChange={set("exam_date")} /></label>
            <label className="field"><span>Shift</span><input required type="number" min="1" max="10" value={form.shift} onChange={set("shift")} /></label>
            <div className="form-actions"><button className="btn btn-primary">Save exam</button></div>
          </form>
        )}

        {exams.length === 0 ? (
          <Empty title="No exams yet" />
        ) : (
          <div className="table-wrap card flush">
            <table>
              <thead>
                <tr><th>Date</th><th>Shift</th><th>Dept</th><th>Year</th><th>Code</th><th>Subject</th><th></th></tr>
              </thead>
              <tbody>
                {exams.map((x) => (
                  <tr key={x.id}>
                    <td>{fmtDate(x.exam_date)}</td>
                    <td>{x.shift}</td>
                    <td><DeptTag dept={x.dept} /></td>
                    <td>{x.year}</td>
                    <td className="mono">{x.subject_code}</td>
                    <td>{x.subject_name}</td>
                    <td className="right">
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
