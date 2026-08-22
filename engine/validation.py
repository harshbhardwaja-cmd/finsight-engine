"""
Canonical dataset schema + validation.

A FinancialDataset is a plain dict:

{
  "company_name": str,
  "periods": ["FY2023", "FY2024", ...],          # aligned index across all line items
  "income_statement": {
      "revenue": [float, ...],
      "cogs": [float, ...],
      "operating_expenses": [float, ...],
      "da": [float, ...],                # depreciation & amortization
      "interest_expense": [float, ...],
      "tax_expense": [float, ...],
      "net_income": [float, ...],
  },
  "balance_sheet": {
      "cash": [float, ...],
      "receivables": [float, ...],
      "inventory": [float, ...],
      "other_current_assets": [float, ...],
      "ppe_net": [float, ...],
      "other_noncurrent_assets": [float, ...],
      "payables": [float, ...],
      "short_term_debt": [float, ...],
      "other_current_liabilities": [float, ...],
      "long_term_debt": [float, ...],
      "other_noncurrent_liabilities": [float, ...],
      "equity": [float, ...],
  },
  "cash_flow": {
      "operating_cf": [float, ...],
      "capex": [float, ...],
      "financing_cf": [float, ...],
      "investing_cf": [float, ...],
  }
}

All lists within a section must have the same length as `periods`.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Any

REQUIRED_SECTIONS = ("income_statement", "balance_sheet", "cash_flow")

REQUIRED_FIELDS = {
    "income_statement": [
        "revenue", "cogs", "operating_expenses", "da",
        "interest_expense", "tax_expense", "net_income",
    ],
    "balance_sheet": [
        "cash", "receivables", "inventory", "other_current_assets",
        "ppe_net", "other_noncurrent_assets",
        "payables", "short_term_debt", "other_current_liabilities",
        "long_term_debt", "other_noncurrent_liabilities", "equity",
    ],
    "cash_flow": [
        "operating_cf", "capex", "financing_cf", "investing_cf",
    ],
}

BALANCE_SHEET_TOLERANCE_PCT = 0.01  # 1% of total assets


@dataclass
class ValidationIssue:
    severity: str          # "error" | "warning"
    field: str
    message: str


@dataclass
class ValidationResult:
    is_valid: bool
    issues: list[ValidationIssue] = field(default_factory=list)

    def errors(self):
        return [i for i in self.issues if i.severity == "error"]

    def warnings(self):
        return [i for i in self.issues if i.severity == "warning"]

    def to_dict(self) -> dict[str, Any]:
        return {
            "is_valid": self.is_valid,
            "errors": [i.__dict__ for i in self.errors()],
            "warnings": [i.__dict__ for i in self.warnings()],
        }


def validate_dataset(data: dict[str, Any]) -> ValidationResult:
    issues: list[ValidationIssue] = []

    periods = data.get("periods")
    if not periods or not isinstance(periods, list):
        issues.append(ValidationIssue("error", "periods", "Missing or invalid `periods` list."))
        return ValidationResult(False, issues)
    n = len(periods)

    for section in REQUIRED_SECTIONS:
        block = data.get(section)
        if not isinstance(block, dict):
            issues.append(ValidationIssue("error", section, f"Missing section `{section}`."))
            continue
        for f in REQUIRED_FIELDS[section]:
            if f not in block:
                issues.append(ValidationIssue("error", f"{section}.{f}", "Missing required field."))
                continue
            values = block[f]
            if not isinstance(values, list) or len(values) != n:
                issues.append(ValidationIssue(
                    "error", f"{section}.{f}",
                    f"Expected {n} values (one per period), got {len(values) if isinstance(values, list) else 'non-list'}."
                ))
                continue
            for i, v in enumerate(values):
                if v is None:
                    issues.append(ValidationIssue("warning", f"{section}.{f}[{i}]", "Missing value; treated as 0 downstream."))
                elif not isinstance(v, (int, float)):
                    issues.append(ValidationIssue("error", f"{section}.{f}[{i}]", f"Non-numeric value: {v!r}"))

    # Business-logic sanity checks (only if the shape above is intact)
    if not any(i.severity == "error" for i in issues):
        income = data["income_statement"]
        bs = data["balance_sheet"]

        for i, rev in enumerate(income["revenue"]):
            if rev is not None and rev < 0:
                issues.append(ValidationIssue("warning", f"income_statement.revenue[{i}]", "Negative revenue is unusual — please confirm."))

        # Balance sheet must balance: assets == liabilities + equity
        for i in range(n):
            total_assets = sum(_val(bs, k, i) for k in
                                ["cash", "receivables", "inventory", "other_current_assets",
                                 "ppe_net", "other_noncurrent_assets"])
            total_liab = sum(_val(bs, k, i) for k in
                              ["payables", "short_term_debt", "other_current_liabilities",
                               "long_term_debt", "other_noncurrent_liabilities"])
            total_equity = _val(bs, "equity", i)
            diff = abs(total_assets - (total_liab + total_equity))
            tolerance = max(1.0, BALANCE_SHEET_TOLERANCE_PCT * total_assets)
            if diff > tolerance:
                issues.append(ValidationIssue(
                    "warning", f"balance_sheet[{periods[i]}]",
                    f"Balance sheet does not balance: Assets={total_assets:,.0f} vs "
                    f"Liabilities+Equity={(total_liab + total_equity):,.0f} (diff {diff:,.0f})."
                ))

    is_valid = not any(i.severity == "error" for i in issues)
    return ValidationResult(is_valid, issues)


def _val(block: dict, key: str, i: int) -> float:
    v = block.get(key, [None] * (i + 1))[i]
    return v if isinstance(v, (int, float)) else 0.0
