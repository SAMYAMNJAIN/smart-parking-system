import { useEffect, useState } from "react";
import { api, fmt, type Reservation } from "../services/api";

export default function MyReservations() {
  const [rows, setRows] = useState<Reservation[] | null>(null);
  const [err, setErr] = useState("");
  const load = () => api<Reservation[]>("/reservations/me").then(setRows).catch(e => setErr(e.message));
  useEffect(() => { load(); }, []);

  const cancel = async (id: string) => {
    if (!confirm("Cancel this reservation?")) return;
    try { await api(`/reservations/${id}/cancel`, { method: "PATCH" }); load(); } catch (e: any) { setErr(e.message); }
  };

  return (
    <section className="card">
      <h2>My reservations</h2>
      {err && <div className="error">{err}</div>}
      {!rows ? <p className="muted">Loading…</p> : rows.length === 0 ? <p className="muted">No reservations yet.</p> : (
        <table>
          <thead><tr><th>Parking</th><th>Slot</th><th>From</th><th>To</th><th>Amount</th><th>Status</th><th /></tr></thead>
          <tbody>
            {rows.map(r => (
              <tr key={r.id}>
                <td>{r.parking_name}</td><td>{r.slot_number}</td><td>{fmt(r.start_time)}</td><td>{fmt(r.end_time)}</td>
                <td>₹{r.amount}</td><td><span className={`pill ${r.display_status}`}>{r.display_status}</span></td>
                <td>{(r.display_status === "confirmed" || r.display_status === "active") &&
                  <button className="ghost danger" onClick={() => cancel(r.id)}>Cancel</button>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
