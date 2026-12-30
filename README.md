# Code Churn and Review Burden in Public-Data Screening of Medicare Part B Spending Surges

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25805860.svg)](https://doi.org/10.5281/zenodo.25805860)

Analysis scripts and deterministic HCPCS-to-product-class mapping accompanying:

> Mirza A. Code Churn and Review Burden in Public-Data Screening of Medicare Part B Spending Surges. Working paper, 2026.

## Repository Contents

- `code/01_rebuild.py` — Main analysis pipeline reproducing all 2019–2024 look-back statistics, the 2×2 factorial screening comparison (code vs. product class × with vs. without concentration), code-to-class escalation, the exploratory weighted-HHI rule, and the 2024 watchlist.
- `code/class_rules.py` — Deterministic HCPCS code-to-product-class assignment rules.
- `code/agg_psps.py` — Aggregates the raw 2024 and 2025 CMS Physician/Supplier Procedure Summary (PSPS) CSV files to HCPCS code-level totals.
- `code/heldout_2025.py` — Retrospective held-out check comparing 2025-to-2024 PSPS Medicare payments between codes flagged and not flagged by the 2024 prespecified code rule.
- `data/code_to_class_map.csv` — Full deterministic mapping of all 10,404 HCPCS codes observed in 2019–2024 to product classes and strata.
- `data/source_sha256.txt` — SHA-256 checksums for all raw CMS input files used in the study.
- `requirements.txt` — Python package versions used to run the analyses.

## Data Sources (Public CMS Files)

Raw CMS CSV files are not committed to this repository due to file size. All inputs are publicly available from the Centers for Medicare & Medicaid Services (CMS):

1. **Medicare Physician & Other Practitioners — by Geography and Service (data years 2019–2024)**
   - URL: https://data.cms.gov/provider-summary-by-type-of-service/medicare-physician-other-practitioners/medicare-physician-other-practitioners-by-geography-and-service
   - Download each year's CSV and place all six files in `data/raw/` with filenames matching `MUP_PHY_*_D19_Geo.csv` through `MUP_PHY_*_D24_Geo.csv`.
2. **Physician/Supplier Procedure Summary (PSPS, data years 2024–2025)** (for the retrospective 2025 held-out check)
   - URL: https://data.cms.gov/summary-statistics-on-use-and-payments/physiciansupplier-procedure-summary
   - Download the 2024 and 2025 CSVs and save them as `data/psps/PSPS_2024.csv` and `data/psps/PSPS_2025.csv`.
3. **Verify checksums** against `data/source_sha256.txt` before running.

## How to Run

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 1. Main look-back, 2x2 comparison, code-to-class escalation, and 2024 watchlist (~1 min)
python3 code/01_rebuild.py

# 2. Retrospective 2025 held-out check (requires PSPS 2024 and 2025 CSVs)
python3 code/agg_psps.py
python3 code/heldout_2025.py
```

Outputs are written to `out/rebuilt_values.json`, `out/tables/*.csv`, and `out/heldout_results.json`.

## AI Assistance Disclosure

The author used Claude Opus 5.5 to assist with writing and debugging analysis code, running and checking analyses, and drafting and editing the manuscript. The author reviewed all code, verified every reported number against analysis outputs, and takes full responsibility for the content.

## License

Code is released under the MIT License (`LICENSE`).

## Citation

Mirza A. Code and Product-Class Mapping for Public-Data Screening of Medicare Part B Spending Surges (v1.0.0). Zenodo; 2026. https://doi.org/10.5281/zenodo.25805860
