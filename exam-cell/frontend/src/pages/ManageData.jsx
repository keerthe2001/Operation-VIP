import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api.js";
import { Alert, DeptTag, Empty } from "../components.jsx";

// Column kinds: mono, dept, number, optional (text that may be blank), bool, readonly
const TABLES = {
  students: {
    label: "Students",
    one: "student",
    cols: [
      ["reg_no", "Register no.", "mono"],
      ["name", "Name"],
      ["dept", "Dept", "dept"],
      ["year", "Year", "number"],
      ["shift", "Shift", "number"],
      ["eligible", "Eligible", "bool"],
    ],
    blank: { reg_no: "", name: "", dept: "", year: 1, shift: 1, eligible: true },
    key: "register number",
    title: (r) => r.reg_no,
  },
  rooms: {
    label: "Rooms",
    one: "room",
    cols: [
      ["building", "Building"],
      ["room_no", "Room no.", "mono"],
      ["floor", "Floor", "optional"],
      ["capacity", "Capacity", "number"],
    ],
    blank: { building: "", room_no: "", floor: "", capacity: 30 },
    key: "building + room no.",
    title: (r) => `${r.building} ${r.room_no}`,
  },
  faculty: {
    label: "Faculty",
    one: "faculty member",
    cols: [
      ["staff_code", "Staff code", "mono"],
      ["name", "Name"],
      ["dept", "Dept", "dept"],
      ["duties", "Duties", "readonly"],
    ],
    blank: { staff_code: "", name: "", dept: "" },
    key: "staff code",
    title: (r) => r.staff_code,
  },
};

function Cell({ kind, value }) {
  if (kind === "dept") return <DeptTag dept={value} />;
  if (kind === "mono") return <span className="mono">{value}</span>;
  if (kind === "bool") return value ? <span className="tag tag-ok">Yes</span> : <span className="tag tag-no">Not eligible</span>;
  if (kind === "optional") return value || <span className="muted">—</span>;
  return value;
}

export default function ManageData() {
  const [params, setParams] = useSearchParams();
  const tab = TABLES[params.get("tab")] ? params.get("tab") : "students";
  const cfg = TABLES[tab];
  const [rows, setRows] = useState(null);
  const [q, setQ] = useState("");
  const [form, setForm] = useState(cfg.blank);
  const [editing, setEditing] = useState(null); // the row being edited, "new", or null
  const [msg, setMsg] = useState({});
  const fileRef = useRef();
  const formRef = useRef();

  const load = useCallback(
    (query = "") =>
      api
        .get(`/${tab}`, query ? { q: query } : undefined)
        .then(setRows)
        .catch((e) => setMsg({ error: e.message })),
    [tab]
  );

  useEffect(() => {
    setRows(null);
    setQ("");
    setForm(TABLES[tab].blank);
    setEditing(null);
    setMsg({});
  }, [tab]);

  // Search as you type, lightly debounced.
  useEffect(() => {
    const t = setTimeout(() => load(q), 250);
    return () => clearTimeout(t);
  }, [q, load]);

  const editable = cfg.cols.filter(([, , kind]) => kind !== "readonly");

  function startNew() {
    setForm(cfg.blank);
    setEditing(editing === "new" ? null : "new");
  }

  function startEdit(r) {
    setForm(Object.fromEntries(editable.map(([k]) => [k, r[k] ?? ""])));
    setEditing(r);
    setTimeout(() => formRef.current?.scrollIntoView({ behavior: "smooth", block: "center" }), 0);
  }

  async function save(e) {
    e.preventDefault();
    const body = { ...form };
    for (const [k, , kind] of editable) if (kind === "number") body[k] = +body[k];
    try {
      if (editing === "new") await api.post(`/${tab}`, body);
      else await api.put(`/${tab}/${editing.id}`, body);
      setMsg({ ok: editing === "new" ? "Added." : "Changes saved." });
      setForm(cfg.blank);
      setEditing(null);
      load(q);
    } catch (err) {
      setMsg({ error: err.message });
    }
  }

  async function remove(r) {
    if (!confirm(`Delete ${cfg.title(r)}? Any allocations that use it are removed too.`)) return;
    try {
      await api.del(`/${tab}/${r.id}`);
      setMsg({ ok: `${cfg.title(r)} deleted.` });
      load(q);
    } catch (err) {
      setMsg({ error: err.message });
    }
  }

  async function importCsv(file) {
    if (!file) return;
    try {
      const res = await api.upload(`/import/${tab}`, file);
      setMsg({
        ok: `Imported ${file.name}: ${res.inserted} added, ${res.updated} updated.`,
        error: res.errors.length ? `${res.errors.length} row(s) skipped: ${res.errors.slice(0, 5).join("; ")}` : "",
      });
      load(q);
    } catch (err) {
      setMsg({ error: err.message });
    } finally {
      fileRef.current.value = "";
    }
  }

  const isOptional = (kind) => kind === "optional" || kind === "bool";
  const required = editable.filter(([, , kind]) => !isOptional(kind)).map(([k]) => k);
  const optional = editable.filter(([, , kind]) => isOptional(kind)).map(([k]) => k);

  return (
    <>
      <header className="page-head">
        <p className="eyebrow">Admin</p>
        <h1>Manage data</h1>
      </header>

      <div className="seg-tabs" role="tablist">
        {Object.entries(TABLES).map(([k, t]) => (
          <button key={k} role="tab" aria-selected={k === tab} className={k === tab ? "on" : ""} onClick={() => setParams({ tab: k })}>
            {t.label}
          </button>
        ))}
      </div>

      <div className="toolbar">
        <input className="search" type="search" placeholder={`Search ${cfg.label.toLowerCase()}…`} value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="btn-row">
          <button className="btn btn-secondary" onClick={() => fileRef.current.click()}>Import CSV</button>
          <input ref={fileRef} type="file" accept=".csv,text/csv" hidden onChange={(e) => importCsv(e.target.files[0])} />
          <button className="btn btn-primary" onClick={startNew}>{editing === "new" ? "Cancel" : "+ Add"}</button>
        </div>
      </div>
      <p className="muted small">
        CSV columns: <span className="mono">{required.join(", ")}</span>
        {optional.length > 0 && (
          <>
            {" "}(optional: <span className="mono">{optional.join(", ")}</span>)
          </>
        )}
        . Rows with an existing {cfg.key} are updated.
      </p>

      <Alert kind="success" onClose={() => setMsg({ ...msg, ok: "" })}>{msg.ok}</Alert>
      <Alert kind="error" onClose={() => setMsg({ ...msg, error: "" })}>{msg.error}</Alert>

      {editing !== null && (
        <form ref={formRef} className="card form-grid" onSubmit={save}>
          <h3 className="form-title">{editing === "new" ? `Add ${cfg.one}` : `Edit ${cfg.title(editing)}`}</h3>
          {editable.map(([k, label, kind]) =>
            kind === "bool" ? (
              <label className="field" key={k}>
                <span>{label} for exams</span>
                <select value={form[k] ? "yes" : "no"} onChange={(e) => setForm({ ...form, [k]: e.target.value === "yes" })}>
                  <option value="yes">Yes</option>
                  <option value="no">No (will not be seated)</option>
                </select>
              </label>
            ) : (
              <label className="field" key={k}>
                <span>
                  {label}
                  {kind === "optional" && <em className="muted"> (optional)</em>}
                </span>
                <input
                  required={kind !== "optional"}
                  type={kind === "number" ? "number" : "text"}
                  min={kind === "number" ? 1 : undefined}
                  placeholder={k === "floor" ? "e.g. Ground floor" : undefined}
                  value={form[k]}
                  onChange={(e) => setForm({ ...form, [k]: e.target.value })}
                />
              </label>
            )
          )}
          <div className="form-actions">
            <button className="btn btn-primary">{editing === "new" ? "Add" : "Save changes"}</button>
            <button type="button" className="btn btn-ghost" onClick={() => setEditing(null)}>Cancel</button>
          </div>
        </form>
      )}

      {rows === null ? (
        <p className="muted">Loading…</p>
      ) : rows.length === 0 ? (
        <Empty title={`No ${cfg.label.toLowerCase()} found`} />
      ) : (
        <>
          <p className="muted small">{rows.length} record(s)</p>
          <div className="table-wrap card flush">
            <table>
              <thead>
                <tr>
                  {cfg.cols.map(([k, label]) => <th key={k}>{label}</th>)}
                  <th />
                </tr>
              </thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.id} className={editing?.id === r.id ? "row-editing" : ""}>
                    {cfg.cols.map(([k, , kind]) => (
                      <td key={k}><Cell kind={kind} value={r[k]} /></td>
                    ))}
                    <td className="right nowrap">
                      <button className="btn btn-secondary btn-sm" onClick={() => startEdit(r)}>Edit</button>{" "}
                      <button className="btn btn-danger-ghost btn-sm" onClick={() => remove(r)}>Delete</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
