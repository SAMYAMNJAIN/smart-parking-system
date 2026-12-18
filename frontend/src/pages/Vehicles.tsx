import { useEffect, useState } from "react";
import { Trash2 } from "lucide-react";
import { api, type Vehicle } from "../services/api";
import { useAuth } from "../auth";

export default function Vehicles() {
  const { user } = useAuth();
  const [rows, setRows] = useState<Vehicle[]>([]);
  const [f, setF] = useState({ registration_number: "", vehicle_type: "car", model: "" });
  const [err, setErr] = useState("");
  const load = () => api<Vehicle[]>("/vehicles").then(setRows).catch(e => setErr(e.message));
  useEffect(() => { load(); }, []);

  const add = async (e: React.FormEvent) => {
    e.preventDefault(); setErr("");
    try {
      await api("/vehicles", { method: "POST", body: JSON.stringify({ ...f, model: f.model || null }) });
      setF({ registration_number: "", vehicle_type: "car", model: "" }); load();
    } catch (e: any) { setErr(e.message); }
  };
  const del = async (id: string) => { await api(`/vehicles/${id}`, { method: "DELETE" }); load(); };

  return (
    <div className="grid-2">
      <section className="card">
        <h2>My vehicles</h2>
        {rows.length === 0 ? <p className="muted">No vehicles yet.</p> : (
          <ul className="list">
            {rows.map(v => (
              <li key={v.id}><div><strong>{v.registration_number}</strong> <span className="muted small">{v.vehicle_type} {v.model}</span></div>
                <button className="ghost danger" onClick={() => del(v.id)}><Trash2 size={16} /></button></li>
            ))}
          </ul>
        )}
        <form onSubmit={add} className="row wrap">
          <input placeholder="KA09AB1234" value={f.registration_number} required minLength={4}
            onChange={e => setF({ ...f, registration_number: e.target.value })} />
          <select value={f.vehicle_type} onChange={e => setF({ ...f, vehicle_type: e.target.value })}>
            <option>car</option><option>bike</option><option>ev</option>
          </select>
          <input placeholder="Model (optional)" value={f.model} onChange={e => setF({ ...f, model: e.target.value })} />
          <button>Add</button>
        </form>
        {err && <div className="error">{err}</div>}
      </section>
      <section className="card">
        <h2>Profile</h2>
        <p><b>{user?.name}</b></p><p className="muted">{user?.email}</p><p>Role: {user?.role}</p>
      </section>
    </div>
  );
}
