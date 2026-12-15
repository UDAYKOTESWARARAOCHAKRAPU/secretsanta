import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useAuth } from "../auth.jsx";

export function Spinner({ full, label = "Loading…" }) {
  const el = (
    <div className="spinner-wrap" role="status" aria-live="polite">
      <span className="spinner" />
      <span className="muted">{label}</span>
    </div>
  );
  return full ? <div className="center-screen">{el}</div> : el;
}

export function Alert({ kind = "error", children, onClose }) {
  if (!children) return null;
  return (
    <div className={`alert alert-${kind}`} role={kind === "error" ? "alert" : "status"}>
      <span>{children}</span>
      {onClose && (
        <button className="alert-close" onClick={onClose} aria-label="Dismiss">
          ×
        </button>
      )}
    </div>
  );
}

export function Modal({ title, children, onClose, footer, wide }) {
  const ref = useRef(null);
  useEffect(() => {
    const onKey = (e) => e.key === "Escape" && onClose?.();
    document.addEventListener("keydown", onKey);
    ref.current?.focus();
    return () => document.removeEventListener("keydown", onKey);
  }, [onClose]);
  return (
    <div className="modal-backdrop" onMouseDown={(e) => e.target === e.currentTarget && onClose?.()}>
      <div className={`modal ${wide ? "modal-wide" : ""}`} role="dialog" aria-modal="true" aria-label={title} tabIndex={-1} ref={ref}>
        <h2 className="modal-title">{title}</h2>
        <div className="modal-body">{children}</div>
        {footer && <div className="modal-footer">{footer}</div>}
      </div>
    </div>
  );
}

export function useToast() {
  const [toast, setToast] = useState(null);
  const timer = useRef();
  const show = useCallback((message, kind = "success") => {
    clearTimeout(timer.current);
    setToast({ message, kind });
    timer.current = setTimeout(() => setToast(null), 4500);
  }, []);
  const node = toast ? (
    <div className={`toast toast-${toast.kind}`} role="status">
      {toast.message}
    </div>
  ) : null;
  return [node, show];
}

export function Snowfall({ count = 28 }) {
  const flakes = useMemo(
    () =>
      Array.from({ length: count }, (_, i) => ({
        id: i,
        left: Math.random() * 100,
        size: 3 + Math.random() * 5,
        duration: 9 + Math.random() * 12,
        delay: -Math.random() * 20,
        opacity: 0.35 + Math.random() * 0.5,
      })),
    [count],
  );
  return (
    <div className="snow" aria-hidden="true">
      {flakes.map((f) => (
        <span
          key={f.id}
          style={{
            left: `${f.left}%`,
            width: f.size,
            height: f.size,
            opacity: f.opacity,
            animationDuration: `${f.duration}s`,
            animationDelay: `${f.delay}s`,
          }}
        />
      ))}
    </div>
  );
}

export function GiftIcon({ size = 28 }) {
  return (
    <svg width={size} height={size} viewBox="0 0 64 64" aria-hidden="true">
      <rect x="8" y="26" width="48" height="32" rx="4" fill="#b3261e" />
      <rect x="4" y="18" width="56" height="12" rx="3" fill="#d23a2f" />
      <rect x="28" y="18" width="8" height="40" fill="#d4a24c" />
      <path d="M32 18c-6-10-18-10-16-3 1 4 10 3 16 3zm0 0c6-10 18-10 16-3-1 4-10 3-16 3z" fill="#d4a24c" />
    </svg>
  );
}

export function TopBar({ subtitle, children }) {
  const { user, logout } = useAuth();
  return (
    <header className="topbar">
      <div className="topbar-inner">
        <div className="brand">
          <GiftIcon />
          <div>
            <div className="brand-title">SCERT Secret Santa</div>
            {subtitle && <div className="brand-sub">{subtitle}</div>}
          </div>
        </div>
        <div className="topbar-actions">
          {children}
          {user && (
            <>
              <span className="topbar-user" title={user.employeeId || user.name}>
                {user.name}
              </span>
              <button className="btn btn-ghost-light btn-sm" onClick={() => logout()}>
                Sign out
              </button>
            </>
          )}
        </div>
      </div>
    </header>
  );
}

export function PasswordField({ id, label, value, onChange, autoComplete, autoFocus }) {
  const [show, setShow] = useState(false);
  return (
    <label className="field" htmlFor={id}>
      <span className="field-label">{label}</span>
      <span className="pw-wrap">
        <input
          id={id}
          type={show ? "text" : "password"}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          autoComplete={autoComplete}
          autoFocus={autoFocus}
          required
        />
        <button type="button" className="pw-toggle" onClick={() => setShow((s) => !s)} aria-label={show ? "Hide password" : "Show password"}>
          {show ? "Hide" : "Show"}
        </button>
      </span>
    </label>
  );
}

export function formatDate(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(undefined, { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });
}

export function formatWhen(iso) {
  if (!iso) return "—";
  return new Date(iso).toLocaleString(undefined, {
    weekday: "short", day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit",
  });
}

/** Live countdown to `to` (ISO). `offsetMs` corrects for the difference between server and browser clocks. */
export function Countdown({ to, offsetMs = 0, onDone }) {
  const target = new Date(to).getTime();
  const [left, setLeft] = useState(() => target - (Date.now() + offsetMs));
  const done = useRef(false);
  useEffect(() => {
    done.current = false;
    const tick = () => {
      const ms = target - (Date.now() + offsetMs);
      setLeft(ms);
      if (ms <= 0 && !done.current) {
        done.current = true;
        onDone?.();
      }
    };
    tick();
    const t = setInterval(tick, 1000);
    return () => clearInterval(t);
  }, [target, offsetMs, onDone]);

  const total = Math.max(0, Math.floor(left / 1000));
  const parts = [
    [Math.floor(total / 86400), "days"],
    [Math.floor((total % 86400) / 3600), "hrs"],
    [Math.floor((total % 3600) / 60), "min"],
    [total % 60, "sec"],
  ];
  return (
    <div className="countdown" role="timer" aria-live="off">
      {parts.map(([n, label]) => (
        <div key={label} className="countdown-cell">
          <span className="countdown-num">{String(n).padStart(2, "0")}</span>
          <span className="countdown-label">{label}</span>
        </div>
      ))}
    </div>
  );
}
