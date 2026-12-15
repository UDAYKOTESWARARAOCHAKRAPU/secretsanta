import io

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

HEADERS = ["S.No", "Employee ID", "Employee Name", "Selected Number", "Gift Recipient ID", "Gift Recipient Name"]


def _safe(value):
    """Neutralise spreadsheet formula injection in text cells."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def build_export(event_name: str, records: list[dict]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Secret Santa"

    ws.append(HEADERS)
    header_fill = PatternFill("solid", fgColor="B3261E")
    thin = Side(style="thin", color="D0D0D0")
    for col in range(1, len(HEADERS) + 1):
        c = ws.cell(row=1, column=col)
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = header_fill
        c.alignment = Alignment(horizontal="center", vertical="center")

    for i, r in enumerate(records, start=1):
        ws.append([
            i,
            _safe(r["employeeId"]),
            _safe(r["name"]),
            r["selectedNumber"] if r["selectedNumber"] is not None else "",
            _safe(r["recipientEmployeeId"] or ""),
            _safe(r["recipientName"] or ""),
        ])

    widths = [8, 18, 32, 17, 20, 32]
    for idx, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(idx)].width = w
    for row in ws.iter_rows(min_row=1, max_row=ws.max_row, max_col=len(HEADERS)):
        for c in row:
            c.border = Border(top=thin, bottom=thin, left=thin, right=thin)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:F{max(ws.max_row, 1)}"
    wb.properties.title = event_name

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
