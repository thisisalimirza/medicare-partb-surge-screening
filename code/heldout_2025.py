#!/usr/bin/env python3
"""Retrospective held-out check: 2024 watchlist (frozen prespecified code rule) vs 2025 spending.
2025 spending comes from the CMS Physician/Supplier Procedure Summary (PSPS) 2024 and 2025 files.
Output: out/heldout_results.json, out/heldout_code_level.csv, out/reconcile_2024_summary.csv"""
import pandas as pd, numpy as np, json, os, hashlib
from scipy import stats
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out"); os.makedirs(OUT, exist_ok=True)
W = pd.read_csv(os.path.join(ROOT, "out/tables/watchlist_2024_all_approaches.csv"), dtype={"unit": str})
FL = set(W[(W.approach == "Prespecified code rule") & (W.stratum != "lab")].unit)
assert len(FL) == 52

def geo(yy):
    f = [x for x in os.listdir(os.path.join(ROOT, "data/raw")) if f"_D{yy}_Geo" in x][0]
    d = pd.read_csv(os.path.join(ROOT, "data/raw", f), dtype=str)
    n = d[d.Rndrng_Prvdr_Geo_Lvl == "National"].copy()
    for c in ["Tot_Srvcs", "Avg_Mdcr_Alowd_Amt", "Avg_Mdcr_Pymt_Amt"]: n[c] = pd.to_numeric(n[c])
    n["allowed"] = n.Tot_Srvcs * n.Avg_Mdcr_Alowd_Amt; n["paid"] = n.Tot_Srvcs * n.Avg_Mdcr_Pymt_Amt
    return n.groupby("HCPCS_Cd")[["allowed", "paid"]].sum()
G = geo("24")
P24 = pd.read_csv(os.path.join(ROOT, "data/psps/psps_2024_by_code.csv"), dtype={"HCPCS_CD": str}).set_index("HCPCS_CD")
P25 = pd.read_csv(os.path.join(ROOT, "data/psps/psps_2025_by_code.csv"), dtype={"HCPCS_CD": str}).set_index("HCPCS_CD")
S = pd.read_csv(os.path.join(ROOT, "out/tables/code_to_class_map.csv"), dtype=str).set_index("HCPCS_Cd").stratum
M = G.join(P24, how="left", lsuffix="_g", rsuffix="_p")
M["stratum"] = S.reindex(M.index)
E = M[(M.stratum != "lab") & (M.allowed_g >= 10e6)].copy()
E["flagged"] = E.index.isin(FL)
E["psps_paid_2025"] = P25.paid.reindex(E.index).fillna(0.0)
E["psps_allowed_2025"] = P25.allowed.reindex(E.index).fillna(0.0)
E["R"] = E.psps_paid_2025 / E.paid_p                      # primary: PSPS payment ratio 2025/2024
E["R_allowed_psps"] = E.psps_allowed_2025 / E.allowed_p    # sensitivity: PSPS allowed ratio (allowed suppressed in many rows)
E["R_geoallowed_to_pspsallowed"] = E.psps_allowed_2025 / E.allowed_g  # sensitivity: mixed sources
E["ratio_allowed_2024"] = E.allowed_p / E.allowed_g
E["ratio_paid_2024"] = E.paid_p / E.paid_g

# 2. reconciliation, 2024
rec = []
for name, s in [("All eligible non-laboratory codes", E), ("Flagged in 2024", E[E.flagged]), ("Not flagged in 2024", E[~E.flagged]),
                ("Skin-substitute codes", E[E.stratum == "skin"]), ("Non-skin codes", E[E.stratum != "skin"])]:
    rp, ra = s.ratio_paid_2024, s.ratio_allowed_2024
    rec.append(dict(group=name, n=len(s),
        paid_ratio_median=rp.median(), paid_ratio_q1=rp.quantile(.25), paid_ratio_q3=rp.quantile(.75),
        paid_within_5pct=((rp - 1).abs() <= .05).mean(), paid_within_10pct=((rp - 1).abs() <= .10).mean(),
        paid_aggregate_ratio=s.paid_p.sum() / s.paid_g.sum(), paid_spearman=s.paid_g.corr(s.paid_p, method="spearman"),
        allowed_ratio_median=ra.median(), allowed_ratio_q1=ra.quantile(.25), allowed_ratio_q3=ra.quantile(.75),
        allowed_within_5pct=((ra - 1).abs() <= .05).mean(), allowed_within_10pct=((ra - 1).abs() <= .10).mean(),
        allowed_aggregate_ratio=s.allowed_p.sum() / s.allowed_g.sum(), allowed_spearman=s.allowed_g.corr(s.allowed_p, method="spearman"),
        paid_outside_5pct=int(((rp - 1).abs() > .05).sum())))
REC = pd.DataFrame(rec); REC.to_csv(os.path.join(OUT, "reconcile_2024_summary.csv"), index=False)
E[((E.ratio_paid_2024 - 1).abs() > .05)][["stratum", "flagged", "paid_g", "paid_p", "ratio_paid_2024", "allowed_g", "allowed_p", "ratio_allowed_2024"]].to_csv(os.path.join(OUT, "reconcile_2024_paid_outliers.csv"))

def hl_shift(a, b): return float(np.median(np.subtract.outer(a, b)))
def boot_ci(a, b, fn, B=10000, seed=20261214):
    rng = np.random.default_rng(seed); vals = []
    for _ in range(B):
        vals.append(fn(rng.choice(a, len(a)), rng.choice(b, len(b))))
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))
def rb(a, b):
    u = stats.mannwhitneyu(a, b, alternative="two-sided", method="asymptotic").statistic
    return 2 * u / (len(a) * len(b)) - 1

def compare(s, col, label):
    a = s[s.flagged][col].values; b = s[~s.flagged][col].values
    w = stats.mannwhitneyu(a, b, alternative="two-sided", method="asymptotic")
    fa, fb = s[s.flagged], s[~s.flagged]
    col25 = "psps_paid_2025" if col == "R" else "psps_allowed_2025"
    col24 = "paid_p" if col == "R" else ("allowed_p" if col == "R_allowed_psps" else "allowed_g")
    out = dict(label=label, outcome=col, n_flagged=len(a), n_unflagged=len(b),
        median_flagged=float(np.median(a)), median_flagged_ci=boot_ci(a, b, lambda x, y: np.median(x)),
        median_unflagged=float(np.median(b)), median_unflagged_ci=boot_ci(a, b, lambda x, y: np.median(y)),
        hl_shift=hl_shift(a, b), hl_shift_ci=boot_ci(a, b, hl_shift),
        U=float(w.statistic), P=float(w.pvalue), rank_biserial=float(rb(a, b)), rank_biserial_ci=boot_ci(a, b, rb, B=4000),
        aggregate_flagged=float(fa[col25].sum() / fa[col24].sum()), aggregate_unflagged=float(fb[col25].sum() / fb[col24].sum()),
        doubled_flagged=int((a >= 2).sum()), doubled_unflagged=int((b >= 2).sum()),
        declined_flagged=int((a < 1).sum()), declined_unflagged=int((b < 1).sum()),
        ties=int(pd.concat([pd.Series(a), pd.Series(b)]).duplicated().sum()))
    # Fisher exact on doubling
    t = [[out["doubled_flagged"], len(a) - out["doubled_flagged"]], [out["doubled_unflagged"], len(b) - out["doubled_unflagged"]]]
    out["doubling_fisher_P"] = float(stats.fisher_exact(t)[1])
    return out

R = {}
R["primary"] = compare(E, "R", "Primary: PSPS Medicare payment ratio 2025/2024, all eligible non-laboratory codes")
R["sens_excl_skin"] = compare(E[E.stratum != "skin"], "R", "Sensitivity: excluding skin-substitute codes")
R["skin_only"] = compare(E[E.stratum == "skin"], "R", "Skin-substitute codes only")
R["sens_psps_allowed"] = compare(E, "R_allowed_psps", "Sensitivity: PSPS allowed-charge ratio")
R["sens_psps_allowed_excl_skin"] = compare(E[E.stratum != "skin"], "R_allowed_psps", "Sensitivity: PSPS allowed-charge ratio, excluding skin")
R["sens_mixed_allowed"] = compare(E, "R_geoallowed_to_pspsallowed", "Sensitivity: 2025 PSPS allowed / 2024 Geography allowed")
R["sens_mixed_allowed_excl_skin"] = compare(E[E.stratum != "skin"], "R_geoallowed_to_pspsallowed", "Sensitivity: mixed allowed, excluding skin")
# exclude codes where 2024 payment disagreed >5% between sources
ok = E[(E.ratio_paid_2024 - 1).abs() <= .05]
R["sens_excl_reconcile_outliers"] = compare(ok, "R", "Sensitivity: excluding codes whose 2024 payments differed >5% between PSPS and Geography")
R["sens_excl_reconcile_outliers_excl_skin"] = compare(ok[ok.stratum != "skin"], "R", "Sensitivity: reconcile-consistent codes, excluding skin")
# Holm across the primary and the prespecified sensitivity (exclude skin)
ps = [R["primary"]["P"], R["sens_excl_skin"]["P"]]
order = np.argsort(ps); adj = [0, 0]; run = 0
for k, i in enumerate(order):
    run = max(run, min(1, (len(ps) - k) * ps[i])); adj[i] = run
R["holm_primary_and_excl_skin"] = adj

# permutation P for the primary (Monte Carlo, 1,000,000 draws) as a check on the asymptotic P
rng = np.random.default_rng(20261214)
allv = E.R.values; nf = int(E.flagged.sum()); obs = R["primary"]["U"]
cnt = 0; N = 200000
ranks = stats.rankdata(allv)
obs_rs = ranks[E.flagged.values].sum()
for _ in range(N):
    idx = rng.choice(len(allv), nf, replace=False)
    if abs(ranks[idx].sum() - nf * (len(allv) + 1) / 2) >= abs(obs_rs - nf * (len(allv) + 1) / 2) - 1e-9: cnt += 1
R["primary_permutation_P"] = (cnt + 1) / (N + 1); R["permutation_draws"] = N
R["absent_2025"] = E[E.psps_paid_2025 == 0].index.tolist()
json.dump(R, open(os.path.join(OUT, "heldout_results.json"), "w"), indent=1, default=float)
E.to_csv(os.path.join(OUT, "heldout_code_level.csv"))
for k, v in R.items():
    if isinstance(v, dict):
        print(f"{k}: n {v['n_flagged']}/{v['n_unflagged']} medF {v['median_flagged']:.3f} {tuple(round(x,3) for x in v['median_flagged_ci'])} medU {v['median_unflagged']:.3f} {tuple(round(x,3) for x in v['median_unflagged_ci'])} HL {v['hl_shift']:.3f} {tuple(round(x,3) for x in v['hl_shift_ci'])} U {v['U']:.0f} P {v['P']:.3g} rb {v['rank_biserial']:.3f} {tuple(round(x,3) for x in v['rank_biserial_ci'])} agg {v['aggregate_flagged']:.3f}/{v['aggregate_unflagged']:.3f} dbl {v['doubled_flagged']}/{v['doubled_unflagged']} fisherP {v['doubling_fisher_P']:.3g} ties {v['ties']}")
print("holm", adj, "permP", R["primary_permutation_P"], "absent", R["absent_2025"])
print(REC.round(4).to_string())
