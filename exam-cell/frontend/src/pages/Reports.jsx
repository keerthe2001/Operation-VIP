import { useCallback, useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api, fmtDate, shiftLabel, timeRange, useSettings } from "../api.js";
import { Alert, Crest, Empty } from "../components.jsx";

function MoveRow({ seat, rooms, onSave, onCancel }) {
  const [roomId, setRoomId] = useState(String(seat.room_id));
  const [seatNo, setSeatNo] = useState(seat.seat_no);
  const cap = rooms.find((r) => String(r.id) === roomId)?.capacity || 1;
  return (
    <tr className="row-editing no-print">
      <td colSpan={7}>
        <form
          className="move-form"
          onSubmit={(e) => {
            e.preventDefault();
            onSave(+roomId, +seatNo);
          }}
        >
          <strong className="mono">{seat.reg_no}</strong> {seat.name} → move to
          <select value={roomId} onChange={(e) => setRoomId(e.target.value)} aria-label="Room">
            {rooms.map((r) => (
              <option key={r.id} value={r.id}>{r.building} {r.room_no}</option>
            ))}
          </select>
          seat
          <input type="number" min="1" max={cap} value={seatNo} onChange={(e) => setSeatNo(e.target.value)} aria-label="Seat" />
          <button className="btn btn-primary btn-sm">Move</button>
          <button type="button" className="btn btn-ghost btn-sm" onClick={onCancel}>Cancel</button>
          <span className="muted small">If the seat is taken, the two students swap.</span>
        </form>
      </td>
    </tr>
  );
}

export default function Reports() {
  const brand = useSettings();
  const [params, setParams] = useSearchParams();
  const [slots, setSlots] = useState(null);
  const [report, setReport] = useState(null);
  const [msg, setMsg] = useState({});
  const [editMode, setEditMode] = useState(false);
  const [moving, setMoving] = useState(null);
  const [rooms, setRooms] = useState([]);
  const [faculty, setFaculty] = useState([]);
  const [find, setFind] = useState("");
  const [range, setRange] = useState({ from: "", to: "" });
  const date = params.get("date");
  const shift = params.get("shift");

  useEffect(() => {
    api.get("/slots").then((s) => {
      setSlots(s);
      if (!date && s.length) setParams({ date: s[0].date, shift: s[0].shift }, { replace: true });
      if (s.length) setRange({ from: s[0].date, to: s[s.length - 1].date });
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const loadReport = useCallback(() => {
    if (!date || !shift) return;
    api.get("/report", { date, shift }).then(setReport).catch((e) => setMsg({ error: e.message }));
  }, [date, shift]);

  useEffect(() => {
    setReport(null);
    setMsg({});
    setMoving(null);
    loadReport();
  }, [loadReport]);

  useEffect(() => {
    if (!editMode) return;
    api.get("/rooms").then(setRooms);
    api.get("/faculty").then(setFaculty);
  }, [editMode]);

  async function moveSeat(seat, roomId, seatNo) {
    try {
      const res = await api.put(`/allocations/${seat.id}`, { room_id: roomId, seat_no: seatNo });
      setMsg({ ok: `${seat.reg_no} moved.${res.swapped ? ` Swapped with ${res.swapped}.` : ""}` });
      setMoving(null);
      loadReport();
    } catch (e) {
      setMsg({ error: e.message });
    }
  }

  async function setInvigilator(room, facultyId) {
    try {
      await api.put("/invigilation", { date, shift: +shift, room_id: room.room_id, faculty_id: facultyId ? +facultyId : null });
      setMsg({ ok: `Invigilator updated for ${room.building} ${room.room_no}.` });
      loadReport();
    } catch (e) {
      setMsg({ error: e.message });
    }
  }

  const busy = useMemo(() => {
    const m = {};
    for (const r of report?.rooms || []) if (r.invigilator) m[r.invigilator.id] = `${r.building} ${r.room_no}`;
    return m;
  }, [report]);

  const matches = useMemo(() => {
    const q = find.trim().toLowerCase();
    if (!q || !report) return [];
    const out = [];
    for (const r of report.rooms)
      for (const s of r.seats)
        if (s.reg_no.toLowerCase().includes(q) || s.name.toLowerCase().includes(q)) out.push({ ...s, room: r });
    return out.slice(0, 20);
  }, [find, report]);

  const current = `${date}|${shift}`;
  const time = report ? timeRange(report.start_time, report.end_time) : "";
  const totals = report?.occupancy.reduce(
    (a, o) => ({ ...a, seats: a.seats + o.capacity, filled: a.filled + o.filled, [o.status]: (a[o.status] || 0) + 1 }),
    { seats: 0, filled: 0 }
  );

  return (
    <>
      <header className="page-head row no-print">
        <div>
          <p className="eyebrow">Admin</p>
          <h1>Reports</h1>
        </div>
        {report?.rooms.length > 0 && (
          <div className="btn-row">
            <button className={editMode ? "btn btn-primary" : "btn btn-secondary"} onClick={() => setEditMode(!editMode)}>
              {editMode ? "Done editing" : "Edit seating"}
            </button>
            <button
              className="btn btn-secondary"
              onClick={() =>
                api.download("/report/csv", { date, shift }, `allocation_${date}_shift${shift}.csv`).catch((e) => setMsg({ error: e.message }))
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
        <div className="report-tools no-print">
          <label className="field">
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
          </label>
          <label className="field">
            <span>Find a student in this slot</span>
            <input type="search" placeholder="Register no. or name" value={find} onChange={(e) => setFind(e.target.value)} />
          </label>
          <form
            className="range"
            onSubmit={(e) => {
              e.preventDefault();
              api
                .download("/export/csv", { from: range.from, to: range.to }, `allocation_${range.from}_to_${range.to}.csv`)
                .catch((err) => setMsg({ error: err.message }));
            }}
          >
            <label className="field"><span>Export from</span><input type="date" required value={range.from} onChange={(e) => setRange({ ...range, from: e.target.value })} /></label>
            <label className="field"><span>to</span><input type="date" required value={range.to} onChange={(e) => setRange({ ...range, to: e.target.value })} /></label>
            <button className="btn btn-secondary">Download CSV</button>
          </form>
        </div>
      )}

      {matches.length > 0 && (
        <div className="card matches no-print">
          {matches.map((s) => (
            <a key={s.id} href={`#room-${s.room.room_id}`}>
              <span className="mono">{s.reg_no}</span> {s.name} → {s.room.building} {s.room.room_no}, seat <strong>{s.seat_no}</strong>
            </a>
          ))}
        </div>
      )}
      {find.trim() && matches.length === 0 && report && <p className="muted no-print">No student in this slot matches “{find}”.</p>}

      <Alert kind="error" onClose={() => setMsg({})}>{msg.error}</Alert>
      <Alert kind="success" onClose={() => setMsg({})}>{msg.ok}</Alert>
      {report && report.rooms.length === 0 && <Empty title="No allocation for this slot" />}

      {report?.rooms.length > 0 && (
        <section className="section no-print">
          <div className="section-head">
            <h2>Hall occupancy</h2>
            <span className="muted small">
              {totals.filled} of {totals.seats} seats used · {totals.Full || 0} full · {totals["Partly filled"] || 0} partly filled ·{" "}
              {totals.Empty || 0} free
            </span>
          </div>
          <div className="table-wrap card flush">
            <table>
              <thead>
                <tr><th>Building</th><th>Floor</th><th>Room</th><th>Seats used</th><th>Status</th><th>Invigilator</th></tr>
              </thead>
              <tbody>
                {report.occupancy.map((o) => (
                  <tr key={o.room_id}>
                    <td>{o.building}</td>
                    <td>{o.floor || <span className="muted">—</span>}</td>
                    <td className="mono">{o.filled ? <a href={`#room-${o.room_id}`}>{o.room_no}</a> : o.room_no}</td>
                    <td>
                      <div className="meter"><span style={{ width: `${(100 * o.filled) / o.capacity}%` }} /></div>
                      <span className="small">{o.filled} / {o.capacity}</span>
                    </td>
                    <td><span className={`status status-${o.status.split(" ")[0].toLowerCase()}`}>{o.status}</span></td>
                    <td>{o.invigilator || <span className="muted">—</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}

      <div className="report">
        {report?.rooms.map((r) => {
          const subjects = [...new Map(r.seats.map((s) => [s.subject_code, s.subject_name])).entries()];
          return (
            <article className="room-page card" key={r.room_id} id={`room-${r.room_id}`}>
              <header className="rp-head">
                <Crest size={44} />
                <div>
                  <h2>{brand.college_name}</h2>
                  <p>{brand.exam_cell_name} · Seating Arrangement</p>
                </div>
              </header>
              <div className="rp-meta">
                <div><span>Date</span><strong>{fmtDate(report.date)}</strong></div>
                <div><span>Shift</span><strong>{report.shift}{time && ` (${time})`}</strong></div>
                <div><span>Building</span><strong>{r.building}{r.floor && `, ${r.floor}`}</strong></div>
                <div><span>Room</span><strong>{r.room_no}</strong></div>
                <div><span>Students</span><strong>{r.seats.length} / {r.capacity}</strong></div>
              </div>
              <div className="rp-invig">
                <span>Invigilator</span>
                {editMode ? (
                  <select
                    className="no-print"
                    value={r.invigilator?.id || ""}
                    onChange={(e) => setInvigilator(r, e.target.value)}
                  >
                    <option value="">— Not assigned —</option>
                    {faculty.map((f) => (
                      <option key={f.id} value={f.id} disabled={busy[f.id] && f.id !== r.invigilator?.id}>
                        {f.name} ({f.staff_code}, {f.dept}) · {f.duties} duties{busy[f.id] && f.id !== r.invigilator?.id ? ` · in ${busy[f.id]}` : ""}
                      </option>
                    ))}
                  </select>
                ) : null}
                <strong className={editMode ? "print-only" : ""}>
                  {r.invigilator ? `${r.invigilator.name} (${r.invigilator.staff_code}, ${r.invigilator.dept})` : "Not assigned"}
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
                  {r.seats.map((s) =>
                    moving === s.id ? (
                      <MoveRow
                        key={s.id}
                        seat={{ ...s, room_id: r.room_id }}
                        rooms={rooms}
                        onSave={(roomId, seatNo) => moveSeat(s, roomId, seatNo)}
                        onCancel={() => setMoving(null)}
                      />
                    ) : (
                      <tr key={s.id} className={find && matches.some((m) => m.id === s.id) ? "row-hit" : ""}>
                        <td>{s.seat_no}</td>
                        <td className="mono">{s.reg_no}</td>
                        <td>{s.name}</td>
                        <td>{s.dept}</td>
                        <td>{s.year}</td>
                        <td className="mono">{s.subject_code}</td>
                        <td className="sig">
                          {editMode && (
                            <button className="btn btn-secondary btn-sm no-print" onClick={() => setMoving(s.id)}>Move</button>
                          )}
                        </td>
                      </tr>
                    )
                  )}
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
