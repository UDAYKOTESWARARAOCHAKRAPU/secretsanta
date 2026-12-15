import pytest

from app.services.importer import ImportFileError, parse_employee_workbook
from tests.conftest import make_xlsx, staff


def test_valid_sheet_parses_all_rows():
    result = parse_employee_workbook(make_xlsx(staff(4)))
    assert result["canImport"] is True
    assert [r["employeeId"] for r in result["rows"]] == ["SC001", "SC002", "SC003", "SC004"]
    assert result["rows"][0]["serialNo"] == 1


def test_header_aliases_and_title_rows_are_accepted():
    data = make_xlsx([("Emp ID", "Name", "Serial Number"), ("A1", "Asha", 1), ("A2", "Ravi", 2), ("A3", "Lata", 3)],
                     headers=("SCERT staff list", None, None))
    result = parse_employee_workbook(data)
    assert result["canImport"]
    assert result["rows"][1] == {"row": 4, "serialNo": 2, "employeeId": "A2", "name": "Ravi", "errors": []}


def test_duplicate_ids_and_serials_are_flagged_on_both_rows():
    rows = [(1, "SC001", "A"), (2, "sc001", "B"), (2, "SC003", "C"), (4, "SC004", "D")]
    result = parse_employee_workbook(make_xlsx(rows))
    assert result["canImport"] is False
    errs = {r["row"]: " ".join(r["errors"]) for r in result["rows"]}
    assert "Duplicate Employee ID" in errs[2] and "Duplicate Employee ID" in errs[3]
    assert "Duplicate serial number" in errs[3] and "Duplicate serial number" in errs[4]
    assert errs[5] == ""


def test_missing_and_invalid_values():
    rows = [(None, "SC001", "A"), (2, "", "B"), (3, "SC003", ""), (-4, "SC004", "D"), ("x", "S C5", "E"), (6.0, 7, "F")]
    result = parse_employee_workbook(make_xlsx(rows))
    by_row = {r["row"]: r for r in result["rows"]}
    assert "missing" in by_row[2]["errors"][0]
    assert "Employee ID is missing." in by_row[3]["errors"]
    assert "Employee name is missing." in by_row[4]["errors"]
    assert "positive whole number" in by_row[5]["errors"][0]
    assert len(by_row[6]["errors"]) == 2
    assert by_row[7]["errors"] == [] and by_row[7]["serialNo"] == 6 and by_row[7]["employeeId"] == "7"


def test_control_characters_and_whitespace_are_cleaned():
    result = parse_employee_workbook(make_xlsx([(1, " SC001 ", "  Anil\t \n  Kumar "), (2, "SC002", "B"), (3, "SC003", "C")]))
    assert result["rows"][0]["name"] == "Anil Kumar"
    assert result["rows"][0]["employeeId"] == "SC001"


def test_blank_rows_skipped_and_minimum_three_employees():
    result = parse_employee_workbook(make_xlsx([(1, "SC001", "A"), (None, None, None), (2, "SC002", "B")]))
    assert len(result["rows"]) == 2
    assert result["canImport"] is False and result["generalErrors"]


def test_not_an_xlsx_raises():
    with pytest.raises(ImportFileError):
        parse_employee_workbook(b"this is not excel")


def test_missing_headers_raises():
    with pytest.raises(ImportFileError, match="Could not find the employee columns"):
        parse_employee_workbook(make_xlsx([(1, "x")], headers=("Foo", "Bar")))


# ---------------------------------------------------------------- any spreadsheet type

import os

from openpyxl import Workbook

FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")
SAMPLE_IDS = [f"SCERT{100 + i}" for i in range(1, 13)]


@pytest.mark.parametrize("fname", ["employees.xls", "employees.xlsb", "employees.xlsm"])
def test_excel_formats_saved_by_excel(fname):
    with open(os.path.join(FIXTURES, fname), "rb") as f:
        result = parse_employee_workbook(f.read())
    assert result["canImport"], result
    assert [r["employeeId"] for r in result["rows"]] == SAMPLE_IDS
    assert [r["serialNo"] for r in result["rows"]] == list(range(1, 13))
    assert result["rows"][0]["name"] == "Anitha Reddy"


@pytest.mark.parametrize("text,encoding", [
    ("S.No,Employee ID,Employee Name\n1,E1,Asha\n2,E2,Ravi\n3,E3,Lata\n", "utf-8"),
    ("Sl No;Emp Code;Name of Employee\r\n1;E1;Asha\r\n2;E2;Ravi\r\n3;E3;Lata\r\n", "utf-8-sig"),
    ("Serial\tStaff ID\tFull Name\n1\tE1\tAsha\n2\tE2\tRavi\n3\tE3\tLata\n", "cp1252"),
    ("S.No,Employee ID,Employee Name\n1,E1,Asha\n2,E2,Ravi\n3,E3,Lata\n", "utf-16"),
])
def test_csv_any_delimiter_and_encoding(text, encoding):
    result = parse_employee_workbook(text.encode(encoding))
    assert result["canImport"], result
    assert [(r["serialNo"], r["employeeId"], r["name"]) for r in result["rows"]] == [(1, "E1", "Asha"), (2, "E2", "Ravi"), (3, "E3", "Lata")]


def test_missing_serial_column_numbers_rows_in_order():
    data = make_xlsx([("E9", "Zed"), ("E4", "Amy"), ("E7", "Bob")], headers=("Employee ID", "Employee Name"))
    result = parse_employee_workbook(data)
    assert result["canImport"]
    assert [(r["serialNo"], r["employeeId"]) for r in result["rows"]] == [(1, "E9"), (2, "E4"), (3, "E7")]
    assert any("No S.No column" in n for n in result["notices"])


def test_extra_columns_and_ambiguous_headers_pick_the_right_ones():
    headers = ("Dept Code", "Father Name", "Sl.No.", "Designation", "Emp No", "Name of the Employee", "Mobile No")
    rows = [("D1", "X", 1, "Lecturer", 501, "Asha", "999"), ("D1", "Y", 2, "Clerk", 502, "Ravi", "888"),
            ("D2", "Z", 3, "Director", 503, "Lata", "777")]
    result = parse_employee_workbook(make_xlsx(rows, headers=headers))
    assert result["canImport"], result
    assert [(r["serialNo"], r["employeeId"], r["name"]) for r in result["rows"]] == [(1, "501", "Asha"), (2, "502", "Ravi"), (3, "503", "Lata")]


def test_finds_employee_table_on_a_later_sheet():
    wb = Workbook()
    wb.active.title = "Instructions"
    wb.active.append(["Please fill the next sheet"])
    ws = wb.create_sheet("Staff List")
    ws.append(["SCERT Staff 2026"])
    ws.append([])
    ws.append(["S.No", "Employee ID", "Employee Name"])
    for i in range(1, 4):
        ws.append([i, f"E{i}", f"Person {i}"])
    import io as _io
    buf = _io.BytesIO()
    wb.save(buf)
    result = parse_employee_workbook(buf.getvalue())
    assert result["sheet"] == "Staff List" and result["canImport"]
    assert result["rows"][0]["row"] == 4


def test_numeric_ids_and_text_marked_ids_keep_their_digits():
    result = parse_employee_workbook(make_xlsx([(1, 1001.0, "A"), (2, "'00123", "B"), (3, 7, "C")]))
    assert [r["employeeId"] for r in result["rows"]] == ["1001", "00123", "7"]


@pytest.mark.parametrize("data,msg", [
    (b"%PDF-1.7 binary\x00\x01\x02", "not a spreadsheet"),
    (b"PK\x03\x04garbage", "damaged"),
    (b"", "empty"),
])
def test_non_spreadsheets_are_rejected_clearly(data, msg):
    with pytest.raises(ImportFileError, match=msg):
        parse_employee_workbook(data)
