import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, fmtDate, timeRange } from "../api.js";
import { Alert, DeptTag, Empty, SearchBox } from "../components.jsx";

export default function FacultyPortal() {
  const [params, setParams] = useSearchParams();
  const q = params.get("q") || "";
  const [data, setData] = useState(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!q) return;
    setLoading(true);
    setError("");
    setData(null);
    api
      .get(`/faculty/${encodeURIComponent(q)}`)
      .then(setData)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [q]);

  return (
    <div className="container page narrow">
      <header className="page-head">
        <p className="eyebrow">Faculty portal</p>
        <h1>Your invigilation duties</h1>
        <p className="muted">Search with your staff code.</p>
      </header>
      <SearchBox
        key={q}
        initial={q}
        label="Staff code"
        placeholder="Staff code, e.g. ST001"
        loading={loading}
        onSearch={(v) => setParams({ q: v })}
      />
      <Alert kind="error">{error}</Alert>

      {data && (
        <div className="card result-card">
          <div className="person">
            <div className="avatar">{data.faculty.name[0]}</div>
            <div>
              <h2>{data.faculty.name}</h2>
              <p className="muted">
                <span className="mono">{data.faculty.staff_code}</span> · <DeptTag dept={data.faculty.dept} />
                {" · "}
                {data.duties.length} {data.duties.length === 1 ? "duty" : "duties"}
              </p>
            </div>
          </div>
          {data.duties.length === 0 ? (
            <Empty title="No duties assigned yet" />
          ) : (
            <div className="table-wrap">
              <table className="stack-mobile">
                <thead>
                  <tr><th>Date</th><th>Shift</th><th>Building</th><th>Room</th><th>Subjects</th></tr>
                </thead>
                <tbody>
                  {data.duties.map((d, i) => (
                    <tr key={i}>
                      <td data-label="Date">{fmtDate(d.date)}</td>
                      <td data-label="Shift">
                        {d.shift}
                        {d.start_time && <span className="muted small"> · {timeRange(d.start_time, d.end_time)}</span>}
                      </td>
                      <td data-label="Building">
                        {d.building}
                        {d.floor && <span className="muted small"> · {d.floor}</span>}
                      </td>
                      <td data-label="Room"><strong>{d.room_no}</strong></td>
                      <td data-label="Subjects" className="mono small">{d.subjects.join(", ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
