import { useCallback, useEffect, useState } from "react";
import { api } from "../api.js";
import { Alert, Countdown, GiftIcon, Modal, Snowfall, Spinner, TopBar, formatDate, formatWhen, useToast } from "../components/ui.jsx";
import { ChangePasswordForm } from "./ChangePasswordPage.jsx";
import { useAuth } from "../auth.jsx";

const REFRESH_MS = 8000;

export default function EmployeeDashboard() {
  const { user } = useAuth();
  const [me, setMe] = useState(null);
  const [board, setBoard] = useState(null);
  const [error, setError] = useState("");
  const [confirming, setConfirming] = useState(null);
  const [busy, setBusy] = useState(false);
  const [justRevealed, setJustRevealed] = useState(false);
  const [showPw, setShowPw] = useState(false);
  const [toast, showToast] = useToast();

  const [clockOffset, setClockOffset] = useState(0);

  const loadMe = useCallback(async () => {
    const data = await api("/employee/me");
    if (data.event.serverTime) setClockOffset(new Date(data.event.serverTime).getTime() - Date.now());
    setMe(data);
    return data;
  }, []);

  const loadBoard = useCallback(async () => {
    setBoard(await api("/employee/numbers"));
  }, []);

  const refreshState = useCallback(
    () =>
      loadMe()
        .then((d) => !d.selection && d.event.status === "Open" && loadBoard())
        .catch(() => {}),
    [loadMe, loadBoard],
  );

  // A countdown reached zero: give the server a moment, then pick up the new state.
  const reloadAll = useCallback(() => setTimeout(refreshState, 1200), [refreshState]);

  useEffect(() => {
    loadMe()
      .then((d) => !d.selection && d.event.status === "Open" && loadBoard())
      .catch((e) => setError(e.message));
  }, [loadMe, loadBoard]);

  // Until the employee has picked, keep the grid and the event state fresh
  // (the admin may open, close or reschedule at any time).
  const status = me?.event.status;
  const picked = !!me?.selection;
  useEffect(() => {
    if (!status || picked) return;
    const t = setInterval(() => document.visibilityState === "visible" && refreshState(), REFRESH_MS);
    return () => clearInterval(t);
  }, [status, picked, refreshState]);

  async function confirmPick() {
    setBusy(true);
    try {
      const { selection } = await api("/employee/select", { method: "POST", body: { number: confirming } });
      setConfirming(null);
      setJustRevealed(true);
      setMe((m) => ({ ...m, selection }));
    } catch (err) {
      setConfirming(null);
      if (err.code === "ALREADY_SELECTED" || err.code === "EVENT_NOT_OPEN") {
        if (err.code === "EVENT_NOT_OPEN") showToast(err.message, "error");
        await loadMe();
      }
      else {
        showToast(err.message, "error");
        await Promise.all([loadBoard(), loadMe()]).catch(() => {});
      }
    } finally {
      setBusy(false);
    }
  }

  if (error) {
    return (
      <>
        <TopBar />
        <main className="page narrow">
          <Alert>{error}</Alert>
        </main>
      </>
    );
  }
  if (!me) return <Spinner full />;

  const { event, selection } = me;
  const firstName = me.name.split(" ")[0];

  return (
    <>
      <TopBar subtitle={event.name}>
        <button className="btn btn-ghost-light btn-sm" onClick={() => setShowPw(true)}>
          Change password
        </button>
      </TopBar>
      <div className="hero">
        <Snowfall count={22} />
        <div className="hero-inner">
          <p className="hero-kicker">Ho ho ho!</p>
          <h1>Welcome, {firstName}</h1>
          <p className="hero-sub">
            {me.employeeId} · {selection ? "Your Secret Santa match is ready." : heroLine(event.status)}
          </p>
        </div>
      </div>

      <main className="page">
        {selection ? (
          <RecipientCard selection={selection} animate={justRevealed} />
        ) : event.status === "Open" ? (
          <>
            {event.endsAt && (
              <div className="closing-banner">
                <span>
                  ⏳ Number selection closes <strong>{formatWhen(event.endsAt)}</strong>
                </span>
                <Countdown to={event.endsAt} offsetMs={clockOffset} onDone={reloadAll} />
              </div>
            )}
            <NumberPicker board={board} onPick={setConfirming} />
          </>
        ) : event.status === "Scheduled" ? (
          <div className="card center-text status-card">
            <GiftIcon size={56} />
            <h2 className="h2">Number selection opens soon</h2>
            <p className="muted">
              Come back on <strong>{formatWhen(event.startsAt)}</strong> to pick your number.
              {event.endsAt && <> Selection closes {formatWhen(event.endsAt)}.</>}
            </p>
            <Countdown to={event.startsAt} offsetMs={clockOffset} onDone={reloadAll} />
          </div>
        ) : (
          <div className="card center-text status-card">
            <GiftIcon size={56} />
            <h2 className="h2">{event.status === "Draft" ? "The draw hasn't opened yet" : "Number selection has closed"}</h2>
            <p className="muted">
              {event.status === "Draft"
                ? "The organisers will open number selection soon. This page updates by itself."
                : `Selection ${event.endsAt ? `ended ${formatWhen(event.endsAt)}` : "is closed"} and you didn't pick a number. Please contact the event organiser.`}
            </p>
          </div>
        )}

        <section className="card rules">
          <h2 className="h3">How it works</h2>
          <ol>
            <li>Pick any number that's still available. Each number hides one colleague.</li>
            <li>Once you confirm, the number is yours and the person you'll give a gift to is revealed.</li>
            <li>You can only pick once, so choose carefully!</li>
            <li>Keep it secret. Only you can see who you're gifting.</li>
          </ol>
        </section>
      </main>

      {confirming !== null && (
        <Modal
          title={`Confirm number ${confirming}?`}
          onClose={() => !busy && setConfirming(null)}
          footer={
            <>
              <button className="btn btn-secondary" onClick={() => setConfirming(null)} disabled={busy}>
                Choose another
              </button>
              <button className="btn btn-primary" onClick={confirmPick} disabled={busy} autoFocus>
                {busy ? "Confirming…" : "Yes, confirm my pick"}
              </button>
            </>
          }
        >
          <div className="confirm-number">{confirming}</div>
          <p>
            This choice is <strong>final</strong>. Once you confirm, you can't change it unless the organiser resets it.
          </p>
        </Modal>
      )}

      {showPw && (
        <Modal title="Change password" onClose={() => setShowPw(false)}>
          <ChangePasswordForm
            loginId={user.employeeId}
            onDone={() => {
              setShowPw(false);
              showToast("Your password has been changed.");
            }}
          />
        </Modal>
      )}
      {toast}
    </>
  );
}

function heroLine(status) {
  if (status === "Open") return "Pick your lucky number to find out who you'll surprise.";
  if (status === "Scheduled") return "Number selection opens soon. Get ready!";
  if (status === "Draft") return "Get ready, the draw opens soon.";
  return "This year's draw is closed.";
}

function NumberPicker({ board, onPick }) {
  if (!board) return <Spinner label="Loading numbers…" />;
  const { numbers, availableCount, takenCount } = board;
  return (
    <section className="card">
      <div className="picker-head">
        <div>
          <h2 className="h2">Pick your number</h2>
          <p className="muted">
            {availableCount} available · {takenCount} already picked
          </p>
        </div>
        <div className="legend">
          <span><i className="dot dot-available" /> Available</span>
          <span><i className="dot dot-taken" /> Unavailable</span>
        </div>
      </div>
      {availableCount === 0 ? (
        <Alert kind="info">No numbers are available to you right now. Please refresh in a moment or contact the organiser.</Alert>
      ) : null}
      <div className="number-grid" role="list">
        {numbers.map((n) => {
          const free = n.status === "available";
          return (
            <button
              key={n.number}
              role="listitem"
              className={`number-tile ${free ? "is-free" : "is-taken"}`}
              disabled={!free}
              onClick={() => onPick(n.number)}
              aria-label={free ? `Number ${n.number}, available` : `Number ${n.number}, unavailable`}
            >
              {n.number}
            </button>
          );
        })}
      </div>
    </section>
  );
}

function RecipientCard({ selection, animate }) {
  const [opened, setOpened] = useState(!animate);
  useEffect(() => {
    if (!animate) return;
    const t = setTimeout(() => setOpened(true), 1400);
    return () => clearTimeout(t);
  }, [animate]);

  if (!opened) {
    return (
      <div className="card reveal-stage">
        <div className="gift-shake">
          <GiftIcon size={120} />
        </div>
        <p className="muted">Unwrapping your match…</p>
      </div>
    );
  }
  return (
    <div className={`card recipient-card ${animate ? "pop-in" : ""}`}>
      <div className="ribbon">Your Secret Santa match</div>
      <p className="muted">You picked number <strong className="pill">{selection.number}</strong>. You'll be giving a gift to</p>
      <div className="recipient-name">{selection.recipientName}</div>
      <div className="recipient-id">Employee ID: {selection.recipientEmployeeId}</div>
      <p className="muted small">Picked {formatDate(selection.selectedAt)}. Shh, keep it a secret! 🤫</p>
    </div>
  );
}
