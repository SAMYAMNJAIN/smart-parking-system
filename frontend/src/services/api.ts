export const API_URL = (import.meta.env.VITE_API_URL as string) || "http://127.0.0.1:8000";

export type User = { id: string; name: string; email: string; role: "user" | "operator" | "admin"; phone?: string };
export type Parking = {
  id: string; parking_name: string; city: string; address?: string;
  location: { type: string; coordinates: [number, number] };
  price_per_hour: number; total_slots: number; available_slots: number; distance_km?: number;
  slot_counts?: Record<string, number>; operator_ids?: string[];
};
export type Slot = {
  id: string; parking_id: string; slot_number: string; status: string; slot_type?: string;
  price_per_hour?: number; bookable?: boolean; reserved_in_window?: boolean;
};
export type Reservation = {
  id: string; parking_name?: string; slot_number?: string; slot_id: string; parking_id: string;
  start_time: string; end_time: string; status: string; display_status: string; amount: number;
};
export type Vehicle = { id: string; registration_number: string; vehicle_type: string; model?: string };

export function getToken() {
  return localStorage.getItem("token");
}

export async function api<T = any>(path: string, opts: RequestInit = {}): Promise<T> {
  const headers: Record<string, string> = { "Content-Type": "application/json", ...(opts.headers as any) };
  const t = getToken();
  if (t) headers.Authorization = `Bearer ${t}`;
  const res = await fetch(`${API_URL}${path}`, { ...opts, headers });
  const text = await res.text();
  const data = text ? JSON.parse(text) : null;
  if (!res.ok) {
    if (res.status === 401 && t) {
      localStorage.removeItem("token");
      localStorage.removeItem("user");
    }
    const d = data?.detail;
    const msg = Array.isArray(d) ? d.map((x: any) => x.msg).join("; ") : d || res.statusText;
    throw new Error(msg);
  }
  return data as T;
}

export const wsUrl = () => API_URL.replace(/^http/, "ws") + "/ws/slots";

export const fmt = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" });

/** value for <input type="datetime-local"> in local time */
export function toLocalInput(d: Date) {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}`;
}
