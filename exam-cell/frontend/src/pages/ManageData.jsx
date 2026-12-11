import { useCallback, useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api.js";
import { Alert, DeptTag, Empty } from "../components.jsx";

const TABLES = {
  students: {
    label: "Students",
    cols: [
      ["reg_no", "Register no.", "mono"],
      ["name", "Name"],
      ["dept", "Dept", "dept"],
      ["year", "Year"],
      ["shift", "Shift"],
    ],
    blank: { reg_no: "", name: "", dept: "", year: 1, shift: 1 },
    numbers: ["year", "shift"],
    title: (r) => r.reg_no,
  },
  rooms: {
    label: "Rooms",
    cols: [
      ["building", "Building"],
      ["room_no", "Room no.", "mono"],
      ["capacity", "Capacity"],
    ],
    blank: { building: "", room_no: "", capacity: 30 },
    numbers: ["capacity"],
    title: (r) => `${r.building} ${r.room_no}`,
  },
  faculty: {
    label: "Faculty",
    cols: [
      ["staff_code", "Staff code", "mono"],
      ["name", "Name"],
      ["dept", "Dept", "dept"],
      ["duties", "Duties", "readonly"],
    ],
    blank: { staff_code: "", name: "", dept: "" },
    numbers: [],
    title: (r) => r.staff_code,
  },
};

function Cell({ kind, value }) {
  if (kind === "dept") return <DeptTag dept={value} />;
  if (kind === "mono") return <span className="mono">{value}</span>;
  return value;
}

export default function ManageData() {
  const [params, setParams] = useSearchParams();
  const tab = TABLES[params.get("tab")] ? params.get("tab") : "students";
  const cfg = TABLES[tab];
  const [rows, setRows] = useState(null);
  const [q, setQ] = useState("");
  const [form, setForm] = useState(cfg.blank);
  const [showForm, setShowForm] = useState(false);
  const [msg, setMsg] = useState({});
  const fileRef = useRef();

  const load = useCallback(
    (query = "") => api.get(`/${tab}`, query ? { q: query } : undefined).then(setRows).catch((e) => setMsg({ error: e.message })),
    [tab]
  );

  useEffect(() => {
    setRows(null);
    setQ("");
    setForm(TABLES[tab].blank);
    setShowForm(false);
    setMsg({});
  }, [tab]);

  // Search as you type, lightly debounced.
  useEffect(() => {
    const t = setTimeout(() => load(q), 250);
    return () => clearTimeout(t);
  }, [q, load]);

  async function add(e) {
    e.preventDefault();
    const body = { ...form };
    for (const k of cfg.numbers) body[k] = +body[k];
    try {
      await api.post(`/${tab}`, body);
      setForm(cfg.blank);
      setMsg({ ok: "Saved." });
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

  const editable = cfg.cols.filter(([, , kind]) => kind !== "readonly");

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
          <button className="btn btn-primary" onClick={() => setShowForm(!showForm)}>{showForm ? "Cancel" : `+ Add`}</button>
        </div>
      </div>
      <p className="muted small">
        CSV columns: <span className="mono">{editable.map(([k]) => k).join(", ")}</span>. Rows with an existing{" "}
        {tab === "rooms" ? "building + room no." : editable[0][1].toLowerCase()} are updated.
      </p>

      <Alert kind="success" onClose={() => setMsg({ ...msg, ok: "" })}>{msg.ok}</Alert>
      <Alert kind="error" onClose={() => setMsg({ ...msg, error: "" })}>{msg.error}</Alert>

      {showForm && (
        <form className="card form-grid" onSubmit={add}>
          {editable.map(([k, label]) => (
            <label className="field" key={k}>
              <span>{label}</span>
              <input
                required
                type={cfg.numbers.includes(k) ? "number" : "text"}
                min={cfg.numbers.includes(k) ? 1 : undefined}
                value={form[k]}
                onChange={(e) => setForm({ ...form, [k]: e.target.value })}
              />
            </label>
          ))}
          <div className="form-actions"><button className="btn btn-primary">Save</button></div>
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
                  <tr key={r.id}>
                    {cfg.cols.map(([k, , kind]) => (
                      <td key={k}><Cell kind={kind} value={r[k]} /></td>
                    ))}
                    <td className="right">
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
