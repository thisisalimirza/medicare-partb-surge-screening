#!/usr/bin/env python3
"""Aggregate CMS Physician/Supplier Procedure Summary (PSPS) 2024 and 2025 CSVs to code-level totals.
Input : data/psps/PSPS_2024.csv and data/psps/PSPS_2025.csv
Output: data/psps/psps_2024_by_code.csv and data/psps/psps_2025_by_code.csv"""
import os
import pandas as pd

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PSPS = os.path.join(ROOT, "data/psps")

for y in (2024, 2025):
    parts = []
    for ch in pd.read_csv(os.path.join(PSPS, f"PSPS_{y}.csv"), dtype=str, chunksize=2_000_000):
        ch.columns = [c.replace("PSPS_", "") for c in ch.columns]
        for c in ["ALLOWED_CHARGE_AMT", "NCH_PAYMENT_AMT", "SUBMITTED_SERVICE_CNT"]:
            ch[c + "_num"] = pd.to_numeric(ch[c], errors="coerce")
            ch[c + "_supp"] = ch[c].eq("*")
        g = ch.groupby("HCPCS_CD").agg(
            allowed=("ALLOWED_CHARGE_AMT_num", "sum"),
            paid=("NCH_PAYMENT_AMT_num", "sum"),
            services=("SUBMITTED_SERVICE_CNT_num", "sum"),
            n_rows=("HCPCS_CD", "size"),
            allowed_supp_rows=("ALLOWED_CHARGE_AMT_supp", "sum"),
            paid_supp_rows=("NCH_PAYMENT_AMT_supp", "sum"),
            svc_supp_rows=("SUBMITTED_SERVICE_CNT_supp", "sum"),
        ).reset_index()
        parts.append(g)
    A = pd.concat(parts).groupby("HCPCS_CD").sum().reset_index()
    A.to_csv(os.path.join(PSPS, f"psps_{y}_by_code.csv"), index=False)
    print(y, len(A), A.allowed.sum() / 1e9, A.paid.sum() / 1e9, flush=True)
