import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, downloadCsv, downloadPost, fmtTime, sortDepts } from "../api.js";
import { Alert, DeptTag, Empty } from "../components.jsx";
import ImportWizard from "./ImportWizard.jsx";

// Column kinds: mono, dept, number, optional (text that may be blank), bool, date, time, readonly
export const TABLES = {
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
    filters: ["dept", "year", "shift", "eligible"],
    bulk: { dept: "Department", year: "Year", shift: "Shift", eligible: "Eligible" },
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
    filters: ["building", "floor"],
    bulk: { building: "Building", floor: "Floor", capacity: "Capacity" },
    title: (r) => `${r.building} ${r.room_no}`,
  },
  faculty: {
    label: "Faculty",
    one: "faculty member",
    cols: [
      ["staff_code", "Staff code", "mono"],
      ["name", "Name"],
      ["dept", "Dept", "dept"],
      ["designation", "Designation", "optional"],
      ["qualification", "Qualification", "optional"],
      ["duties", "Duties", "readonly"],
    ],
    blank: { staff_code: "", name: "", dept: "", designation: "", qualification: "" },
    filters: ["dept", "designation"],
    bulk: { dept: "Department", designation: "Designation" },
    title: (r) => r.staff_code,
  },
  exams: {
    label: "Exams",
    one: "exam",
    cols: [
      ["subject_code", "Code", "mono"],
      ["subject_name", "Subject"],
      ["dept", "Dept", "dept"],
      ["year", "Year", "number"],
      ["exam_date", "Date", "date"],
      ["shift", "Shift", "number"],
      ["start_time", "Starts", "time"],
      ["end_time", "Ends", "time"],
    ],
    blank: { subject_code: "", subject_name: "", dept: "", year: 1, exam_date: "", shift: 1, start_time: "", end_time: "" },
    filters: ["dept", "year", "exam_date", "shift"],
    bulk: { exam_date: "Date", shift: "Shift", start_time: "Start time", end_time: "End time" },
    title: (r) => `${r.subject_code} on ${r.exam_date}`,
  },
};

const PAGE_SIZES = [25, 50, 100, 250];

function Cell({ kind, value }) {
  if (kind === "dept") return value ? <DeptTag dept={value} /> : null;
  if (kind === "mono") return <span className="mono">{value}</span>;
  if (kind === "bool") return value ? <span className="tag tag-ok">Yes</span> : <span className="tag tag-no">Not eligible</span>;
  if (kind === "optional") return value || <span className="muted">—</span>;
  if (kind === "time") return value ? fmtTime(value) : <span className="muted">—</span>;
  return value;
}

const shown = (kind, v) => (kind === "bool" ? (v ? "Yes" : "No") : v ?? "");

export default function ManageData() {
  const [params, setParams] = useSearchParams();
  const tab = TABLES[params.get("tab")] ? params.get("tab") : "students";
  const cfg = TABLES[tab];
  const [rows, setRows] = useState(null);
  const [q, setQ] = useState("");
  const [filters, setFilters] = useState({});
  const [sort, setSort] = useState({ key: null, dir: 1 });
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(50);
  const [selected, setSelected] = useState(new Set());
  const [form, setForm] = useState(cfg.blank);
  const [editing, setEditing] = useState(null); // the row being edited, "new", or null
  const [bulk, setBulk] = useState({ field: "", value: "" });
  const [importing, setImporting] = useState(false);
  const [msg, setMsg] = useState({});
  const formRef = useRef();

  const load = useCallback(
    () =>
      api
        .get(`/${tab}`)
        .then((data) => {
          setRows(data);
          // Forget selections of rows that no longer exist.
          setSelected((sel) => new Set(data.filter((r) => sel.has(r.id)).map((r) => r.id)));
        })
        .catch((e) => setMsg({ error: e.message })),
    [tab]
  );

  useEffect(() => {
    setRows(null);
    setQ("");
    setFilters({});
    setSort({ key: null, dir: 1 });
    setPage(0);
    setSelected(new Set());
    setForm(TABLES[tab].blank);
    setEditing(null);
    setBulk({ field: "", value: "" });
    setMsg({});
    load();
  }, [tab, load]);

  const editable = cfg.cols.filter(([, , kind]) => kind !== "readonly");
  const kindOf = Object.fromEntries(cfg.cols.map(([k, , kind]) => [k, kind]));
  const labelOf = Object.fromEntries(cfg.cols.map(([k, label]) => [k, label]));

  // Distinct values for each filter, from the loaded rows.
  const options = useMemo(() => {
    const out = {};
    for (const f of cfg.filters) {
      const vals = [...new Set((rows || []).map((r) => shown(kindOf[f], r[f])))].filter((v) => v !== "");
      out[f] = f === "dept" ? sortDepts(vals) : vals.sort((a, b) => (typeof a === "number" ? a - b : String(a).localeCompare(String(b))));
    }
    return out;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, tab]);

  const filtered = useMemo(() => {
    if (!rows) return [];
    const needle = q.trim().toLowerCase();
    let out = rows.filter(
      (r) =>
        Object.entries(filters).every(([k, v]) => v === "" || String(shown(kindOf[k], r[k])) === v) &&
        (!needle || cfg.cols.some(([k]) => String(r[k] ?? "").toLowerCase().includes(needle)))
    );
    if (sort.key) {
      const k = sort.key;
      out = [...out].sort((a, b) => {
        const x = a[k] ?? "", y = b[k] ?? "";
        return (typeof x === "number" && typeof y === "number" ? x - y : String(x).localeCompare(String(y), undefined, { numeric: true })) * sort.dir;
      });
    }
    return out;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rows, q, filters, sort, tab]);

  useEffect(() => setPage(0), [q, filters, sort, pageSize]);
  const pages = Math.max(1, Math.ceil(filtered.length / pageSize));
  const pageRows = filtered.slice(page * pageSize, page * pageSize + pageSize);

  const allFilteredSelected = filtered.length > 0 && filtered.every((r) => selected.has(r.id));
  const pageSelected = pageRows.length > 0 && pageRows.every((r) => selected.has(r.id));
  const toggle = (id) => {
    const s = new Set(selected);
    s.has(id) ? s.delete(id) : s.add(id);
    setSelected(s);
  };
  const togglePage = () => {
    const s = new Set(selected);
    if (pageSelected) pageRows.forEach((r) => s.delete(r.id));
    else pageRows.forEach((r) => s.add(r.id));
    setSelected(s);
  };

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
      load();
    } catch (err) {
      setMsg({ error: err.message });
    }
  }

  async function remove(r) {
    if (!confirm(`Delete ${cfg.title(r)}? Any allocations that use it are removed too.`)) return;
    try {
      await api.del(`/${tab}/${r.id}`);
      setMsg({ ok: `${cfg.title(r)} deleted.` });
      load();
    } catch (err) {
      setMsg({ error: err.message });
    }
  }

  async function bulkDelete() {
    const n = selected.size;
    if (!confirm(`Delete ${n} ${n === 1 ? cfg.one : cfg.label.toLowerCase()}? Any allocations that use them are removed too. This cannot be undone.`)) return;
    try {
      const out = await api.post(`/${tab}/bulk-delete`, { ids: [...selected] });
      setSelected(new Set());
      setMsg({ ok: `${out.deleted} record(s) deleted.` });
      load();
    } catch (err) {
      setMsg({ error: err.message });
    }
  }

  async function bulkUpdate(e) {
    e.preventDefault();
    if (!bulk.field) return;
    let value = bulk.value;
    if (kindOf[bulk.field] === "bool") value = value === "yes";
    try {
      const out = await api.post(`/${tab}/bulk-update`, { ids: [...selected], values: { [bulk.field]: value } });
      setMsg({ ok: `${labelOf[bulk.field]} set for ${out.updated} record(s).` });
      setBulk({ field: "", value: "" });
      load();
    } catch (err) {
      setMsg({ error: err.message });
    }
  }

  function exportRows(which, format) {
    const list = which === "selected" ? filtered.filter((r) => selected.has(r.id)) : filtered;
    const cols = cfg.cols;
    const headers = cols.map(([k]) => k);
    const data = list.map((r) => cols.map(([k, , kind]) => (kind === "bool" ? (r[k] ? "yes" : "no") : r[k] ?? "")));
    const name = `${tab}_${new Date().toISOString().slice(0, 10)}`;
    if (format === "csv") downloadCsv(headers, data, `${name}.csv`);
    else downloadPost("/export/xlsx", { headers, rows: data, filename: `${name}.xlsx` }, `${name}.xlsx`).catch((e) => setMsg({ error: e.message }));
  }

  const activeFilters = Object.values(filters).filter((v) => v !== "").length;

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
          <button className="btn btn-secondary" onClick={() => setImporting(true)}>Import file…</button>
          <details className="menu">
            <summary className="btn btn-secondary">Export</summary>
            <div className="menu-list">
              <button onClick={() => exportRows("filtered", "xlsx")}>Excel — {activeFilters || q ? "filtered" : "all"} ({filtered.length})</button>
              <button onClick={() => exportRows("filtered", "csv")}>CSV — {activeFilters || q ? "filtered" : "all"} ({filtered.length})</button>
              <button onClick={() => api.download(`/import/template/${tab}`, undefined, `${tab}_template.xlsx`)}>Blank import template (Excel)</button>
            </div>
          </details>
          <button className="btn btn-primary" onClick={startNew}>{editing === "new" ? "Cancel" : "+ Add"}</button>
        </div>
      </div>

      <div className="filters">
        {cfg.filters.map((f) => (
          <label key={f} className="filter">
            <span>{labelOf[f]}</span>
            <select value={filters[f] ?? ""} onChange={(e) => setFilters({ ...filters, [f]: e.target.value })}>
              <option value="">All</option>
              {(options[f] || []).map((v) => (
                <option key={String(v)} value={String(v)}>{kindOf[f] === "bool" ? (v === "Yes" ? "Eligible" : "Not eligible") : String(v)}</option>
              ))}
            </select>
          </label>
        ))}
        {activeFilters > 0 && (
          <button className="btn btn-ghost btn-sm" onClick={() => setFilters({})}>Clear filters</button>
        )}
      </div>

      <Alert kind="success" onClose={() => setMsg({ ...msg, ok: "" })}>{msg.ok}</Alert>
      <Alert kind="error" onClose={() => setMsg({ ...msg, error: "" })}>{msg.error}</Alert>

      {importing && (
        <ImportWizard
          table={tab}
          onClose={() => setImporting(false)}
          onDone={(text) => {
            setImporting(false);
            setMsg({ ok: text });
            load();
          }}
        />
      )}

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
                  {(kind === "optional" || kind === "time") && <em className="muted"> (optional)</em>}
                </span>
                <input
                  required={kind !== "optional" && kind !== "time"}
                  type={kind === "number" ? "number" : kind === "date" ? "date" : kind === "time" ? "time" : "text"}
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

      {selected.size > 0 && (
        <div className="bulk-bar" role="region" aria-label="Selected rows">
          <strong>{selected.size} selected</strong>
          {!allFilteredSelected && filtered.length > pageRows.length && (
            <button className="link-btn" onClick={() => setSelected(new Set(filtered.map((r) => r.id)))}>
              Select all {filtered.length} matching
            </button>
          )}
          <button className="link-btn" onClick={() => setSelected(new Set())}>Clear</button>
          <form className="bulk-set" onSubmit={bulkUpdate}>
            <select value={bulk.field} onChange={(e) => setBulk({ field: e.target.value, value: kindOf[e.target.value] === "bool" ? "yes" : "" })} aria-label="Field to change">
              <option value="">Set a field…</option>
              {Object.entries(cfg.bulk).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </select>
            {bulk.field &&
              (kindOf[bulk.field] === "bool" ? (
                <select value={bulk.value} onChange={(e) => setBulk({ ...bulk, value: e.target.value })}>
                  <option value="yes">Eligible</option>
                  <option value="no">Not eligible</option>
                </select>
              ) : (
                <input
                  required={kindOf[bulk.field] !== "optional" && kindOf[bulk.field] !== "time"}
                  type={kindOf[bulk.field] === "number" ? "number" : kindOf[bulk.field] === "date" ? "date" : kindOf[bulk.field] === "time" ? "time" : "text"}
                  min={kindOf[bulk.field] === "number" ? 1 : undefined}
                  list={`bulk-${bulk.field}`}
                  value={bulk.value}
                  onChange={(e) => setBulk({ ...bulk, value: e.target.value })}
                  placeholder="New value"
                />
              ))}
            <datalist id={`bulk-${bulk.field}`}>
              {(options[bulk.field] || []).map((v) => <option key={String(v)} value={String(v)} />)}
            </datalist>
            {bulk.field && <button className="btn btn-primary btn-sm">Apply</button>}
          </form>
          <span className="grow" />
          <button className="btn btn-secondary btn-sm" onClick={() => exportRows("selected", "xlsx")}>Export selected</button>
          <button className="btn btn-danger btn-sm" onClick={bulkDelete}>Delete selected</button>
        </div>
      )}

      {rows === null ? (
        <p className="muted">Loading…</p>
      ) : filtered.length === 0 ? (
        <Empty title={rows.length ? `No ${cfg.label.toLowerCase()} match` : `No ${cfg.label.toLowerCase()} yet`}>
          {rows.length ? "Change the search or filters." : "Add them one by one or import a file."}
        </Empty>
      ) : (
        <>
          <p className="muted small">
            {filtered.length === rows.length ? `${rows.length} record(s)` : `${filtered.length} of ${rows.length} record(s)`}
          </p>
          <div className="table-wrap card flush">
            <table className="data-table">
              <thead>
                <tr>
                  <th className="check">
                    <input type="checkbox" aria-label="Select this page" checked={pageSelected} onChange={togglePage} />
                  </th>
                  {cfg.cols.map(([k, label]) => (
                    <th key={k} aria-sort={sort.key === k ? (sort.dir > 0 ? "ascending" : "descending") : undefined}>
                      <button className="sort-btn" onClick={() => setSort(sort.key === k ? { key: k, dir: -sort.dir } : { key: k, dir: 1 })}>
                        {label}
                        <span className="sort-ind">{sort.key === k ? (sort.dir > 0 ? "▲" : "▼") : ""}</span>
                      </button>
                    </th>
                  ))}
                  <th />
                </tr>
              </thead>
              <tbody>
                {pageRows.map((r) => (
                  <tr key={r.id} className={[editing?.id === r.id ? "row-editing" : "", selected.has(r.id) ? "row-selected" : ""].join(" ")}>
                    <td className="check">
                      <input type="checkbox" aria-label={`Select ${cfg.title(r)}`} checked={selected.has(r.id)} onChange={() => toggle(r.id)} />
                    </td>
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
          <div className="pager">
            <span className="muted small">
              Rows {page * pageSize + 1}–{Math.min(filtered.length, (page + 1) * pageSize)} of {filtered.length}
            </span>
            <label className="small">
              Per page{" "}
              <select value={pageSize} onChange={(e) => setPageSize(+e.target.value)}>
                {PAGE_SIZES.map((n) => <option key={n}>{n}</option>)}
              </select>
            </label>
            <div className="btn-row">
              <button className="btn btn-ghost btn-sm" disabled={page === 0} onClick={() => setPage(0)}>« First</button>
              <button className="btn btn-ghost btn-sm" disabled={page === 0} onClick={() => setPage(page - 1)}>‹ Prev</button>
              <span className="small">Page {page + 1} of {pages}</span>
              <button className="btn btn-ghost btn-sm" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>Next ›</button>
              <button className="btn btn-ghost btn-sm" disabled={page >= pages - 1} onClick={() => setPage(pages - 1)}>Last »</button>
            </div>
          </div>
        </>
      )}
    </>
  );
}
