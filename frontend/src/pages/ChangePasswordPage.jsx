import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../auth.jsx";
import { Alert, PasswordField, TopBar } from "../components/ui.jsx";

export function passwordProblem(pw, confirm, loginId) {
  if (pw.length < 8) return "Use at least 8 characters.";
  if (!/[A-Za-z]/.test(pw) || !/\d/.test(pw)) return "Include at least one letter and one number.";
  if (loginId && pw.trim().toLowerCase() === loginId.toLowerCase()) return "It can't be the same as your login ID.";
  if (pw !== confirm) return "The two passwords don't match.";
  return "";
}

export function ChangePasswordForm({ loginId, onDone, submitLabel = "Save password" }) {
  const { changePassword } = useAuth();
  const [current, setCurrent] = useState("");
  const [pw, setPw] = useState("");
  const [confirm, setConfirm] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(e) {
    e.preventDefault();
    const problem = passwordProblem(pw, confirm, loginId);
    if (problem) return setError(problem);
    setBusy(true);
    setError("");
    try {
      await changePassword(current, pw);
      setCurrent("");
      setPw("");
      setConfirm("");
      onDone?.();
    } catch (err) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <form onSubmit={submit} noValidate>
      <Alert onClose={error ? () => setError("") : undefined}>{error}</Alert>
      <PasswordField id="cur" label="Current password" value={current} onChange={setCurrent} autoComplete="current-password" autoFocus />
      <PasswordField id="new" label="New password" value={pw} onChange={setPw} autoComplete="new-password" />
      <PasswordField id="confirm" label="Confirm new password" value={confirm} onChange={setConfirm} autoComplete="new-password" />
      <p className="muted small">At least 8 characters, with a letter and a number.</p>
      <button className="btn btn-primary btn-block" disabled={busy || !current || !pw || !confirm}>
        {busy ? "Saving…" : submitLabel}
      </button>
    </form>
  );
}

export default function ChangePasswordPage() {
  const { user } = useAuth();
  const navigate = useNavigate();
  return (
    <>
      <TopBar subtitle="Account security" />
      <main className="page narrow">
        <div className="card">
          <h1 className="h2">{user.mustChangePassword ? "Set your new password" : "Change password"}</h1>
          {user.mustChangePassword && (
            <p className="muted">
              Welcome, {user.name}! Before you start, replace your temporary password (your Employee ID) with one only you know.
            </p>
          )}
          <ChangePasswordForm
            loginId={user.employeeId || user.name}
            submitLabel="Save and continue"
            onDone={() => navigate(user.role === "admin" ? "/admin" : "/", { replace: true })}
          />
        </div>
      </main>
    </>
  );
}
