import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { CircleMarker, MapContainer, Popup, TileLayer, useMap } from "react-leaflet";
import { Crosshair } from "lucide-react";
import { api, type Parking } from "../services/api";

const PLACES: Record<string, [number, number]> = { Mysuru: [12.2958, 76.6394], Bengaluru: [12.9716, 77.5946] };

function Recenter({ c }: { c: [number, number] }) {
  const map = useMap();
  useEffect(() => { map.setView(c, 13); }, [c[0], c[1]]);
  return null;
}

export default function FindParking() {
  const [center, setCenter] = useState<[number, number]>(PLACES.Mysuru);
  const [radius, setRadius] = useState(5);
  const [items, setItems] = useState<Parking[]>([]);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");

  const search = async (c = center) => {
    setLoading(true); setErr("");
    try {
      setItems(await api<Parking[]>(`/parking/nearby?lat=${c[0]}&lng=${c[1]}&radius_km=${radius}&limit=50`));
    } catch (e: any) { setErr(e.message); } finally { setLoading(false); }
  };
  useEffect(() => { search(); }, [center[0], center[1], radius]);

  const locate = () => navigator.geolocation?.getCurrentPosition(
    p => setCenter([p.coords.latitude, p.coords.longitude]),
    () => setErr("Location permission denied - showing selected city"));

  return (
    <div className="grid-2">
      <section className="card">
        <div className="row wrap">
          <h2 style={{ marginRight: "auto" }}>Nearby parking</h2>
          <select onChange={e => setCenter(PLACES[e.target.value])}>
            {Object.keys(PLACES).map(p => <option key={p}>{p}</option>)}
          </select>
          <select value={radius} onChange={e => setRadius(+e.target.value)}>
            {[1, 2, 5, 10, 20].map(r => <option key={r} value={r}>{r} km</option>)}
          </select>
          <button className="ghost" onClick={locate} title="Use my location"><Crosshair size={16} /></button>
        </div>
        {err && <div className="error">{err}</div>}
        {loading ? <p className="muted">Searching…</p> : items.length === 0 ? <p className="muted">No parking within {radius} km.</p> : (
          <ul className="list">
            {items.map(p => (
              <li key={p.id}>
                <Link to={`/parking/${p.id}`}>
                  <strong>{p.parking_name}</strong>
                  <span className="muted small">{p.address || p.city} · {p.distance_km} km · ₹{p.price_per_hour}/hr</span>
                </Link>
                <span className={`pill ${p.available_slots ? "ok" : "bad"}`}>{p.available_slots}/{p.total_slots} free</span>
              </li>
            ))}
          </ul>
        )}
      </section>
      <section className="card map-card">
        <MapContainer center={center} zoom={13} style={{ height: "100%", minHeight: 480 }}>
          <Recenter c={center} />
          <TileLayer attribution="&copy; OpenStreetMap contributors" url="https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png" />
          <CircleMarker center={center} radius={6} pathOptions={{ color: "#111" }}><Popup>Search centre</Popup></CircleMarker>
          {items.map(p => (
            <CircleMarker key={p.id} center={[p.location.coordinates[1], p.location.coordinates[0]]} radius={10}
              pathOptions={{ color: p.available_slots ? "#16a34a" : "#dc2626", fillOpacity: 0.7 }}>
              <Popup><b>{p.parking_name}</b><br />{p.available_slots}/{p.total_slots} free · ₹{p.price_per_hour}/hr<br />
                <Link to={`/parking/${p.id}`}>View slots</Link></Popup>
            </CircleMarker>
          ))}
        </MapContainer>
      </section>
    </div>
  );
}
