import { useEffect, useRef, useState } from "react";
import { api, auth, loadSettings } from "../api.js";
import { Alert } from "../components.jsx";

function Section({ title, sub, children }) {
  return (
    <section className="card settings-card">
      <h2>{title}</h2>
      {sub && <p className="muted small">{sub}</p>}
      {children}
    </section>
  );
}

function fmtWhen(iso) {
  if (!iso) return "";
  const d = new Date(iso.endsWith("Z") || iso.includes("+") ? iso : `${iso}Z`);
  return d.toLocaleString("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" });
}

export default function Settings() {
  const [s, setS] = useState(null);
  const [msg, setMsg] = useState({});
  const [pw, setPw] = useState({ current: "", new: "", confirm: "" });
  const [log, setLog] = useState([]);
  const [busy, setBusy] = useState("");
  const restoreRef = useRef();

  const loadLog = () => api.get("/activity", { limit: 100 }).then(setLog).catch(() => {});
  useEffect(() => {
    api.get("/settings").then(setS).catch((e) => setMsg({ error: e.message }));
    loadLog();
  }, []);

  const set = (k) => (e) => setS({ ...s, [k]: e.target.value });

  async function save(e, what) {
    e.preventDefault();
    setBusy(what);
    try {
      const out = await api.put("/settings", s);
      setS(out);
      loadSettings(true);
      setMsg({ ok: `${what} saved.` });
      loadLog();
    } catch (err) {
      setMsg({ error: err.message });
    } finally {
      setBusy("");
    }
  }

  async function changePassword(e) {
    e.preventDefault();
    if (pw.new !== pw.confirm) return setMsg({ error: "The new passwords do not match." });
    setBusy("pw");
    try {
      const { token } = await api.post("/settings/password", { current: pw.current, new: pw.new });
      auth.set(token);
      setPw({ current: "", new: "", confirm: "" });
      setS({ ...s, password_source: "custom" });
      setMsg({ ok: "Password changed. Anyone else logged in as admin has been signed out." });
      loadLog();
    } catch (err) {
      setMsg({ error: err.message });
    } finally {
      setBusy("");
    }
  }

  async function restore(file) {
    if (!file) return;
    if (!confirm(`Replace ALL current data with the backup "${file.name}"? This cannot be undone.`)) {
      restoreRef.current.value = "";
      return;
    }
    setBusy("restore");
    try {
      const out = await api.upload("/restore", file);
      const parts = Object.entries(out.restored).map(([k, v]) => `${v} ${k}`).join(", ");
      setMsg({ ok: `Backup restored: ${parts}. If the password was part of the backup, log in again with it.` });
      loadSettings(true);
      api.get("/settings").then(setS).catch(() => {});
      loadLog();
    } catch (err) {
      setMsg({ error: err.message });
    } finally {
      setBusy("");
      restoreRef.current.value = "";
    }
  }

  const strength = pw.new.length === 0 ? "" : pw.new.length < 8 ? "Too short" : /[A-Z]/.test(pw.new) && /\d/.test(pw.new) && pw.new.length >= 10 ? "Strong" : "OK";

  return (
    <>
      <header className="page-head">
        <p className="eyebrow">Admin</p>
        <h1>Settings</h1>
      </header>
      <Alert kind="success" onClose={() => setMsg({ ...msg, ok: "" })}>{msg.ok}</Alert>
      <Alert kind="error" onClose={() => setMsg({ ...msg, error: "" })}>{msg.error}</Alert>

      {!s ? (
        <p className="muted">Loading…</p>
      ) : (
        <div className="settings-grid">
          <Section title="Admin profile" sub="Shown in the admin area and the activity log.">
            <form className="stack" onSubmit={(e) => save(e, "Profile")}>
              <label className="field"><span>Name</span><input value={s.admin_name} onChange={set("admin_name")} maxLength={80} /></label>
              <label className="field"><span>Email <em className="muted">(optional)</em></span><input type="email" value={s.admin_email} onChange={set("admin_email")} maxLength={120} /></label>
              <div><button className="btn btn-primary" disabled={busy === "Profile"}>Save profile</button></div>
            </form>
          </Section>

          <Section
            title="Change password"
            sub={
              s.password_source === "custom"
                ? "The password was last set on this page."
                : s.password_source === "default"
                  ? "You are using the default password. Change it now."
                  : "The password currently comes from the server setting ADMIN_PASSWORD. Once you change it here, that setting no longer works."
            }
          >
            <form className="stack" onSubmit={changePassword}>
              <label className="field"><span>Current password</span><input type="password" autoComplete="current-password" required value={pw.current} onChange={(e) => setPw({ ...pw, current: e.target.value })} /></label>
              <label className="field">
                <span>New password <em className="muted">(at least 8 characters)</em></span>
                <input type="password" autoComplete="new-password" required minLength={8} value={pw.new} onChange={(e) => setPw({ ...pw, new: e.target.value })} />
              </label>
              {strength && <p className={`small pw-${strength.replace(" ", "").toLowerCase()}`}>Strength: {strength}</p>}
              <label className="field"><span>Repeat new password</span><input type="password" autoComplete="new-password" required value={pw.confirm} onChange={(e) => setPw({ ...pw, confirm: e.target.value })} /></label>
              <div><button className="btn btn-primary" disabled={busy === "pw"}>{busy === "pw" ? "Changing…" : "Change password"}</button></div>
            </form>
          </Section>

          <Section title="College details" sub="Used in the header, footer, printed seating plans and seat slips.">
            <form className="stack" onSubmit={(e) => save(e, "College details")}>
              <label className="field"><span>College name</span><input required value={s.college_name} onChange={set("college_name")} maxLength={120} /></label>
              <label className="field"><span>Exam cell name</span><input value={s.exam_cell_name} onChange={set("exam_cell_name")} maxLength={80} /></label>
              <label className="field"><span>Contact line <em className="muted">(footer, optional)</em></span><input value={s.contact} onChange={set("contact")} placeholder="e.g. Exam cell, Room 12 · 044 1234 5678" maxLength={200} /></label>
              <label className="field"><span>Note on seat slips</span><textarea rows={3} value={s.slip_note} onChange={set("slip_note")} maxLength={400} /></label>
              <label className="field">
                <span>Staff code prefix for imports</span>
                <input value={s.faculty_code_prefix} onChange={set("faculty_code_prefix")} pattern="[A-Za-z]{1,6}" maxLength={6} />
                <small className="muted">Staff lists without codes get codes like {(s.faculty_code_prefix || "FAC").toUpperCase()}001.</small>
              </label>
              <div><button className="btn btn-primary" disabled={busy === "College details"}>Save college details</button></div>
            </form>
          </Section>

          <Section title="Backup & restore" sub="Download everything (students, rooms, faculty, exams, allocations, settings) as one file. Keep a copy before each exam season, or use it to move to a new server.">
            <div className="btn-row">
              <button className="btn btn-primary" onClick={() => api.download("/backup", undefined, `examcell_backup_${new Date().toISOString().slice(0, 10)}.json`).then(loadLog)}>
                Download backup
              </button>
              <button className="btn btn-secondary" disabled={busy === "restore"} onClick={() => restoreRef.current.click()}>
                {busy === "restore" ? "Restoring…" : "Restore from backup…"}
              </button>
              <input ref={restoreRef} type="file" accept=".json,application/json" hidden onChange={(e) => restore(e.target.files[0])} />
            </div>
            <p className="muted small">Restoring replaces all current data with the file's contents.</p>
            <p className="muted small">
              Reading scanned PDFs and photos: {s.ocr_available ? <strong>available</strong> : <strong>not installed on this server</strong>}.
            </p>
          </Section>

          <section className="card settings-card wide">
            <div className="row-between">
              <h2>Activity log</h2>
              <button className="btn btn-ghost btn-sm" onClick={loadLog}>Refresh</button>
            </div>
            {log.length === 0 ? (
              <p className="muted">Nothing yet.</p>
            ) : (
              <div className="table-wrap log-table">
                <table>
                  <thead><tr><th>When</th><th>Action</th><th>Details</th></tr></thead>
                  <tbody>
                    {log.map((a) => (
                      <tr key={a.id}>
                        <td className="nowrap muted">{fmtWhen(a.at)}</td>
                        <td className="nowrap"><strong>{a.action}</strong></td>
                        <td>{a.detail}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </div>
      )}
    </>
  );
}
