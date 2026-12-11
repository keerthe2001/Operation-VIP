import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, fmtDate, shiftLabel } from "../api.js";
import { Alert, DeptTag, Empty, SearchBox } from "../components.jsx";

export default function StudentPortal() {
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
      .get(`/student/${encodeURIComponent(q)}`)
      .then(setData)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, [q]);

  return (
    <div className="container page narrow">
      <header className="page-head">
        <p className="eyebrow">Student portal</p>
        <h1>Find your seat</h1>
        <p className="muted">Search with your register number.</p>
      </header>
      <SearchBox
        key={q}
        initial={q}
        label="Register number"
        placeholder="Register number, e.g. 26BCA001"
        loading={loading}
        onSearch={(v) => setParams({ q: v })}
      />
      <Alert kind="error">{error}</Alert>

      {data && (
        <div className="card result-card">
          <div className="person">
            <div className="avatar">{data.student.name[0]}</div>
            <div>
              <h2>{data.student.name}</h2>
              <p className="muted">
                <span className="mono">{data.student.reg_no}</span> · <DeptTag dept={data.student.dept} /> · Year{" "}
                {data.student.year}
              </p>
            </div>
          </div>
          {data.allocations.length === 0 ? (
            <Empty title="No seat allotted yet">
              Seating is published by the exam cell before each exam. Please check again later.
            </Empty>
          ) : (
            <>
              <div className="seat-cards">
                {data.allocations.map((a, i) => (
                  <div className="seat-card" key={i}>
                    <div>
                      <span className="muted small">{fmtDate(a.date)} · {shiftLabel(a.shift)}</span>
                      <strong>{a.subject_name}</strong>
                      <span className="mono small">{a.subject_code}</span>
                    </div>
                    <div className="seat-where">
                      <span>{a.building} · Room {a.room_no}</span>
                      <span className="seat-no">Seat {a.seat_no}</span>
                    </div>
                  </div>
                ))}
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr><th>Date</th><th>Shift</th><th>Subject</th><th>Building</th><th>Room</th><th>Seat</th></tr>
                  </thead>
                  <tbody>
                    {data.allocations.map((a, i) => (
                      <tr key={i}>
                        <td>{fmtDate(a.date)}</td>
                        <td>{a.shift}</td>
                        <td><span className="mono">{a.subject_code}</span> {a.subject_name}</td>
                        <td>{a.building}</td>
                        <td>{a.room_no}</td>
                        <td><strong>{a.seat_no}</strong></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
