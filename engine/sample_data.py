"""Hand-written sample dataset used for the /api/sample demo endpoint and tests."""

SAMPLE_DATASET = {
    "company_name": "Acme Fixtures Co.",
    "periods": ["FY2023", "FY2024"],
    "operating_metrics": {
        "customers": [480, 505],
    },
    "income_statement": {
        "revenue": [12_000_000, 13_500_000],
        "cogs": [7_200_000, 8_300_000],
        "operating_expenses": [3_100_000, 3_400_000],
        "da": [450_000, 480_000],
        "interest_expense": [220_000, 260_000],
        "tax_expense": [280_000, 300_000],
        "net_income": [750_000, 780_000],
    },
    "balance_sheet": {
        "cash": [1_400_000, 1_150_000],
        "receivables": [1_600_000, 1_950_000],
        "inventory": [1_900_000, 2_200_000],
        "other_current_assets": [300_000, 320_000],
        "ppe_net": [4_200_000, 4_350_000],
        "other_noncurrent_assets": [500_000, 520_000],
        "payables": [1_100_000, 1_250_000],
        "short_term_debt": [600_000, 700_000],
        "other_current_liabilities": [400_000, 420_000],
        "long_term_debt": [2_800_000, 3_100_000],
        "other_noncurrent_liabilities": [350_000, 360_000],
        "equity": [4_650_000, 4_660_000],
    },
    "cash_flow": {
        "operating_cf": [1_050_000, 980_000],
        "capex": [-500_000, -560_000],
        "financing_cf": [150_000, 120_000],
        "investing_cf": [-500_000, -560_000],
    },
}


# Five-year version of the same company, used to demonstrate/test statistical
# anomaly detection (z-scores need a historical distribution to compare
# against — two periods alone can't support that). FY2023/FY2024 are
# IDENTICAL to SAMPLE_DATASET above; FY2020-FY2022 are added history where
# receivables grow in line with revenue (~9%/yr) right up until FY2024,
# where receivables growth (21.9%) suddenly outpaces revenue growth (12.5%)
# — the statistical anomaly this dataset exists to demonstrate.
SAMPLE_DATASET_5YR = {
    "company_name": "Acme Fixtures Co.",
    "periods": ["FY2020", "FY2021", "FY2022", "FY2023", "FY2024"],
    "operating_metrics": {
        "customers": [390, 415, 445, 480, 505],
    },
    "income_statement": {
        "revenue":            [9_355_000, 10_010_000, 11_110_000, 12_000_000, 13_500_000],
        "cogs":               [5_691_000, 6_032_000, 6_635_000, 7_200_000, 8_300_000],
        "operating_expenses": [2_461_000, 2_633_000, 2_844_000, 3_100_000, 3_400_000],
        "da":                 [350_000, 390_000, 420_000, 450_000, 480_000],
        "interest_expense":   [150_000, 175_000, 195_000, 220_000, 260_000],
        "tax_expense":        [190_000, 220_000, 250_000, 280_000, 300_000],
        "net_income":         [560_000, 610_000, 680_000, 750_000, 780_000],
    },
    "balance_sheet": {
        "cash":                        [1_120_000, 1_232_000, 1_317_000, 1_400_000, 1_150_000],
        "receivables":                 [1_242_000, 1_335_000, 1_468_000, 1_600_000, 1_950_000],
        "inventory":                   [1_501_000, 1_599_000, 1_751_000, 1_900_000, 2_200_000],
        "other_current_assets":        [240_000, 258_000, 278_000, 300_000, 320_000],
        "ppe_net":                     [3_480_000, 3_700_000, 3_950_000, 4_200_000, 4_350_000],
        "other_noncurrent_assets":     [415_000, 440_000, 470_000, 500_000, 520_000],
        "payables":                    [873_000, 934_000, 1_019_000, 1_100_000, 1_250_000],
        "short_term_debt":             [480_000, 520_000, 560_000, 600_000, 700_000],
        "other_current_liabilities":   [330_000, 350_000, 375_000, 400_000, 420_000],
        "long_term_debt":              [2_370_000, 2_500_000, 2_650_000, 2_800_000, 3_100_000],
        "other_noncurrent_liabilities": [295_000, 310_000, 330_000, 350_000, 360_000],
        "equity":                      [3_650_000, 3_950_000, 4_300_000, 4_650_000, 4_660_000],
    },
    "cash_flow": {
        "operating_cf": [747_000, 822_000, 937_000, 1_050_000, 980_000],
        "capex":        [-320_000, -380_000, -440_000, -500_000, -560_000],
        "financing_cf": [80_000, 100_000, 120_000, 150_000, 120_000],
        "investing_cf": [-320_000, -380_000, -440_000, -500_000, -560_000],
    },
}
