# SCERT Secret Santa

Web app for running the SCERT Secret Santa draw. Employees sign in, pick a free number, and see who they are giving a gift to. The admin uploads the employee list, runs the event and exports the results.

**Stack:** React 18 (Vite) · Python Flask REST API · Microsoft SQL Server

## How the draw works

- Every employee in the uploaded Excel file gets a login and a number: their **serial number** (S.No).
- When the list is imported, the system secretly shuffles which employee each number points to. The numbers on screen reveal nothing, even to someone holding the Excel sheet.
- When an employee picks a number, they see the name and Employee ID of their gift recipient. The number is immediately unavailable to everyone else.
- An employee never sees the number that points to themselves. The system also blocks any pick that would leave the last remaining employee with only their own number. So the draw **always completes**, every employee gives exactly one gift and receives exactly one, and no one gets themselves.
- Picks are serialized in the database (row lock on the event) and backed by unique constraints. Two people cannot get the same number, even if they click at the same instant.
- A pick is final. Only the admin can reset it.

## Project layout

```
backend/            Flask API
  app/schema.sql    Database schema (tables, keys, constraints)
  app/services/     Draw logic (santa.py), Excel import/export
  app/routes/       auth, employee and admin endpoints
  tests/            pytest suite (runs against a separate test database)
  run.py            Start the server
  init_db.py        Create tables + seed admin (also done automatically on start)
frontend/           React app (Vite)
samples/            employees_sample.xlsx: example upload file
```

## Setup

Requirements: Python 3.11+, Node 18+, SQL Server (any edition, including LocalDB) and **ODBC Driver 17 or 18 for SQL Server**.

### 1. Backend

```powershell
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy .env.example .env      # then edit .env: connection string + SECRET_KEY
.venv\Scripts\python init_db.py
```

`DB_CONNECTION_STRING` uses ODBC format. Wrap the password in `{braces}` if it contains `;`, `#` or similar characters:

```
DRIVER={ODBC Driver 18 for SQL Server};SERVER=(localdb)\MSSQLLocalDB;DATABASE=game;UID=sa;PWD={secret};TrustServerCertificate=yes;
```

### 2. Frontend

```powershell
cd frontend
npm install
```

## Running

**Development** (two terminals):

```powershell
cd backend;  .venv\Scripts\python run.py     # API on http://127.0.0.1:5000
cd frontend; npm run dev                      # UI on http://localhost:5173 (proxies /api)
```

**Production** (one server serves both UI and API):

```powershell
cd frontend; npm run build
cd backend;  .venv\Scripts\python run.py --prod    # http://<server>:5000
```

Set `PORT` / `HOST` to change the bind address. For HTTPS, put the app behind IIS or nginx as a reverse proxy.

## Using it

| Who | URL | Sign in with |
|---|---|---|
| Admin | `/admin/login` | `admin` / `admin@123`. **Change it under Settings after first login.** |
| Employee | `/login` | Employee ID as both login and first password. They must set a new password on first sign-in. |

Admin workflow:
1. **Upload Employees**: choose the Excel or CSV file. The preview flags missing values, duplicate Employee IDs and duplicate serial numbers. Fix any errors in Excel and re-upload, then confirm.
2. **Overview → Selection schedule**: set a start and end date/time (your local time) and click **Save schedule**. Selection opens and closes automatically. Before the start, employees see the opening time with a countdown. While it's open, they see when it closes. Leave either field empty for no limit, or use **Open now** / **Close now** to override at any time.
3. Watch progress on Overview and in **Employees & Assignments**. Recipients are masked until you tick "Show gift recipients".
4. **Download Excel** at any time: S.No, Employee ID, Employee Name, Selected Number, Gift Recipient ID, Gift Recipient Name. No passwords are ever exported.
5. Selection closes automatically at the end time, or use **Close now**.

Management options: reset one employee's pick, reset an employee's password (back to their Employee ID), reshuffle numbers (before anyone picks), reset all picks (type `RESET`), delete all employee data (type `DELETE`). Every admin action is recorded in the activity log.

**Accepted files:** any Excel workbook (`.xlsx`, `.xls`, `.xlsm`, `.xlsb`, `.xltx`) or a `.csv` (comma, semicolon or tab separated; UTF-8, UTF-16 or Windows encoding). The type is detected from the file's contents, so a wrongly named file still works. OpenDocument `.ods` is not supported; save it as `.xlsx` first.

**Columns:** the app searches every sheet for a header row with an **Employee ID** column (also `Emp ID`, `Emp Code`, `Emp No`, `Staff ID`, `Code`…) and an **Employee Name** column (also `Name`, `Full Name`, `Name of the Employee`…). A serial column (`S.No`, `Sl No`, `Serial Number`…) is optional; without one, employees are numbered 1, 2, 3… in row order. Column order, title rows above the header and extra columns (department, mobile and so on) don't matter. See `samples/employees_sample.xlsx`.

## Security

- Passwords hashed with scrypt. Employees' initial password is their Employee ID, and they must change it at first sign-in.
- JWT bearer tokens (8 h). Every request re-checks the account in the database, so a password change or reset signs out old sessions immediately.
- Role-based route protection: employees can only read their own match. The number board returns only available/taken flags, never recipients.
- Login lockout after 5 failed attempts (15 min).
- Upload limits: spreadsheet/CSV types only (checked by content), 5 MB maximum, all cells sanitized. The export guards against spreadsheet formula injection.
- The audit log records that a pick happened, but not who the recipient is.

## Tests

```powershell
cd backend
.venv\Scripts\python -m pytest
```

The tests use `TEST_DB_CONNECTION_STRING` (database `game_test`, created automatically) and refuse to run against `game`. They cover the import validation, the draw rules (no self-picks, no dead ends, across many random draws), simultaneous picks of the same number, everyone picking at once, role protection, confidentiality, password flows and the Excel export.

## Database tables

`Admins`, `Events` (status Draft/Open/Closed, plus optional `StartsAt`/`EndsAt` window in UTC), `Employees` (unique Employee ID; unique serial per event), `EmployeeCredentials` (1:1 with Employees), `SantaNumbers` (number → secret recipient; unique per event), `Selections` (unique giver, number and recipient; CHECK giver ≠ recipient; composite FK guarantees the stored recipient matches the number), `AuditLog`.
