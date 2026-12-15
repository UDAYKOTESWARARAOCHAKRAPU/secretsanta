import { useState } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { useAuth } from "../auth.jsx";
import { Alert, GiftIcon, PasswordField, Snowfall } from "../components/ui.jsx";

export default function LoginPage({ kind }) {
  const isAdmin = kind === "admin";
  const { login } = useAuth();
  const navigate = useNavigate();
  const location = useLocation();
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState(location.state?.expired ? "Your session has ended. Please sign in again." : "");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    setError("");
    setBusy(true);
    try {
      const u = await login(kind, username.trim(), password);
      navigate(u.mustChangePassword ? "/change-password" : isAdmin ? "/admin" : "/", { replace: true });
    } catch (err) {
      setError(err.message);
      setBusy(false);
    }
  }

  return (
    <div className={`login-page ${isAdmin ? "login-admin" : ""}`}>
      {!isAdmin && <Snowfall />}
      <div className="login-card">
        <div className="login-head">
          <GiftIcon size={52} />
          <h1>{isAdmin ? "Admin Console" : "SCERT Secret Santa"}</h1>
          <p className="muted">
            {isAdmin ? "Sign in to manage the Secret Santa event." : "Sign in with your Employee ID to pick your number."}
          </p>
        </div>
        <form onSubmit={submit} noValidate>
          <Alert onClose={error ? () => setError("") : undefined}>{error}</Alert>
          <label className="field" htmlFor="username">
            <span className="field-label">{isAdmin ? "Login ID" : "Employee ID"}</span>
            <input
              id="username"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              autoComplete="username"
              autoFocus
              required
            />
          </label>
          <PasswordField id="password" label="Password" value={password} onChange={setPassword} autoComplete="current-password" />
          <button className="btn btn-primary btn-block" disabled={busy || !username || !password}>
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>
        {!isAdmin && (
          <p className="login-hint muted">
            First time here? Your password is your Employee ID. You'll be asked to set a new one.
          </p>
        )}
        <div className="login-switch">
          {isAdmin ? <Link to="/login">← Employee sign in</Link> : <Link to="/admin/login">Admin sign in</Link>}
        </div>
      </div>
    </div>
  );
}
