"""
Parses an uploaded Excel workbook (three sheets: Income Statement, Balance
Sheet, Cash Flow) — or three separate CSVs — into the canonical dataset dict
consumed by engine/*.

Column headers in row 1 (after the "Line Item" label column) are treated as
period labels. Row labels are fuzzy-matched against a canonical alias table
so that "Net Revenue", "Total Revenue", "Sales" etc. all resolve to
`revenue`. Unmapped rows are reported, never silently dropped.
"""
from __future__ import annotations
import io
import re
import difflib
from typing import Any, BinaryIO

import openpyxl

# canonical_field -> (section, [aliases...])
FIELD_ALIASES: dict[str, tuple[str, list[str]]] = {
    "revenue": ("income_statement", ["revenue", "net revenue", "total revenue", "sales", "net sales", "turnover"]),
    "cogs": ("income_statement", ["cogs", "cost of goods sold", "cost of sales", "cost of revenue"]),
    "operating_expenses": ("income_statement", ["operating expenses", "opex", "sg and a", "sga", "selling general and administrative"]),
    "da": ("income_statement", ["da", "d and a", "depreciation and amortization", "depreciation amortization"]),
    "interest_expense": ("income_statement", ["interest expense", "interest paid", "finance cost", "finance costs"]),
    "tax_expense": ("income_statement", ["tax expense", "income tax expense", "income tax", "taxes"]),
    "net_income": ("income_statement", ["net income", "net profit", "net earnings", "profit after tax", "pat"]),

    "cash": ("balance_sheet", ["cash", "cash and cash equivalents", "cash equivalents"]),
    "receivables": ("balance_sheet", ["receivables", "trade receivables", "accounts receivable", "ar"]),
    "inventory": ("balance_sheet", ["inventory", "inventories", "stock"]),
    "other_current_assets": ("balance_sheet", ["other current assets", "prepaid expenses and other current assets"]),
    "ppe_net": ("balance_sheet", ["ppe net", "property plant and equipment net", "net ppe", "fixed assets net"]),
    "other_noncurrent_assets": ("balance_sheet", ["other noncurrent assets", "other non current assets", "other long term assets"]),
    "payables": ("balance_sheet", ["payables", "trade payables", "accounts payable", "ap"]),
    "short_term_debt": ("balance_sheet", ["short term debt", "current portion of long term debt", "short term borrowings"]),
    "other_current_liabilities": ("balance_sheet", ["other current liabilities", "accrued liabilities"]),
    "long_term_debt": ("balance_sheet", ["long term debt", "long term borrowings", "non current debt"]),
    "other_noncurrent_liabilities": ("balance_sheet", ["other noncurrent liabilities", "other non current liabilities", "other long term liabilities"]),
    "equity": ("balance_sheet", ["equity", "total equity", "shareholders equity", "stockholders equity"]),

    "operating_cf": ("cash_flow", ["operating cf", "cash flow from operations", "operating cash flow", "net cash from operating activities"]),
    "capex": ("cash_flow", ["capex", "capital expenditures", "purchase of ppe", "purchases of property plant and equipment"]),
    "financing_cf": ("cash_flow", ["financing cf", "cash flow from financing", "net cash from financing activities"]),
    "investing_cf": ("cash_flow", ["investing cf", "cash flow from investing", "net cash from investing activities"]),
}

# section -> sheet name expected in the workbook
SECTION_SHEETS = {
    "income_statement": "Income Statement",
    "balance_sheet": "Balance Sheet",
    "cash_flow": "Cash Flow",
}


def _normalize(label: str) -> str:
    label = label.lower().strip()
    label = label.replace("&", "")  # "PP&E" -> "ppe", "D&A" -> "da" (abbreviation join, not "and")
    label = re.sub(r"[^a-z0-9 ]", " ", label)
    label = re.sub(r"\s+", " ", label).strip()
    return label


_ALIAS_LOOKUP: dict[str, str] = {}
for canonical, (_, aliases) in FIELD_ALIASES.items():
    for alias in aliases:
        _ALIAS_LOOKUP[_normalize(alias)] = canonical


def _match_field(raw_label: str) -> str | None:
    norm = _normalize(raw_label)
    if not norm:
        return None
    if norm in _ALIAS_LOOKUP:
        return _ALIAS_LOOKUP[norm]
    close = difflib.get_close_matches(norm, _ALIAS_LOOKUP.keys(), n=1, cutoff=0.82)
    if close:
        return _ALIAS_LOOKUP[close[0]]
    return None


class LoadReport:
    def __init__(self):
        self.mapped: list[tuple[str, str, str]] = []   # (sheet, raw_label, canonical_field)
        self.unmapped: list[tuple[str, str]] = []       # (sheet, raw_label)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mapped_count": len(self.mapped),
            "unmapped_count": len(self.unmapped),
            "mapped": [{"sheet": s, "raw_label": r, "field": f} for s, r, f in self.mapped],
            "unmapped": [{"sheet": s, "raw_label": r} for s, r in self.unmapped],
        }


def _parse_sheet(ws, section: str, report: LoadReport) -> tuple[list[str], dict[str, list[float]]]:
    rows = list(ws.iter_rows(values_only=True))
    if not rows:
        return [], {}
    header = rows[0]
    periods = [str(c).strip() for c in header[1:] if c is not None and str(c).strip() != ""]
    n_periods = len(periods)

    fields: dict[str, list[float]] = {}
    for row in rows[1:]:
        if not row or row[0] in (None, ""):
            continue
        raw_label = str(row[0]).strip()
        canonical = _match_field(raw_label)
        values = list(row[1:1 + n_periods])
        values = [float(v) if isinstance(v, (int, float)) else 0.0 for v in values]
        while len(values) < n_periods:
            values.append(0.0)
        if canonical is None:
            report.unmapped.append((SECTION_SHEETS[section], raw_label))
            continue
        report.mapped.append((SECTION_SHEETS[section], raw_label, canonical))
        fields[canonical] = values

    return periods, fields


def load_workbook_bytes(file_bytes: bytes, company_name: str = "Uploaded Company") -> tuple[dict[str, Any], LoadReport]:
    wb = openpyxl.load_workbook(io.BytesIO(file_bytes), data_only=True)
    report = LoadReport()
    dataset: dict[str, Any] = {"company_name": company_name, "periods": None,
                                "income_statement": {}, "balance_sheet": {}, "cash_flow": {}}

    for section, sheet_name in SECTION_SHEETS.items():
        matched_sheet_name = _find_sheet(wb, sheet_name)
        if matched_sheet_name is None:
            continue
        ws = wb[matched_sheet_name]
        periods, fields = _parse_sheet(ws, section, report)
        if dataset["periods"] is None:
            dataset["periods"] = periods
        dataset[section] = fields

    if dataset["periods"] is None:
        dataset["periods"] = []

    return dataset, report


def _find_sheet(wb, expected_name: str) -> str | None:
    target = _normalize(expected_name)
    for name in wb.sheetnames:
        if _normalize(name) == target:
            return name
    # fuzzy fallback
    close = difflib.get_close_matches(target, [_normalize(n) for n in wb.sheetnames], n=1, cutoff=0.7)
    if close:
        for name in wb.sheetnames:
            if _normalize(name) == close[0]:
                return name
    return None


def load_csvs(income_csv: str, balance_csv: str, cashflow_csv: str,
              company_name: str = "Uploaded Company") -> tuple[dict[str, Any], LoadReport]:
    """Each argument is raw CSV text: first column = line item label, remaining columns = periods."""
    import csv as csv_mod

    report = LoadReport()
    dataset: dict[str, Any] = {"company_name": company_name, "periods": None,
                                "income_statement": {}, "balance_sheet": {}, "cash_flow": {}}

    sources = {
        "income_statement": income_csv,
        "balance_sheet": balance_csv,
        "cash_flow": cashflow_csv,
    }
    for section, text in sources.items():
        reader = list(csv_mod.reader(io.StringIO(text)))
        if not reader:
            continue
        header = reader[0]
        periods = [c.strip() for c in header[1:] if c.strip()]
        n_periods = len(periods)
        fields: dict[str, list[float]] = {}
        for row in reader[1:]:
            if not row or not row[0].strip():
                continue
            raw_label = row[0].strip()
            canonical = _match_field(raw_label)
            values = row[1:1 + n_periods]
            parsed = []
            for v in values:
                try:
                    parsed.append(float(v.replace(",", "")) if v.strip() else 0.0)
                except ValueError:
                    parsed.append(0.0)
            while len(parsed) < n_periods:
                parsed.append(0.0)
            if canonical is None:
                report.unmapped.append((SECTION_SHEETS[section], raw_label))
                continue
            report.mapped.append((SECTION_SHEETS[section], raw_label, canonical))
            fields[canonical] = parsed
        if dataset["periods"] is None:
            dataset["periods"] = periods
        dataset[section] = fields

    if dataset["periods"] is None:
        dataset["periods"] = []

    return dataset, report
