import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, fmtDate, shiftLabel, timeRange } from "../api.js";
import { Alert, Crest, DeptTag, Empty, SearchBox } from "../components.jsx";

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

  const s = data?.student;
  const list = data?.allocations || [];

  return (
    <div className="container page narrow">
      <header className="page-head no-print">
        <p className="eyebrow">Student portal</p>
        <h1>Find your seat</h1>
        <p className="muted">Search with your register number.</p>
      </header>
      <div className="no-print">
        <SearchBox
          key={q}
          initial={q}
          label="Register number"
          placeholder="Register number, e.g. 26BCA001"
          loading={loading}
          onSearch={(v) => setParams({ q: v })}
        />
      </div>
      <Alert kind="error">{error}</Alert>

      {data && (
        <div className="card result-card seat-slip">
          <header className="slip-head print-only">
            <Crest size={40} />
            <div>
              <h2>SSS Jain College</h2>
              <p>Examination Cell · Exam Seat Slip</p>
            </div>
          </header>
          <div className="person">
            <div className="avatar no-print">{s.name[0]}</div>
            <div>
              <h2>{s.name}</h2>
              <p className="muted">
                <span className="mono">{s.reg_no}</span> · <DeptTag dept={s.dept} /> · Year {s.year}
              </p>
            </div>
            {list.length > 0 && (
              <button className="btn btn-secondary no-print push-right" onClick={() => window.print()}>
                Print seat slip
              </button>
            )}
          </div>
          {!s.eligible && (
            <Alert kind="warning">You are not listed as eligible for these exams. Please contact the exam cell.</Alert>
          )}
          {list.length === 0 ? (
            <Empty title="No seat allotted yet">
              Seating is published by the exam cell before each exam. Please check again later.
            </Empty>
          ) : (
            <>
              <div className="seat-cards">
                {list.map((a, i) => (
                  <div className="seat-card" key={i}>
                    <div>
                      <span className="muted small">
                        {fmtDate(a.date)} · {shiftLabel(a.shift)}
                        {a.start_time && ` · ${timeRange(a.start_time, a.end_time)}`}
                      </span>
                      <strong>{a.subject_name}</strong>
                      <span className="mono small">{a.subject_code}</span>
                    </div>
                    <div className="seat-where">
                      <span>
                        {a.building}
                        {a.floor && ` · ${a.floor}`} · Room {a.room_no}
                      </span>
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
                    {list.map((a, i) => (
                      <tr key={i}>
                        <td className="nowrap">
                          {fmtDate(a.date)}
                          {a.start_time && <div className="muted small">{timeRange(a.start_time, a.end_time)}</div>}
                        </td>
                        <td>{a.shift}</td>
                        <td><span className="mono">{a.subject_code}</span> {a.subject_name}</td>
                        <td>
                          {a.building}
                          {a.floor && <div className="muted small">{a.floor}</div>}
                        </td>
                        <td>{a.room_no}</td>
                        <td><strong>{a.seat_no}</strong></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="slip-note print-only">
                Bring this slip and your college ID card. Reach the hall 15 minutes before the exam starts.
              </p>
            </>
          )}
        </div>
      )}
    </div>
  );
}
