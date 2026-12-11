import { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { api, auth } from "../api.js";
import { Alert, Crest } from "../components.jsx";

export default function Login() {
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const nav = useNavigate();
  if (auth.token) return <Navigate to="/admin" replace />;

  async function submit(e) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const { token } = await api.post("/login", { password });
      auth.set(token);
      nav("/admin", { replace: true });
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="container page login-page">
      <form className="card login-card" onSubmit={submit}>
        <Crest size={52} />
        <h1>Exam cell login</h1>
        <p className="muted">For examination cell staff only.</p>
        <label className="field">
          <span>Password</span>
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoFocus
            autoComplete="current-password"
          />
        </label>
        <Alert kind="error">{error}</Alert>
        <button className="btn btn-primary btn-block" disabled={busy || !password}>
          {busy ? "Signing in…" : "Sign in"}
        </button>
      </form>
    </div>
  );
}
