import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, downloadFile } from "../api.js";
import { Alert, Modal, Spinner, TopBar, formatDate, formatWhen, useToast } from "../components/ui.jsx";
import { ChangePasswordForm } from "./ChangePasswordPage.jsx";
import { useAuth } from "../auth.jsx";

const TABS = [
  ["overview", "Overview"],
  ["employees", "Employees & Assignments"],
  ["import", "Upload Employees"],
  ["settings", "Settings"],
];

export default function AdminDashboard() {
  const [tab, setTab] = useState("overview");
  const [summary, setSummary] = useState(null);
  const [records, setRecords] = useState(null);
  const [error, setError] = useState("");
  const [toast, showToast] = useToast();

  const refresh = useCallback(async () => {
    try {
      const [s, a] = await Promise.all([api("/admin/summary"), api("/admin/assignments")]);
      setSummary(s);
      setRecords(a.records);
      setError("");
    } catch (e) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    refresh();
  }, [tab, refresh]);

  useEffect(() => {
    const t = setInterval(() => document.visibilityState === "visible" && refresh(), 15000);
    return () => clearInterval(t);
  }, [refresh]);

  async function exportExcel() {
    try {
      await downloadFile("/admin/export", "SecretSanta.xlsx");
    } catch (e) {
      showToast(e.message, "error");
    }
  }

  return (
    <>
      <TopBar subtitle="Admin dashboard">
        <button className="btn btn-ghost-light btn-sm" onClick={() => refresh().then(() => showToast("Data refreshed."))}>
          ↻ Refresh
        </button>
        <button className="btn btn-gold btn-sm" onClick={exportExcel}>
          ⬇ Download Excel
        </button>
      </TopBar>
      <nav className="tabs" aria-label="Admin sections">
        <div className="tabs-inner">
          {TABS.map(([id, label]) => (
            <button key={id} className={`tab ${tab === id ? "active" : ""}`} onClick={() => setTab(id)} aria-current={tab === id}>
              {label}
            </button>
          ))}
        </div>
      </nav>
      <main className="page wide">
        <Alert onClose={error ? () => setError("") : undefined}>{error}</Alert>
        {!summary ? (
          <Spinner />
        ) : (
          <>
            {tab === "overview" && (
              <Overview summary={summary} records={records} refresh={refresh} toast={showToast} onExport={exportExcel} goto={setTab} />
            )}
            {tab === "employees" && <Employees records={records} refresh={refresh} toast={showToast} />}
            {tab === "import" && <ImportPanel summary={summary} refresh={refresh} toast={showToast} goto={setTab} />}
            {tab === "settings" && <Settings summary={summary} refresh={refresh} toast={showToast} />}
          </>
        )}
      </main>
      {toast}
    </>
  );
}

/* ------------------------------------------------------------------ overview */

const STATE_COPY = {
  Draft: ["Not open yet", "Employees can sign in but cannot pick numbers."],
  Scheduled: ["Scheduled", "Number selection will open automatically at the start time."],
  Open: ["Open for picks", "Employees can pick numbers now."],
  Closed: ["Closed", "No more picks are accepted. Matches remain visible to employees."],
};

function Overview({ summary, records, refresh, toast, onExport, goto }) {
  const { total, completed, pending, loggedIn, event } = summary;
  const state = event.state;
  const pct = total ? Math.round((completed / total) * 100) : 0;
  const [busy, setBusy] = useState(false);
  const recent = useMemo(
    () => (records || []).filter((r) => r.selectedAt).sort((a, b) => b.selectedAt.localeCompare(a.selectedAt)).slice(0, 6),
    [records],
  );

  async function setStatus(status) {
    setBusy(true);
    try {
      await api("/admin/event/status", { method: "POST", body: { status } });
      toast(status === "Open" ? "Number selection is open now." : "Number selection is closed.");
      await refresh();
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setBusy(false);
    }
  }

  const endedBySchedule = state === "Closed" && event.status === "Open";

  return (
    <>
      <div className="stat-grid">
        <Stat label="Total employees" value={total} />
        <Stat label="Completed selection" value={completed} tone="green" />
        <Stat label="Not yet participated" value={pending} tone="red" />
        <Stat label="Have signed in" value={loggedIn} tone="gold" />
      </div>

      <div className="two-col">
        <section className="card">
          <div className="row-between">
            <h2 className="h3">Event status</h2>
            <span className={`badge badge-${state.toLowerCase()}`}>{STATE_COPY[state][0]}</span>
          </div>
          <p className="muted">{event.name}</p>
          <p>
            {endedBySchedule ? `Selection ended automatically on ${formatWhen(event.endsAt)}.` : STATE_COPY[state][1]}
            {state === "Scheduled" && <> Opens <strong>{formatWhen(event.startsAt)}</strong>.</>}
            {state === "Open" && event.endsAt && <> Closes automatically <strong>{formatWhen(event.endsAt)}</strong>.</>}
          </p>
          <div className="progress" aria-label={`${pct}% complete`}>
            <div className="progress-bar" style={{ width: `${pct}%` }} />
          </div>
          <p className="muted small">
            {completed} of {total} employees have picked ({pct}%)
          </p>
          <div className="btn-row">
            {total === 0 ? (
              <button className="btn btn-primary" onClick={() => goto("import")}>
                Upload employees to begin
              </button>
            ) : state === "Open" ? (
              <button className="btn btn-secondary" disabled={busy} onClick={() => setStatus("Closed")}>
                Close now
              </button>
            ) : (
              <button className="btn btn-primary" disabled={busy} onClick={() => setStatus("Open")}>
                {state === "Closed" ? "Re-open now" : "Open now"}
              </button>
            )}
            <button className="btn btn-outline" onClick={onExport}>
              Download Excel report
            </button>
          </div>
        </section>

        <ScheduleCard event={event} disabled={total === 0} refresh={refresh} toast={toast} />
      </div>

      <div className="two-col">
        <section className="card">
          <h2 className="h3">Recent picks</h2>
          {recent.length === 0 ? (
            <p className="muted">No one has picked a number yet.</p>
          ) : (
            <ul className="activity">
              {recent.map((r) => (
                <li key={r.id}>
                  <span>
                    <strong>{r.name}</strong> <span className="muted">({r.employeeId})</span> picked #{r.selectedNumber}
                  </span>
                  <span className="muted small">{formatDate(r.selectedAt)}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>
    </>
  );
}

/** Convert ISO (UTC) <-> the browser's local "YYYY-MM-DDTHH:mm" used by datetime-local inputs. */
function toLocalInput(iso) {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}
const fromLocalInput = (v) => (v ? new Date(v).toISOString() : null);

function ScheduleCard({ event, disabled, refresh, toast }) {
  const [start, setStart] = useState(toLocalInput(event.startsAt));
  const [end, setEnd] = useState(toLocalInput(event.endsAt));
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setStart(toLocalInput(event.startsAt));
    setEnd(toLocalInput(event.endsAt));
  }, [event.startsAt, event.endsAt]);

  const dirty = start !== toLocalInput(event.startsAt) || end !== toLocalInput(event.endsAt);
  const hasSchedule = event.startsAt || event.endsAt;

  async function save(startVal, endVal, message) {
    setError("");
    if (startVal && endVal && new Date(endVal) <= new Date(startVal)) return setError("The end must be after the start.");
    if (endVal && new Date(endVal) <= new Date()) return setError("The end must be in the future.");
    setBusy(true);
    try {
      await api("/admin/event/schedule", { method: "PUT", body: { startsAt: fromLocalInput(startVal), endsAt: fromLocalInput(endVal) } });
      toast(message);
      await refresh();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="card">
      <h2 className="h3">Selection schedule</h2>
      <p className="muted small">
        Set when employees may pick numbers. Selection opens and closes on its own at these times. Leave a field empty for
        no limit. Times are in your local time zone ({Intl.DateTimeFormat().resolvedOptions().timeZone}).
      </p>
      <Alert onClose={error ? () => setError("") : undefined}>{error}</Alert>
      <div className="schedule-grid">
        <label className="field" htmlFor="startsAt">
          <span className="field-label">Start date &amp; time</span>
          <input id="startsAt" type="datetime-local" value={start} onChange={(e) => setStart(e.target.value)} disabled={disabled || busy} />
        </label>
        <label className="field" htmlFor="endsAt">
          <span className="field-label">End date &amp; time</span>
          <input id="endsAt" type="datetime-local" value={end} min={start || undefined} onChange={(e) => setEnd(e.target.value)} disabled={disabled || busy} />
        </label>
      </div>
      <div className="btn-row">
        <button className="btn btn-primary" disabled={disabled || busy || !dirty || (!start && !end)} onClick={() => save(start, end, "Schedule saved.")}>
          {busy ? "Saving…" : "Save schedule"}
        </button>
        {hasSchedule && (
          <button className="btn btn-secondary" disabled={busy} onClick={() => save("", "", "Schedule removed.")}>
            Remove schedule
          </button>
        )}
      </div>
      {disabled && <p className="muted small">Upload employees before setting a schedule.</p>}
    </section>
  );
}

function Stat({ label, value, tone = "" }) {
  return (
    <div className={`stat stat-${tone}`}>
      <div className="stat-value">{value}</div>
      <div className="stat-label">{label}</div>
    </div>
  );
}

/* ------------------------------------------------------------------ employees */

function Employees({ records, refresh, toast }) {
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState("all");
  const [reveal, setReveal] = useState(false);
  const [action, setAction] = useState(null); // {type, record}
  const [busy, setBusy] = useState(false);

  const rows = useMemo(() => {
    const needle = q.trim().toLowerCase();
    return (records || []).filter((r) => {
      if (filter === "done" && r.selectedNumber == null) return false;
      if (filter === "pending" && r.selectedNumber != null) return false;
      if (!needle) return true;
      return [r.name, r.employeeId, r.recipientName, r.recipientEmployeeId, String(r.serialNo)]
        .filter(Boolean)
        .some((v) => v.toLowerCase().includes(needle));
    });
  }, [records, q, filter]);

  async function runAction() {
    setBusy(true);
    try {
      const { type, record } = action;
      const res =
        type === "reset"
          ? await api(`/admin/selections/${record.id}/reset`, { method: "POST" })
          : await api(`/admin/employees/${record.id}/reset-password`, { method: "POST" });
      toast(res.message);
      setAction(null);
      await refresh();
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setBusy(false);
    }
  }

  if (!records) return <Spinner />;

  return (
    <section className="card">
      <div className="table-toolbar">
        <input className="search" type="search" placeholder="Search name, Employee ID, number…" value={q} onChange={(e) => setQ(e.target.value)} />
        <select value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Filter">
          <option value="all">All ({records.length})</option>
          <option value="done">Completed ({records.filter((r) => r.selectedNumber != null).length})</option>
          <option value="pending">Not participated ({records.filter((r) => r.selectedNumber == null).length})</option>
        </select>
        <label className="toggle">
          <input type="checkbox" checked={reveal} onChange={(e) => setReveal(e.target.checked)} />
          <span>Show gift recipients</span>
        </label>
      </div>
      {records.length === 0 ? (
        <p className="muted">No employees yet. Upload the Excel file under “Upload Employees”.</p>
      ) : (
        <div className="table-wrap">
          <table className="table">
            <thead>
              <tr>
                <th>S.No</th>
                <th>Employee ID</th>
                <th>Employee Name</th>
                <th>Status</th>
                <th>Selected No.</th>
                <th>Gift Recipient</th>
                <th>Last sign-in</th>
                <th aria-label="Actions" />
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.id}>
                  <td>{r.serialNo}</td>
                  <td className="mono">{r.employeeId}</td>
                  <td>{r.name}</td>
                  <td>
                    {r.selectedNumber != null ? <span className="badge badge-open">Completed</span> : <span className="badge badge-draft">Pending</span>}
                  </td>
                  <td>{r.selectedNumber ?? "—"}</td>
                  <td>
                    {r.recipientName ? (
                      reveal ? (
                        <>
                          {r.recipientName} <span className="muted mono">({r.recipientEmployeeId})</span>
                        </>
                      ) : (
                        <span className="masked">••••••••</span>
                      )
                    ) : (
                      "—"
                    )}
                  </td>
                  <td className="muted small">{r.lastLoginAt ? formatDate(r.lastLoginAt) : "Never"}</td>
                  <td className="actions">
                    {r.selectedNumber != null && (
                      <button className="btn btn-link" onClick={() => setAction({ type: "reset", record: r })}>
                        Reset pick
                      </button>
                    )}
                    <button className="btn btn-link" onClick={() => setAction({ type: "password", record: r })}>
                      Reset password
                    </button>
                  </td>
                </tr>
              ))}
              {rows.length === 0 && (
                <tr>
                  <td colSpan={8} className="muted center-text">
                    No matching employees.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {action && (
        <Modal
          title={action.type === "reset" ? "Reset this selection?" : "Reset this password?"}
          onClose={() => !busy && setAction(null)}
          footer={
            <>
              <button className="btn btn-secondary" onClick={() => setAction(null)} disabled={busy}>
                Cancel
              </button>
              <button className="btn btn-danger" onClick={runAction} disabled={busy}>
                {busy ? "Working…" : "Yes, reset"}
              </button>
            </>
          }
        >
          {action.type === "reset" ? (
            <p>
              <strong>{action.record.name}</strong> ({action.record.employeeId}) will lose number {action.record.selectedNumber} and their
              current match. That number becomes available again, and they can pick a new number.
            </p>
          ) : (
            <p>
              <strong>{action.record.name}</strong>'s password will be reset to their Employee ID (<span className="mono">{action.record.employeeId}</span>)
              and they will be signed out. They must set a new password at next sign-in.
            </p>
          )}
        </Modal>
      )}
    </section>
  );
}

/* ------------------------------------------------------------------ import */

function ImportPanel({ summary, refresh, toast, goto }) {
  const [file, setFile] = useState(null);
  const [preview, setPreview] = useState(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [onlyErrors, setOnlyErrors] = useState(false);
  const inputRef = useRef(null);

  function formFor(f) {
    const fd = new FormData();
    fd.append("file", f);
    return fd;
  }

  async function choose(f) {
    setFile(f);
    setPreview(null);
    setError("");
    if (!f) return;
    setBusy(true);
    try {
      const p = await api("/admin/import/preview", { method: "POST", form: formFor(f) });
      setPreview(p);
      setOnlyErrors(p.errorCount > 0);
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    setBusy(true);
    try {
      const res = await api("/admin/import/confirm", { method: "POST", form: formFor(file) });
      toast(res.message);
      reset();
      await refresh();
      goto("employees");
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  function reset() {
    setFile(null);
    setPreview(null);
    setError("");
    if (inputRef.current) inputRef.current.value = "";
  }

  const shown = preview ? (onlyErrors ? preview.rows.filter((r) => r.errors.length) : preview.rows) : [];
  const replacing = summary.total > 0;

  return (
    <>
      <section className="card">
        <h2 className="h3">Upload employee list</h2>
        <p className="muted">
          Upload any Excel file (<strong>.xlsx, .xls, .xlsm, .xlsb</strong>) or a <strong>.csv</strong>. It needs columns for{" "}
          <strong>Employee ID</strong> and <strong>Employee Name</strong>, plus <strong>S.No</strong> if you have one (otherwise
          rows are numbered in order). Column order and extra columns don't matter. A login is created for each employee.
          Their first password is their Employee ID.
        </p>
        {replacing && (
          <Alert kind="warn">
            {summary.completed > 0
              ? `${summary.completed} employees have already picked numbers. Reset all selections (Settings → Danger zone) before importing a new list.`
              : `Importing replaces the current ${summary.total} employees and their logins.`}
          </Alert>
        )}
        <div
          className={`dropzone ${busy ? "is-busy" : ""}`}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault();
            if (e.dataTransfer.files[0]) choose(e.dataTransfer.files[0]);
          }}
        >
          <p>
            <strong>Drag & drop</strong> the Excel or CSV file here, or
          </p>
          <label className="btn btn-outline">
            Choose file
            <input ref={inputRef} type="file" accept=".xlsx,.xls,.xlsm,.xlsb,.xltx,.xltm,.csv,.txt,application/vnd.ms-excel,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,text/csv" hidden onChange={(e) => choose(e.target.files[0])} />
          </label>
          {file && <p className="muted small">{file.name}</p>}
        </div>
        <Alert onClose={error ? () => setError("") : undefined}>{error}</Alert>
        {busy && <Spinner label="Reading file…" />}
      </section>

      {preview && (
        <section className="card">
          <div className="row-between wrap">
            <div>
              <h2 className="h3">Preview: {preview.rows.length} rows</h2>
              <p className="muted">
                {preview.validCount} valid · <span className={preview.errorCount ? "text-red" : ""}>{preview.errorCount} with errors</span>
              </p>
            </div>
            <div className="btn-row">
              {preview.errorCount > 0 && (
                <label className="toggle">
                  <input type="checkbox" checked={onlyErrors} onChange={(e) => setOnlyErrors(e.target.checked)} />
                  <span>Show only rows with errors</span>
                </label>
              )}
              <button className="btn btn-secondary" onClick={reset} disabled={busy}>
                Cancel
              </button>
              <button className="btn btn-primary" onClick={confirm} disabled={busy || !preview.canImport || preview.blockedBySelections}>
                Confirm import of {preview.rows.length} employees
              </button>
            </div>
          </div>
          {preview.notices?.map((n) => (
            <Alert key={n} kind="info">
              {n}
            </Alert>
          ))}
          {preview.generalErrors.map((g) => (
            <Alert key={g}>{g}</Alert>
          ))}
          {preview.errorCount > 0 && <Alert>Fix the highlighted rows in Excel, then upload the file again.</Alert>}
          <div className="table-wrap">
            <table className="table">
              <thead>
                <tr>
                  <th>Excel row</th>
                  <th>S.No</th>
                  <th>Employee ID</th>
                  <th>Employee Name</th>
                  <th>Validation</th>
                </tr>
              </thead>
              <tbody>
                {shown.map((r) => (
                  <tr key={r.row} className={r.errors.length ? "row-error" : ""}>
                    <td className="muted">{r.row}</td>
                    <td>{r.serialNo ?? "—"}</td>
                    <td className="mono">{r.employeeId || "—"}</td>
                    <td>{r.name || "—"}</td>
                    <td>{r.errors.length ? r.errors.join(" ") : <span className="text-green">✓ OK</span>}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </>
  );
}

/* ------------------------------------------------------------------ settings */

function Settings({ summary, refresh, toast }) {
  const { user } = useAuth();
  const [name, setName] = useState(summary.event.name);
  const [danger, setDanger] = useState(null); // 'reshuffle' | 'resetAll' | 'wipe'
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [audit, setAudit] = useState(null);

  useEffect(() => {
    api("/admin/audit").then((d) => setAudit(d.records)).catch(() => setAudit([]));
  }, [summary]);

  async function rename(e) {
    e.preventDefault();
    try {
      await api("/admin/event", { method: "PUT", body: { name } });
      toast("Event renamed.");
      refresh();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  const DANGER = {
    reshuffle: {
      title: "Reshuffle numbers",
      text: "Generates a new secret mapping of numbers to recipients. Only possible before anyone has picked.",
      word: null,
      run: () => api("/admin/reshuffle", { method: "POST" }),
    },
    resetAll: {
      title: "Reset all selections",
      text: `Clears every employee's pick (${summary.completed} so far) and reshuffles the numbers. Everyone will need to pick again.`,
      word: "RESET",
      run: () => api("/admin/selections/reset-all", { method: "POST", body: { confirm: "RESET" } }),
    },
    wipe: {
      title: "Delete all employee data",
      text: "Permanently deletes all employees, their logins, numbers and selections. Download the Excel report first if you need it.",
      word: "DELETE",
      run: () => api("/admin/employees", { method: "DELETE", body: { confirm: "DELETE" } }),
    },
  };

  async function runDanger() {
    setBusy(true);
    try {
      const res = await DANGER[danger].run();
      toast(res.message);
      setDanger(null);
      setTyped("");
      await refresh();
    } catch (e) {
      toast(e.message, "error");
    } finally {
      setBusy(false);
    }
  }

  const d = danger && DANGER[danger];
  return (
    <>
      <div className="two-col">
        <section className="card">
          <h2 className="h3">Event details</h2>
          <form onSubmit={rename} className="inline-form">
            <label className="field" htmlFor="evname">
              <span className="field-label">Event name</span>
              <input id="evname" value={name} maxLength={150} onChange={(e) => setName(e.target.value)} />
            </label>
            <button className="btn btn-primary" disabled={!name.trim() || name === summary.event.name}>
              Save
            </button>
          </form>
        </section>
        <section className="card">
          <h2 className="h3">Admin password</h2>
          <ChangePasswordForm loginId={user?.name} onDone={() => toast("Admin password changed.")} />
        </section>
      </div>

      <section className="card danger-zone">
        <h2 className="h3">Danger zone</h2>
        {Object.entries(DANGER).map(([key, item]) => (
          <div className="danger-row" key={key}>
            <div>
              <strong>{item.title}</strong>
              <p className="muted small">{item.text}</p>
            </div>
            <button
              className="btn btn-danger-outline"
              onClick={() => setDanger(key)}
              disabled={summary.total === 0 || (key === "reshuffle" && summary.completed > 0) || (key === "resetAll" && summary.completed === 0)}
            >
              {item.title}
            </button>
          </div>
        ))}
      </section>

      <section className="card">
        <h2 className="h3">Activity log</h2>
        {!audit ? (
          <Spinner />
        ) : audit.length === 0 ? (
          <p className="muted">No activity yet.</p>
        ) : (
          <div className="table-wrap">
            <table className="table compact">
              <thead>
                <tr>
                  <th>When</th>
                  <th>Who</th>
                  <th>Action</th>
                  <th>Details</th>
                </tr>
              </thead>
              <tbody>
                {audit.map((a, i) => (
                  <tr key={i}>
                    <td className="muted small">{formatDate(a.at)}</td>
                    <td className="mono small">{a.actor}</td>
                    <td>{a.action}</td>
                    <td>{a.details}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {d && (
        <Modal
          title={`${d.title}?`}
          onClose={() => !busy && (setDanger(null), setTyped(""))}
          footer={
            <>
              <button className="btn btn-secondary" onClick={() => (setDanger(null), setTyped(""))} disabled={busy}>
                Cancel
              </button>
              <button className="btn btn-danger" onClick={runDanger} disabled={busy || (d.word && typed !== d.word)}>
                {busy ? "Working…" : d.title}
              </button>
            </>
          }
        >
          <p>{d.text}</p>
          {d.word && (
            <label className="field" htmlFor="typed">
              <span className="field-label">
                Type <strong className="mono">{d.word}</strong> to confirm
              </span>
              <input id="typed" value={typed} onChange={(e) => setTyped(e.target.value)} autoFocus autoComplete="off" />
            </label>
          )}
        </Modal>
      )}
    </>
  );
}
