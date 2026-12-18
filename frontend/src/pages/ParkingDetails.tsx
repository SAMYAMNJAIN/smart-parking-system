import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, toLocalInput, wsUrl, type Parking, type Slot, type Vehicle } from "../services/api";
import { useAuth } from "../auth";

export default function ParkingDetails() {
  const { id } = useParams();
  const { user } = useAuth();
  const nav = useNavigate();
  const now = new Date(); now.setMinutes(0, 0, 0); now.setHours(now.getHours() + 1);
  const [start, setStart] = useState(toLocalInput(now));
  const [end, setEnd] = useState(toLocalInput(new Date(now.getTime() + 2 * 3600e3)));
  const [parking, setParking] = useState<Parking | null>(null);
  const [slots, setSlots] = useState<Slot[]>([]);
  const [vehicles, setVehicles] = useState<Vehicle[]>([]);
  const [vehicle, setVehicle] = useState("");
  const [picked, setPicked] = useState<Slot | null>(null);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [live, setLive] = useState(false);
  const loadRef = useRef<() => void>(() => {});

  const canManage = user && (user.role === "admin" || (user.role === "operator" && parking?.operator_ids?.includes(user.id)));

  const load = async () => {
    try {
      const s = new Date(start).toISOString(), e = new Date(end).toISOString();
      const [p, sl] = await Promise.all([
        api<Parking>(`/parking/${id}`),
        api<Slot[]>(`/parking-slots/parking/${id}/availability?start_time=${encodeURIComponent(s)}&end_time=${encodeURIComponent(e)}`),
      ]);
      setParking(p); setSlots(sl);
    } catch (e: any) { setMsg({ ok: false, text: e.message }); }
  };
  loadRef.current = load;

  useEffect(() => { load(); }, [id, start, end]);
  useEffect(() => { api<Vehicle[]>("/vehicles").then(setVehicles).catch(() => {}); }, []);
  useEffect(() => {
    const ws = new WebSocket(wsUrl());
    ws.onopen = () => setLive(true);
    ws.onclose = () => setLive(false);
    ws.onmessage = ev => { const m = JSON.parse(ev.data); if (m.parking_id === id) loadRef.current(); };
    return () => ws.close();
  }, [id]);

  const reserve = async () => {
    if (!picked) return;
    setMsg(null);
    try {
      const r = await api("/reservations", { method: "POST", body: JSON.stringify({
        slot_id: picked.id, vehicle_id: vehicle || null,
        start_time: new Date(start).toISOString(), end_time: new Date(end).toISOString() }) });
      setMsg({ ok: true, text: `Reserved ${r.slot_number} · ₹${r.amount}` });
      setPicked(null); load();
      setTimeout(() => nav("/reservations"), 1200);
    } catch (e: any) { setMsg({ ok: false, text: e.message }); }
  };

  const setStatus = async (s: Slot, status: string) => {
    try { await api(`/parking-slots/${s.id}/status`, { method: "PATCH", body: JSON.stringify({ status }) }); load(); }
    catch (e: any) { setMsg({ ok: false, text: e.message }); }
  };

  if (!parking) return <div className="card">{msg ? <div className="error">{msg.text}</div> : "Loading…"}</div>;
  const hours = Math.max(0, (new Date(end).getTime() - new Date(start).getTime()) / 3600e3);

  return (
    <div className="stack">
      <Link to="/" className="muted">← back</Link>
      <section className="card">
        <div className="row wrap">
          <div style={{ marginRight: "auto" }}>
            <h2>{parking.parking_name}</h2>
            <p className="muted">{parking.address || parking.city} · ₹{parking.price_per_hour}/hr · {parking.available_slots}/{parking.total_slots} currently free</p>
          </div>
          <span className={`pill ${live ? "ok" : ""}`}>{live ? "● live updates" : "○ offline"}</span>
        </div>
        <div className="row wrap">
          <label>From<input type="datetime-local" value={start} onChange={e => setStart(e.target.value)} /></label>
          <label>To<input type="datetime-local" value={end} onChange={e => setEnd(e.target.value)} /></label>
          <label>Vehicle
            <select value={vehicle} onChange={e => setVehicle(e.target.value)}>
              <option value="">— none —</option>
              {vehicles.map(v => <option key={v.id} value={v.id}>{v.registration_number}</option>)}
            </select>
          </label>
        </div>
      </section>

      <section className="card">
        <div className="legend"><span className="slot ok" /> bookable <span className="slot bad" /> reserved in window <span className="slot occ" /> occupied now <span className="slot maint" /> maintenance</div>
        <div className="slots">
          {slots.map(s => {
            const cls = s.status === "maintenance" ? "maint" : s.reserved_in_window ? "bad" : s.status === "occupied" ? "occ ok" : "ok";
            return (
              <div key={s.id} className="slot-wrap">
                <button className={`slot ${cls} ${picked?.id === s.id ? "picked" : ""}`} disabled={!s.bookable}
                  onClick={() => setPicked(s)} title={`${s.slot_type || ""} · ${s.status}`}>{s.slot_number}</button>
                {canManage && (
                  <select value={s.status} onChange={e => setStatus(s, e.target.value)} className="tiny">
                    {["available", "occupied", "reserved", "maintenance"].map(o => <option key={o}>{o}</option>)}
                  </select>
                )}
              </div>
            );
          })}
        </div>
        {msg && <div className={msg.ok ? "success" : "error"}>{msg.text}</div>}
        <div className="row">
          <span className="muted" style={{ marginRight: "auto" }}>
            {picked ? `Slot ${picked.slot_number} · ${hours.toFixed(1)} h · ₹${(hours * (picked.price_per_hour || parking.price_per_hour)).toFixed(2)}` : "Pick a green slot"}
          </span>
          <button disabled={!picked || hours <= 0} onClick={reserve}>Reserve</button>
        </div>
      </section>
    </div>
  );
}
