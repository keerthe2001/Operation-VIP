import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, fmtDate, shiftLabel } from "../api.js";
import { Alert, Crest, Empty } from "../components.jsx";

export default function Reports() {
  const [params, setParams] = useSearchParams();
  const [slots, setSlots] = useState(null);
  const [report, setReport] = useState(null);
  const [error, setError] = useState("");
  const date = params.get("date");
  const shift = params.get("shift");

  useEffect(() => {
    api.get("/slots").then((s) => {
      setSlots(s);
      if (!date && s.length) setParams({ date: s[0].date, shift: s[0].shift }, { replace: true });
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (!date || !shift) return;
    setReport(null);
    setError("");
    api.get("/report", { date, shift }).then(setReport).catch((e) => setError(e.message));
  }, [date, shift]);

  const current = `${date}|${shift}`;

  return (
    <>
      <header className="page-head row no-print">
        <div>
          <p className="eyebrow">Admin</p>
          <h1>Reports</h1>
        </div>
        {report?.rooms.length > 0 && (
          <div className="btn-row">
            <button
              className="btn btn-secondary"
              onClick={() =>
                api.download("/report/csv", { date, shift }, `allocation_${date}_shift${shift}.csv`).catch((e) =>
                  setError(e.message)
                )
              }
            >
              Export CSV
            </button>
            <button className="btn btn-primary" onClick={() => window.print()}>Print</button>
          </div>
        )}
      </header>

      {slots?.length === 0 && <Empty title="Nothing allocated yet">Run an allocation first.</Empty>}

      {slots?.length > 0 && (
        <div className="field inline no-print">
          <span>Slot</span>
          <select
            value={current}
            onChange={(e) => {
              const [d, s] = e.target.value.split("|");
              setParams({ date: d, shift: s });
            }}
          >
            {!slots.some((s) => `${s.date}|${s.shift}` === current) && <option value={current}>—</option>}
            {slots.map((s) => (
              <option key={`${s.date}|${s.shift}`} value={`${s.date}|${s.shift}`}>
                {fmtDate(s.date)} · {shiftLabel(s.shift)} ({s.rooms} rooms)
              </option>
            ))}
          </select>
        </div>
      )}

      <Alert kind="error">{error}</Alert>
      {report && report.rooms.length === 0 && <Empty title="No allocation for this slot" />}

      <div className="report">
        {report?.rooms.map((r) => {
          const subjects = [...new Map(r.seats.map((s) => [s.subject_code, s.subject_name])).entries()];
          return (
            <article className="room-page card" key={`${r.building}-${r.room_no}`}>
              <header className="rp-head">
                <Crest size={44} />
                <div>
                  <h2>SSS Jain College</h2>
                  <p>Examination Cell · Seating Arrangement</p>
                </div>
              </header>
              <div className="rp-meta">
                <div><span>Date</span><strong>{fmtDate(report.date)}</strong></div>
                <div><span>Shift</span><strong>{report.shift}</strong></div>
                <div><span>Building</span><strong>{r.building}</strong></div>
                <div><span>Room</span><strong>{r.room_no}</strong></div>
                <div><span>Students</span><strong>{r.seats.length} / {r.capacity}</strong></div>
              </div>
              <div className="rp-invig">
                <span>Invigilator</span>
                <strong>
                  {r.invigilator
                    ? `${r.invigilator.name} (${r.invigilator.staff_code}, ${r.invigilator.dept})`
                    : "Not assigned"}
                </strong>
              </div>
              <p className="rp-subjects">
                {subjects.map(([c, n]) => (
                  <span key={c}><b>{c}</b> {n}</span>
                ))}
              </p>
              <table className="rp-table">
                <thead>
                  <tr><th>Seat</th><th>Register no.</th><th>Name</th><th>Dept</th><th>Year</th><th>Subject</th><th>Signature</th></tr>
                </thead>
                <tbody>
                  {r.seats.map((s) => (
                    <tr key={s.seat_no}>
                      <td>{s.seat_no}</td>
                      <td className="mono">{s.reg_no}</td>
                      <td>{s.name}</td>
                      <td>{s.dept}</td>
                      <td>{s.year}</td>
                      <td className="mono">{s.subject_code}</td>
                      <td className="sig" />
                    </tr>
                  ))}
                </tbody>
              </table>
              <footer className="rp-foot">
                <span>Present: ______ &nbsp; Absent: ______</span>
                <span>Invigilator's signature: ____________________</span>
              </footer>
            </article>
          );
        })}
      </div>
    </>
  );
}
