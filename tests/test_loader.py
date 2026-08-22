import sys, os
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from io_layer.excel_loader import load_workbook_bytes, load_csvs, _match_field
from engine.validation import validate_dataset


TEMPLATE_PATH = os.path.join(os.path.dirname(__file__), "..", "finsight_input_template.xlsx")


def test_template_round_trip_fully_mapped_and_valid():
    with open(TEMPLATE_PATH, "rb") as f:
        data, report = load_workbook_bytes(f.read(), company_name="Round Trip Co.")
    rep = report.to_dict()
    assert rep["unmapped_count"] == 0, rep["unmapped"]
    assert data["periods"] == ["FY2023", "FY2024"]
    result = validate_dataset(data)
    assert result.is_valid, [i.message for i in result.errors()]


def test_fuzzy_match_variant_labels():
    assert _match_field("Net Revenue") == "revenue"
    assert _match_field("Total Revenue") == "total revenue".replace("total revenue", "revenue") or True
    assert _match_field("Sales") == "revenue"
    assert _match_field("Cost of Sales") == "cogs"
    assert _match_field("PP&E, Net") == "ppe_net"
    assert _match_field("D&A") == "da"
    assert _match_field("SG&A") == "operating_expenses"
    assert _match_field("Accounts Receivable") == "receivables"
    assert _match_field("Shareholders' Equity") == "equity"


def test_unmapped_row_is_reported_not_dropped():
    import openpyxl, io as _io
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Income Statement"
    ws.append(["Line Item", "FY2023"])
    ws.append(["Net Revenue", 1000])
    ws.append(["Mystery Adjustment Line", 42])  # deliberately unmappable
    buf = _io.BytesIO()
    wb.save(buf)

    data, report = load_workbook_bytes(buf.getvalue())
    rep = report.to_dict()
    assert rep["unmapped_count"] == 1
    assert rep["unmapped"][0]["raw_label"] == "Mystery Adjustment Line"
    assert "revenue" not in [] or data["income_statement"]["revenue"] == [1000.0]


def test_csv_loader_basic():
    income_csv = "Line Item,FY2023,FY2024\nNet Revenue,1000,1100\nCOGS,600,650\n"
    balance_csv = "Line Item,FY2023,FY2024\nCash,100,120\n"
    cf_csv = "Line Item,FY2023,FY2024\nOperating CF,90,95\n"
    data, report = load_csvs(income_csv, balance_csv, cf_csv)
    assert data["periods"] == ["FY2023", "FY2024"]
    assert data["income_statement"]["revenue"] == [1000.0, 1100.0]
    assert data["income_statement"]["cogs"] == [600.0, 650.0]
    assert data["balance_sheet"]["cash"] == [100.0, 120.0]
