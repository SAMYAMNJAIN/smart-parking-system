import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../services/api";
import { useAuth } from "../auth";

export default function Register() {
  const { login } = useAuth();
  const nav = useNavigate();
  const [f, setF] = useState({ name: "", email: "", password: "", phone: "" });
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);
  const set = (k: string) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true); setErr("");
    try {
      await api("/auth/register", { method: "POST", body: JSON.stringify({ ...f, phone: f.phone || null }) });
      await login(f.email, f.password);
      nav("/");
    } catch (e: any) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <div className="auth-card card">
      <h2>Create account</h2>
      <form onSubmit={submit} className="stack">
        <label>Name<input value={f.name} onChange={set("name")} required minLength={2} /></label>
        <label>Email<input value={f.email} onChange={set("email")} type="email" required /></label>
        <label>Phone (optional)<input value={f.phone} onChange={set("phone")} /></label>
        <label>Password<input value={f.password} onChange={set("password")} type="password" required minLength={6} /></label>
        {err && <div className="error">{err}</div>}
        <button disabled={busy}>{busy ? "Creating…" : "Register"}</button>
      </form>
      <p className="muted">Have an account? <Link to="/login">Sign in</Link></p>
    </div>
  );
}
