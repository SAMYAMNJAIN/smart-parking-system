import { useEffect, useState } from "react";
import { Bar, BarChart, CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, fmt, type Reservation, type User } from "../services/api";
import { useAuth } from "../auth";

const BLUE = "#2a6fdb", ORANGE = "#e8833a";

function Stat({ label, value }: { label: string; value: any }) {
  return <div className="stat"><span className="muted small">{label}</span><b>{value}</b></div>;
}

export default function Admin() {
  const { user } = useAuth();
  const isAdmin = user?.role === "admin";
  const [a, setA] = useState<any>(null);
  const [dbi, setDbi] = useState<any>(null);
  const [bench, setBench] = useState<any>(null);
  const [users, setUsers] = useState<User[]>([]);
  const [res, setRes] = useState<Reservation[]>([]);
  const [err, setErr] = useState("");

  useEffect(() => {
    api("/admin/analytics").then(setA).catch(e => setErr(e.message));
    api("/admin/benchmarks").then(setBench).catch(() => {});
    api<Reservation[]>("/reservations?limit=50").then(setRes).catch(() => {});
    if (isAdmin) {
      api("/admin/db-info").then(setDbi).catch(() => {});
      api<User[]>("/admin/users").then(setUsers).catch(() => {});
    }
  }, [isAdmin]);

  const setRole = async (id: string, role: string) => {
    await api(`/admin/users/${id}/role`, { method: "PATCH", body: JSON.stringify({ role }) });
    setUsers(users.map(u => (u.id === id ? { ...u, role: role as any } : u)));
  };

  const benchRows = bench && (bench.standalone || bench.sharded)
    ? Object.keys((bench.standalone || bench.sharded).workloads).map(w => ({
        workload: w.replace(/_/g, " "),
        standalone: bench.standalone?.workloads[w]?.avg_ms ?? null,
        sharded: bench.sharded?.workloads[w]?.avg_ms ?? null,
        shards: bench.sharded?.workloads[w]?.shards_contacted ?? "-",
      })).filter(r => !r.workload.startsWith("insert"))
    : [];

  if (err) return <div className="card error">{err}</div>;
  if (!a) return <div className="card">Loading analytics…</div>;
  const t = a.totals;

  return (
    <div className="stack">
      <section className="card">
        <h2>{isAdmin ? "Admin dashboard" : "Operator dashboard"}</h2>
        <div className="stats">
          <Stat label="Locations" value={t.locations} />
          <Stat label="Slots" value={t.slots} />
          <Stat label="Available now" value={t.slots_by_status?.available ?? 0} />
          <Stat label="Reservations" value={t.reservations} />
          <Stat label="Revenue (₹)" value={t.revenue.toLocaleString("en-IN")} />
          <Stat label="Users" value={t.users} />
        </div>
      </section>

      <div className="grid-2">
        <section className="card">
          <h3>Occupancy by location (top 15, %)</h3>
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={a.occupancy_by_location} layout="vertical" margin={{ left: 40 }}>
              <CartesianGrid strokeDasharray="3 3" horizontal={false} />
              <XAxis type="number" domain={[0, 100]} />
              <YAxis type="category" dataKey="parking_name" width={170} tick={{ fontSize: 11 }} />
              <Tooltip /><Bar dataKey="occupancy_pct" fill={BLUE} name="Occupied %" />
            </BarChart>
          </ResponsiveContainer>
        </section>
        <section className="card">
          <h3>Peak reservation start hours (IST)</h3>
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={a.peak_hours}>
              <CartesianGrid strokeDasharray="3 3" vertical={false} />
              <XAxis dataKey="hour" /><YAxis /><Tooltip />
              <Bar dataKey="reservations" fill={ORANGE} />
            </BarChart>
          </ResponsiveContainer>
        </section>
      </div>

      <section className="card">
        <h3>Reservations per day (last 14 days)</h3>
        <ResponsiveContainer width="100%" height={240}>
          <LineChart data={a.daily}>
            <CartesianGrid strokeDasharray="3 3" vertical={false} />
            <XAxis dataKey="date" /><YAxis /><Tooltip />
            <Line dataKey="reservations" stroke={BLUE} strokeWidth={2} dot={false} />
          </LineChart>
        </ResponsiveContainer>
      </section>

      {isAdmin && dbi && (
        <section className="card">
          <h3>Database deployment</h3>
          <p>Connected to <b className={`pill ${dbi.mode === "sharded" ? "ok" : ""}`}>{dbi.label}</b> · MongoDB {dbi.version} · db <code>{dbi.database}</code></p>
          {dbi.shards && <p>Shards: {dbi.shards.map((s: any) => <code key={s.id}>{s.id} ({s.host})</code>)}</p>}
          {dbi.distribution && (
            <table><thead><tr><th>Collection</th><th>Shard</th><th>Documents</th></tr></thead><tbody>
              {Object.entries(dbi.distribution).flatMap(([c, rows]: any) => Array.isArray(rows)
                ? rows.map((r: any) => <tr key={c + r.shard}><td>{c}</td><td>{r.shard}</td><td>{r.documents}</td></tr>)
                : [<tr key={c}><td>{c}</td><td colSpan={2}>{String(rows)}</td></tr>])}
            </tbody></table>
          )}
          <p className="muted small">Collections: {Object.entries(dbi.collections).map(([k, v]) => `${k}=${v}`).join(" · ")}</p>
        </section>
      )}

      <section className="card">
        <h3>Benchmark: standalone vs sharded (average latency, ms — lower is better)</h3>
        {benchRows.length === 0 ? <p className="muted">No benchmark measured yet. Run <code>python benchmarks/run_benchmark.py</code>.</p> : (
          <>
            {!bench.standalone && <p className="error">Standalone: not measured</p>}
            {!bench.sharded && <p className="error">Sharded: not measured</p>}
            <ResponsiveContainer width="100%" height={320}>
              <BarChart data={benchRows}>
                <CartesianGrid strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="workload" tick={{ fontSize: 10 }} interval={0} height={60} />
                <YAxis /><Tooltip /><Legend />
                <Bar dataKey="standalone" fill={BLUE} name="Standalone" />
                <Bar dataKey="sharded" fill={ORANGE} name="Sharded (mongos)" />
              </BarChart>
            </ResponsiveContainer>
            <p className="muted small">Measured: standalone {bench.standalone?.timestamp ?? "—"}, sharded {bench.sharded?.timestamp ?? "—"}.
              Shards contacted (sharded): {benchRows.map(r => `${r.workload}: ${r.shards}`).join(" · ")}</p>
          </>
        )}
      </section>

      <section className="card">
        <h3>Recent reservations {isAdmin ? "(all)" : "(your locations)"}</h3>
        <table><thead><tr><th>Parking</th><th>Slot</th><th>From</th><th>To</th><th>₹</th><th>Status</th></tr></thead>
          <tbody>{res.map(r => <tr key={r.id}><td>{r.parking_name}</td><td>{r.slot_number}</td><td>{fmt(r.start_time)}</td>
            <td>{fmt(r.end_time)}</td><td>{r.amount}</td><td><span className={`pill ${r.display_status}`}>{r.display_status}</span></td></tr>)}</tbody>
        </table>
      </section>

      {isAdmin && (
        <section className="card">
          <h3>Users</h3>
          <table><thead><tr><th>Name</th><th>Email</th><th>Role</th></tr></thead>
            <tbody>{users.map(u => <tr key={u.id}><td>{u.name}</td><td>{u.email}</td><td>
              <select value={u.role} disabled={u.id === user?.id} onChange={e => setRole(u.id, e.target.value)}>
                <option>user</option><option>operator</option><option>admin</option></select></td></tr>)}</tbody>
          </table>
        </section>
      )}
    </div>
  );
}
