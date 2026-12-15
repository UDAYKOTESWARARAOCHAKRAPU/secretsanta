"""Parse and validate the employee upload (pure: no database access).

Accepts any common spreadsheet type: .xlsx / .xlsm / .xltx / .xltm (openpyxl), .xls (xlrd),
.xlsb (pyxlsb) and .csv / .txt. The format is detected from the file's contents, so a file
with the wrong extension still works."""
import csv
import io
import re
import unicodedata
import zipfile

SUPPORTED_EXTENSIONS = (".xlsx", ".xlsm", ".xltx", ".xltm", ".xls", ".xlsb", ".csv", ".txt")
MAX_ROWS = 5000
MAX_NAME = 150
HEADER_SCAN_ROWS = 25
EMP_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9\-_/.]{0,49}$")

SERIAL_EXACT = {"sno", "slno", "srno", "serial", "serialno", "serialnumber", "no", "num", "number", "sn", "sl", "sr", "index"}
SERIAL_PREFIXES = ("serial", "slno", "srno", "sno", "sinumber")
EMP_ID_EXACT = {"id", "empid", "employeeid", "employeecode", "empcode", "employeeno", "empno", "staffid", "staffcode",
                "staffno", "code", "pfno", "idno", "employeenumber", "empnumber"}
EMP_ID_TOKENS = ("empid", "employeeid", "empcode", "employeecode", "staffid", "staffcode", "empno", "employeeno",
                 "employeenumber", "empnumber", "idno")

OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # legacy .xls


class ImportFileError(ValueError):
    pass


# ------------------------------------------------------------------ cell helpers

def _norm_header(value) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


NAME_EXACT = {"name", "employeename", "empname", "fullname", "staffname", "nameofemployee", "nameoftheemployee",
              "employeefullname", "nameofstaff", "officername", "nameoftheofficer"}


def classify_header(value):
    """Return (field, strength) for a header cell; strength 2 = clear match, 1 = plausible."""
    key = _norm_header(value)
    if not key:
        return None, 0
    if key in SERIAL_EXACT or key.startswith(SERIAL_PREFIXES):
        return "serial", 2
    if "name" in key:
        strong = key in NAME_EXACT or any(t in key for t in ("employee", "emp", "staff", "officer"))
        return "name", 2 if strong else 1
    if key in EMP_ID_EXACT or any(t in key for t in EMP_ID_TOKENS):
        return "emp_id", 2
    if key.endswith("id") or key.endswith("code"):
        return "emp_id", 1
    return None, 0


def clean_text(value) -> str:
    """Strip control characters and collapse whitespace."""
    if value is None:
        return ""
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    text = unicodedata.normalize("NFKC", str(value))
    text = "".join(ch for ch in text if unicodedata.category(ch)[0] != "C" or ch == " ")
    text = re.sub(r"\s+", " ", text).strip()
    # Leading apostrophe is Excel's "store as text" marker, e.g. '00123.
    return text[1:].strip() if text.startswith("'") else text


def _parse_serial(value):
    if value is None or (isinstance(value, str) and not value.strip()):
        return None, "Serial number is missing."
    if isinstance(value, bool):
        return None, "Serial number must be a whole number."
    if isinstance(value, (int, float)):
        if float(value).is_integer() and value > 0:
            return int(value), None
        return None, "Serial number must be a positive whole number."
    text = clean_text(value).rstrip(".")
    if re.fullmatch(r"\d{1,9}(\.0+)?", text) and int(float(text)) > 0:
        return int(float(text)), None
    return None, "Serial number must be a positive whole number."


# ------------------------------------------------------------------ readers (each returns [(sheet_name, rows)])

def _limit(rows_iter):
    out = []
    for row in rows_iter:
        out.append(list(row))
        if len(out) > MAX_ROWS + HEADER_SCAN_ROWS + 1000:
            raise ImportFileError(f"The file has more than {MAX_ROWS} rows.")
    return out


def _read_openpyxl(data: bytes):
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
    except Exception as exc:
        raise ImportFileError("The Excel file could not be opened. It may be damaged or password-protected.") from exc
    try:
        return [(ws.title, _limit(ws.iter_rows(values_only=True))) for ws in wb.worksheets]
    finally:
        wb.close()


def _read_xlsb(data: bytes):
    from pyxlsb import open_workbook

    try:
        sheets = []
        with open_workbook(io.BytesIO(data)) as wb:
            for name in wb.sheets:
                with wb.get_sheet(name) as sh:
                    sheets.append((name, _limit([c.v for c in row] for row in sh.rows())))
        return sheets
    except ImportFileError:
        raise
    except Exception as exc:
        raise ImportFileError("The .xlsb file could not be opened. It may be damaged.") from exc


def _read_xls(data: bytes):
    import xlrd

    try:
        wb = xlrd.open_workbook(file_contents=data, on_demand=True)
    except Exception as exc:
        raise ImportFileError("The .xls file could not be opened. It may be damaged or password-protected.") from exc
    try:
        sheets = []
        for sh in wb.sheets():
            rows = []
            for r in range(min(sh.nrows, MAX_ROWS + HEADER_SCAN_ROWS + 1000)):
                rows.append([None if c.ctype in (xlrd.XL_CELL_EMPTY, xlrd.XL_CELL_BLANK) else c.value for c in sh.row(r)])
            sheets.append((sh.name, rows))
        return sheets
    finally:
        wb.release_resources()


def _read_csv(data: bytes):
    for encoding in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            text = data.decode(encoding)
            if "\x00" in text:
                continue
            break
        except UnicodeDecodeError:
            continue
    else:
        raise ImportFileError("The file is not a readable spreadsheet or CSV file.")
    sample = text[:4096]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t|")
    except csv.Error:
        dialect = csv.excel
    rows = _limit(csv.reader(io.StringIO(text), dialect))
    return [("CSV", [[c if c.strip() else None for c in row] for row in rows])]


def read_sheets(data: bytes):
    if data[:8] == OLE_MAGIC:
        return _read_xls(data)
    if data[:2] == b"PK":
        try:
            names = set(zipfile.ZipFile(io.BytesIO(data)).namelist())
        except zipfile.BadZipFile as exc:
            raise ImportFileError("The Excel file is damaged and could not be opened.") from exc
        if "xl/workbook.bin" in names:
            return _read_xlsb(data)
        if "xl/workbook.xml" in names:
            return _read_openpyxl(data)
        if "content.xml" in names:
            raise ImportFileError("OpenDocument (.ods) files aren't supported. Save the file as .xlsx and upload again.")
        raise ImportFileError("The file is not a spreadsheet.")
    if b"\x00" in data[:2048] and not data.startswith((b"\xff\xfe", b"\xfe\xff")):
        raise ImportFileError("The file is not a spreadsheet or CSV file.")
    return _read_csv(data)


# ------------------------------------------------------------------ header detection

def _find_header(sheets):
    """First sheet/row containing an Employee ID column and a Name column (serial optional)."""
    for sheet_name, rows in sheets:
        for idx, row in enumerate(rows[:HEADER_SCAN_ROWS]):
            best = {}  # field -> (strength, col); strongest wins, then leftmost
            for col, cell in enumerate(row):
                field, strength = classify_header(cell)
                if field and (field not in best or strength > best[field][0]):
                    best[field] = (strength, col)
            if "emp_id" in best and "name" in best:
                return sheet_name, rows, idx, {f: c for f, (_, c) in best.items()}
    raise ImportFileError(
        "Could not find the employee columns. The sheet needs a header row with an 'Employee ID' column and an "
        "'Employee Name' column (an 'S.No' / serial number column is optional)."
    )


# ------------------------------------------------------------------ main entry point

def parse_employee_workbook(data: bytes) -> dict:
    """Return {'rows': [...], 'errorCount', 'validCount', 'generalErrors', 'notices', 'canImport', 'sheet'}."""
    if not data:
        raise ImportFileError("The uploaded file is empty.")
    sheet_name, sheet_rows, header_idx, cols = _find_header(read_sheets(data))
    has_serial = "serial" in cols
    width = max(cols.values()) + 1

    rows = []
    for offset, values in enumerate(sheet_rows[header_idx + 1:], start=header_idx + 2):
        values = list(values) + [None] * width

        raw_serial = values[cols["serial"]] if has_serial else None
        raw_id, raw_name = values[cols["emp_id"]], values[cols["name"]]
        if all(clean_text(v) == "" for v in (raw_serial, raw_id, raw_name)):
            continue  # skip blank rows
        if len(rows) >= MAX_ROWS:
            raise ImportFileError(f"The file has more than {MAX_ROWS} employee rows.")

        errors = []
        if has_serial:
            serial, err = _parse_serial(raw_serial)
            if err:
                errors.append(err)
        else:
            serial = len(rows) + 1
        emp_id = clean_text(raw_id)
        if not emp_id:
            errors.append("Employee ID is missing.")
        elif not EMP_ID_PATTERN.fullmatch(emp_id):
            errors.append("Employee ID may only contain letters, digits, '-', '_', '/', '.' (max 50).")
        name = clean_text(raw_name)
        if not name:
            errors.append("Employee name is missing.")
        elif len(name) > MAX_NAME:
            errors.append(f"Employee name is longer than {MAX_NAME} characters.")
        rows.append({"row": offset, "serialNo": serial, "employeeId": emp_id, "name": name, "errors": errors})

    _flag_duplicates(rows, lambda r: r["employeeId"].upper() if r["employeeId"] else None, "Duplicate Employee ID")
    _flag_duplicates(rows, lambda r: r["serialNo"], "Duplicate serial number")

    if not rows:
        raise ImportFileError("The sheet has a header row but no employee rows.")

    notices = []
    if sheet_name != "CSV":
        notices.append(f"Read from sheet “{sheet_name}”.")
    if not has_serial:
        notices.append("No S.No column was found, so serial numbers were assigned 1, 2, 3… in row order.")

    error_count = sum(1 for r in rows if r["errors"])
    general = []
    if len(rows) < 3:
        general.append("At least 3 employees are needed for a Secret Santa draw.")
    return {
        "rows": rows,
        "errorCount": error_count,
        "validCount": len(rows) - error_count,
        "generalErrors": general,
        "notices": notices,
        "sheet": sheet_name,
        "canImport": error_count == 0 and not general,
    }


def _flag_duplicates(rows, key_fn, label):
    seen: dict = {}
    for r in rows:
        key = key_fn(r)
        if key is not None:
            seen.setdefault(key, []).append(r["row"])
    for r in rows:
        key = key_fn(r)
        if key is not None and len(seen[key]) > 1:
            others = [str(n) for n in seen[key] if n != r["row"]]
            r["errors"].append(f"{label} (also on row {', '.join(others)}).")
