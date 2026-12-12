import { useEffect, useMemo, useRef, useState } from "react";
import { api, downloadPost } from "../api.js";
import { Alert } from "../components.jsx";

const LABELS = { students: "students", rooms: "rooms", faculty: "faculty", exams: "exams" };
const PAGE = 50;

const METHOD = {
  csv: "CSV file",
  excel: "Excel workbook",
  "pdf-text": "PDF (text layer)",
  "pdf-ocr": "scanned PDF (read with OCR)",
  "image-ocr": "photo (read with OCR)",
};

// Where a field's value can come from when no column holds it.
const SOURCES = {
  section: "From the headings above each group (e.g. “Department of …”)",
  "heading-shift": "From “Shift …” headings",
  "section-year": "Year named in the headings",
  "from-reg-no": "Letters inside the register number (26BCA001 → BCA)",
  generate: "Create codes automatically",
  value: "Same value for every row",
  skip: "Leave empty",
};

/** Short department code from a department name, e.g. "Department of Commerce" -> BCOM. */
function suggestCode(text, known) {
  const t = (text || "").trim();
  if (!t) return "";
  if (known.includes(t.toUpperCase())) return t.toUpperCase();
  if (/comput\w*\s+applic|\bb\.?\s?c\.?\s?a\b/i.test(t)) return "BCA";
  if (/commerce|\bb\.?\s?com\b/i.test(t)) return "BCOM";
  if (/\bb\.?\s?sc\b|\bscience\b|physics|chemistry|mathematics|maths/i.test(t)) return "BSC";
  const core = t.replace(/\(.*?\)/g, " ").replace(/\b(pg|ug|and|research|department|dept|of|the)\b|&/gi, " ");
  const words = core.match(/[A-Za-z]+/g) || [];
  if (!words.length) return t.toUpperCase().slice(0, 10);
  if (words.length === 1) return words[0].toUpperCase().slice(0, 10);
  return words.map((w) => w[0]).join("").toUpperCase().slice(0, 10);
}

export default function ImportWizard({ table, onClose, onDone }) {
  const [step, setStep] = useState("upload");
  const [file, setFile] = useState(null);
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [preview, setPreview] = useState(null);
  const [mapping, setMapping] = useState([]); // field per column index ("" = ignore)
  const [cells, setCells] = useState([]); // editable copy of the rows' cells
  const [include, setInclude] = useState([]);
  const [sources, setSources] = useState({}); // field -> {type, value}
  const [deptCodes, setDeptCodes] = useState({}); // department text -> code
  const [matchNames, setMatchNames] = useState(true);
  const [page, setPage] = useState(0);
  const [check, setCheck] = useState(null);
  const [onlyProblems, setOnlyProblems] = useState(false);
  const [drag, setDrag] = useState(false);
  const fileRef = useRef();

  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && !busy && onClose();
    window.addEventListener("keydown", onKey);
    document.body.classList.add("modal-open");
    return () => {
      window.removeEventListener("keydown", onKey);
      document.body.classList.remove("modal-open");
    };
  }, [busy, onClose]);

  async function read(f) {
    if (!f) return;
    setFile(f);
    setError("");
    setBusy(/\.(pdf|png|jpe?g|webp|tiff?|bmp)$/i.test(f.name) ? "Reading the file… scanned pages can take up to a minute." : "Reading the file…");
    try {
      const p = await api.upload(`/import/${table}/preview`, f);
      setPreview(p);
      setMapping(p.columns.map((c) => c.field));
      setCells(p.rows.map((r) => [...r.cells]));
      setInclude(p.rows.map(() => true));
      const src = {};
      for (const fd of p.fields) {
        if (p.columns.some((c) => c.field === fd.name)) continue;
        src[fd.name] = { type: p.suggestions[fd.name] || (fd.required ? "value" : "skip"), value: "" };
      }
      setSources(src);
      setDeptCodes(Object.fromEntries(p.dept_map.map((d) => [d.text, d.code])));
      setPage(0);
      setStep("map");
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
      if (fileRef.current) fileRef.current.value = "";
    }
  }

  const fields = preview?.fields || [];
  const fieldByName = Object.fromEntries(fields.map((f) => [f.name, f]));
  const colOf = (name) => mapping.indexOf(name);

  function setColumnField(i, name) {
    const m = mapping.map((f, j) => (j !== i && f === name && name ? "" : f));
    const old = m[i];
    m[i] = name;
    setMapping(m);
    const src = { ...sources };
    if (name) delete src[name];
    for (const f of [old, ...mapping.filter((f, j) => j !== i && f === name && name)].filter(Boolean)) {
      if (!m.includes(f)) src[f] = { type: fieldByName[f]?.required ? "value" : "skip", value: "" };
    }
    setSources(src);
  }

  // The department text of every row, from whichever source is chosen.
  const deptTexts = useMemo(() => {
    if (!preview) return [];
    const ci = colOf("dept");
    if (ci >= 0) return preview.rows.map((_, r) => cells[r]?.[ci] || "");
    if (sources.dept?.type === "section") return preview.rows.map((r) => r.section || "");
    return [];
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [preview, mapping, cells, sources.dept?.type]);

  const distinctDepts = useMemo(() => {
    const counts = new Map();
    deptTexts.forEach((t, i) => include[i] && t && counts.set(t, (counts.get(t) || 0) + 1));
    return [...counts.entries()];
  }, [deptTexts, include]);

  useEffect(() => {
    if (!preview) return;
    const missing = distinctDepts.filter(([t]) => !(t in deptCodes));
    if (missing.length) {
      setDeptCodes((d) => ({ ...d, ...Object.fromEntries(missing.map(([t]) => [t, suggestCode(t, preview.known_depts)])) }));
    }
  }, [distinctDepts, deptCodes, preview]);

  function buildRows() {
    const out = [];
    preview.rows.forEach((r, i) => {
      if (!include[i]) return;
      const obj = {};
      mapping.forEach((f, ci) => {
        if (f) obj[f] = (cells[i][ci] || "").trim();
      });
      for (const [f, src] of Object.entries(sources)) {
        if (src.type === "section") obj[f] = r.section || "";
        else if (src.type === "heading-shift") obj[f] = r.shift == null ? "" : String(r.shift);
        else if (src.type === "section-year") obj[f] = r.section_year == null ? "" : String(r.section_year);
        else if (src.type === "from-reg-no") obj[f] = ((obj.reg_no || "").toUpperCase().match(/^\d{2}([A-Z]+)\d+$/) || [])[1] || "";
        else if (src.type === "generate") obj[f] = "";
        else if (src.type === "value") obj[f] = src.value;
      }
      if (obj.dept !== undefined && deptCodes[obj.dept] !== undefined && (colOf("dept") >= 0 || sources.dept?.type === "section")) {
        obj.dept = deptCodes[obj.dept];
      }
      out.push(obj);
    });
    return out;
  }

  const unmet = fields.filter(
    (f) => f.required && colOf(f.name) < 0 && (!sources[f.name] || sources[f.name].type === "skip" || (sources[f.name].type === "value" && !sources[f.name].value.trim()))
  );

  async function runCheck() {
    setBusy("Checking every row…");
    setError("");
    try {
      const rows = buildRows();
      const res = await api.post(`/import/${table}/commit`, { rows, dry_run: true, match_names: matchNames, filename: file?.name || "" });
      setCheck({ ...res, rows });
      setOnlyProblems(res.errors > 0);
      setStep("check");
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy("");
    }
  }

  async function commit() {
    setBusy("Importing…");
    setError("");
    try {
      const rows = check.rows.filter((_, i) => check.results[i].status !== "error");
      const res = await api.post(`/import/${table}/commit`, { rows, dry_run: false, match_names: matchNames, filename: file?.name || "" });
      onDone(`Imported ${file?.name}: ${res.inserted} added, ${res.updated} updated${check.errors ? `, ${check.errors} row(s) with problems skipped` : ""}.`);
    } catch (e) {
      setError(e.message);
      setBusy("");
    }
  }

  function excel() {
    const headers = preview.columns.map((c, i) => mapping[i] || c.header);
    const extra = preview.has_section ? ["section"] : [];
    const rows = preview.rows.map((r, i) => [...cells[i], ...(preview.has_section ? [r.section] : [])]).filter((_, i) => include[i]);
    const base = (file?.name || table).replace(/\.[^.]+$/, "");
    downloadPost("/export/xlsx", { headers: [...headers, ...extra], rows, filename: `${base}_extracted.xlsx` }, `${base}_extracted.xlsx`).catch((e) => setError(e.message));
  }

  const included = include.filter(Boolean).length;
  const lowCount = preview ? preview.rows.reduce((n, r, i) => n + (include[i] ? r.low.length : 0), 0) : 0;
  const pages = preview ? Math.max(1, Math.ceil(preview.rows.length / PAGE)) : 1;

  return (
    <div className="modal-back" role="dialog" aria-modal="true" aria-labelledby="iw-title">
      <div className="modal wide">
        <header className="modal-head">
          <div>
            <p className="eyebrow">Import {LABELS[table]}</p>
            <h2 id="iw-title">
              {step === "upload" && "Choose a file"}
              {step === "map" && "Check the columns"}
              {step === "check" && "Review before importing"}
            </h2>
          </div>
          <ol className="steps" aria-label="Steps">
            {["upload", "map", "check"].map((s, i) => (
              <li key={s} className={step === s ? "on" : ""}>{i + 1}. {["File", "Columns", "Import"][i]}</li>
            ))}
          </ol>
          <button className="alert-x" aria-label="Close" onClick={onClose} disabled={!!busy}>×</button>
        </header>

        <div className="modal-body">
          <Alert kind="error" onClose={() => setError("")}>{error}</Alert>
          {busy && <div className="busy"><span className="spinner" aria-hidden="true" /> {busy}</div>}

          {step === "upload" && !busy && (
            <>
              <div
                className={`drop ${drag ? "drag" : ""}`}
                onDragOver={(e) => {
                  e.preventDefault();
                  setDrag(true);
                }}
                onDragLeave={() => setDrag(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDrag(false);
                  read(e.dataTransfer.files[0]);
                }}
                onClick={() => fileRef.current.click()}
                role="button"
                tabIndex={0}
                onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && fileRef.current.click()}
              >
                <strong>Drop a file here or click to choose</strong>
                <span>Excel (.xlsx), CSV, PDF — typed or scanned — or a photo of a printed list</span>
              </div>
              <input ref={fileRef} type="file" hidden accept=".csv,.xlsx,.xlsm,.pdf,.png,.jpg,.jpeg,.webp,.tif,.tiff,.bmp,text/csv,application/pdf,image/*" onChange={(e) => read(e.target.files[0])} />
              <ul className="hints">
                <li>Columns are recognised by their headings, in any order and with any common wording (“Register Number”, “Name of the Faculty”, “Hall No”…), and by what the values look like.</li>
                <li>Lists grouped under headings such as “Department of Commerce” or “Shift 1” keep that department or shift for every row below the heading.</li>
                <li>Nothing is saved until you have checked the preview and pressed Import.</li>
              </ul>
              <button className="link-btn" onClick={() => api.download(`/import/template/${table}`, undefined, `${table}_template.xlsx`)}>
                Download a blank Excel template
              </button>
            </>
          )}

          {step === "map" && preview && !busy && (
            <>
              <p className="muted small">
                Read <strong>{file?.name}</strong> as a {METHOD[preview.method] || preview.method}: {preview.rows.length} rows found.
                {lowCount > 0 && <> <span className="low-key">Highlighted</span> cells ({lowCount}) were hard to read; check them.</>}
              </p>

              <div className="map-grid">
                {fields.map((f) => {
                  const ci = colOf(f.name);
                  const src = sources[f.name];
                  return (
                    <div key={f.name} className={`map-item ${ci >= 0 ? "ok" : f.required && unmet.includes(f) ? "missing" : ""}`}>
                      <span className="map-label">{f.label}{f.required && <em>*</em>}</span>
                      {ci >= 0 ? (
                        <span className="small">Column “{preview.columns[ci].header}”</span>
                      ) : (
                        <span className="map-src">
                          <select value={src?.type || "skip"} onChange={(e) => setSources({ ...sources, [f.name]: { type: e.target.value, value: src?.value || "" } })}>
                            {Object.entries(SOURCES)
                              .filter(([k]) =>
                                k === "value" || (k === "skip" && !f.required) ||
                                (k === "section" && preview.has_section) ||
                                (k === "heading-shift" && preview.has_shift && f.name === "shift") ||
                                (k === "section-year" && f.name === "year" && preview.rows.some((r) => r.section_year)) ||
                                (k === "from-reg-no" && f.name === "dept" && table === "students" && colOf("reg_no") >= 0) ||
                                (k === "generate" && f.name === "staff_code")
                              )
                              .map(([k, label]) => <option key={k} value={k}>{label}</option>)}
                          </select>
                          {src?.type === "value" && (
                            <input
                              value={src.value}
                              placeholder={f.name === "dept" ? "e.g. BCOM" : f.name === "shift" || f.name === "year" ? "e.g. 1" : "Value"}
                              onChange={(e) => setSources({ ...sources, [f.name]: { ...src, value: e.target.value } })}
                            />
                          )}
                        </span>
                      )}
                    </div>
                  );
                })}
              </div>

              {sources.staff_code?.type === "generate" && (
                <label className="check-line">
                  <input type="checkbox" checked={matchNames} onChange={(e) => setMatchNames(e.target.checked)} />
                  Keep the code of staff already on the list (matched by name), so importing again updates them instead of adding duplicates.
                </label>
              )}

              {distinctDepts.length > 0 && (
                <details className="dept-map" open>
                  <summary>Department codes ({distinctDepts.length})</summary>
                  <p className="muted small">Each department name in the file becomes a short code used across the system.</p>
                  <div className="dept-rows">
                    {distinctDepts.map(([t, n]) => (
                      <label key={t} className="dept-row">
                        <span>{t} <em className="muted">({n})</em></span>
                        <input
                          value={deptCodes[t] ?? ""}
                          list="known-depts"
                          onChange={(e) => setDeptCodes({ ...deptCodes, [t]: e.target.value.toUpperCase() })}
                          aria-label={`Code for ${t}`}
                        />
                      </label>
                    ))}
                  </div>
                  <datalist id="known-depts">{preview.known_depts.map((d) => <option key={d} value={d} />)}</datalist>
                </details>
              )}

              <div className="table-wrap card flush preview-table">
                <table>
                  <thead>
                    <tr>
                      <th className="check">
                        <input
                          type="checkbox"
                          aria-label="Include all rows"
                          checked={included === include.length}
                          onChange={(e) => setInclude(include.map(() => e.target.checked))}
                        />
                      </th>
                      {preview.columns.map((c, i) => (
                        <th key={i} className={mapping[i] ? "mapped" : "ignored"}>
                          <div className="col-head">
                            <span className="orig">{c.header}</span>
                            <select value={mapping[i]} onChange={(e) => setColumnField(i, e.target.value)} aria-label={`Field for column ${c.header}`}>
                              <option value="">— ignore —</option>
                              {fields.map((f) => <option key={f.name} value={f.name}>{f.label}</option>)}
                            </select>
                          </div>
                        </th>
                      ))}
                      {preview.has_section && <th className="virtual">Heading above</th>}
                      {preview.has_shift && <th className="virtual">Shift heading</th>}
                    </tr>
                  </thead>
                  <tbody>
                    {preview.rows.slice(page * PAGE, page * PAGE + PAGE).map((r, k) => {
                      const i = page * PAGE + k;
                      return (
                        <tr key={i} className={include[i] ? "" : "row-off"}>
                          <td className="check">
                            <input type="checkbox" aria-label={`Include row ${i + 1}`} checked={include[i]} onChange={() => setInclude(include.map((v, j) => (j === i ? !v : v)))} />
                          </td>
                          {cells[i].map((v, ci) => (
                            <td key={ci} className={[mapping[ci] ? "" : "ignored", r.low.includes(ci) ? "low" : ""].join(" ")}>
                              <input
                                className="cell-input"
                                value={v}
                                onChange={(e) => setCells(cells.map((row, j) => (j === i ? row.map((x, c2) => (c2 === ci ? e.target.value : x)) : row)))}
                                aria-label={`Row ${i + 1} ${preview.columns[ci].header}`}
                              />
                            </td>
                          ))}
                          {preview.has_section && <td className="virtual small">{r.section}</td>}
                          {preview.has_shift && <td className="virtual small">{r.shift}</td>}
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              {pages > 1 && (
                <div className="pager">
                  <span className="small muted">Rows {page * PAGE + 1}–{Math.min(preview.rows.length, (page + 1) * PAGE)} of {preview.rows.length}</span>
                  <div className="btn-row">
                    <button className="btn btn-ghost btn-sm" disabled={page === 0} onClick={() => setPage(page - 1)}>‹ Prev</button>
                    <span className="small">Page {page + 1} of {pages}</span>
                    <button className="btn btn-ghost btn-sm" disabled={page >= pages - 1} onClick={() => setPage(page + 1)}>Next ›</button>
                  </div>
                </div>
              )}
            </>
          )}

          {step === "check" && check && !busy && (
            <>
              <div className="check-sum">
                <span className="pill pill-new">{check.new} new</span>
                <span className="pill pill-upd">{check.updates} will be updated</span>
                <span className={`pill ${check.errors ? "pill-err" : "pill-none"}`}>{check.errors} with problems</span>
                {check.errors > 0 && (
                  <label className="check-line inline">
                    <input type="checkbox" checked={onlyProblems} onChange={(e) => setOnlyProblems(e.target.checked)} /> Show only rows with problems
                  </label>
                )}
              </div>
              {check.errors > 0 && <p className="muted small">Rows with problems are skipped. Go back to fix them, or import the rest.</p>}
              <div className="table-wrap card flush preview-table">
                <table>
                  <thead>
                    <tr>
                      <th>#</th>
                      <th>Result</th>
                      {fields.map((f) => <th key={f.name}>{f.label}</th>)}
                    </tr>
                  </thead>
                  <tbody>
                    {check.results
                      .map((res, i) => [res, i])
                      .filter(([res]) => !onlyProblems || res.status === "error")
                      .slice(0, 500)
                      .map(([res, i]) => (
                        <tr key={i} className={res.status === "error" ? "row-err" : ""}>
                          <td className="muted">{i + 1}</td>
                          <td className="nowrap">
                            {res.status === "new" && <span className="pill pill-new">New</span>}
                            {res.status === "update" && <span className="pill pill-upd">Update</span>}
                            {res.status === "error" && <span className="pill pill-err" title={res.error}>Problem</span>}
                          </td>
                          {fields.map((f, k) =>
                            res.status === "error" && k === 0 ? (
                              <td key={f.name} colSpan={fields.length} className="err-text">
                                {res.error} <span className="muted">— {Object.values(check.rows[i]).filter(Boolean).join(" · ")}</span>
                              </td>
                            ) : res.status === "error" ? null : (
                              <td key={f.name} className={f.name === "staff_code" && !check.rows[i].staff_code ? "generated" : ""}>{res.values[f.name]}</td>
                            )
                          )}
                        </tr>
                      ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>

        <footer className="modal-foot">
          {step === "map" && !busy && (
            <>
              <button className="btn btn-ghost" onClick={() => setStep("upload")}>‹ Another file</button>
              <button className="btn btn-secondary" onClick={excel}>Download as Excel</button>
              <span className="grow" />
              {unmet.length > 0 && <span className="small err-text">Still needed: {unmet.map((f) => f.label).join(", ")}</span>}
              <button className="btn btn-primary" disabled={unmet.length > 0 || included === 0} onClick={runCheck}>
                Check {included} row{included === 1 ? "" : "s"} ›
              </button>
            </>
          )}
          {step === "check" && !busy && (
            <>
              <button className="btn btn-ghost" onClick={() => setStep("map")}>‹ Back to columns</button>
              <span className="grow" />
              <button className="btn btn-primary" disabled={check.new + check.updates === 0} onClick={commit}>
                Import {check.new + check.updates} row{check.new + check.updates === 1 ? "" : "s"}
              </button>
            </>
          )}
          {step === "upload" && !busy && <button className="btn btn-ghost" onClick={onClose}>Cancel</button>}
        </footer>
      </div>
    </div>
  );
}
