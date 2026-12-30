"""Clean local rebuild of the Medicare Part B spending-surge screen (Mirza, 2026).
Input : the six CMS 'Medicare Physician & Other Practitioners - by Geography and Service' CSVs (service years 2019-2024) in data/raw/.
Output: out/rebuilt_values.json (every statistic the ledger checks) and out/tables/*.csv.
Run   : python3 code/01_rebuild.py   (from the project root; ~1 minute, <2 GB RAM)
Written independently of the October 2026 scripts, following the definitions stated in the paper and its CLASS_RULES."""
import glob, json, math, os, re, itertools, sys
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(__file__))
from class_rules import category, assign_class, is_single, SKIN

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW, OUT = os.path.join(ROOT, "data/raw"), os.path.join(ROOT, "out")
os.makedirs(os.path.join(OUT, "tables"), exist_ok=True)
V = {}  # rebuilt values
YEARS = range(2019, 2025)
FLAG_YEARS = (2020, 2021, 2022, 2023)

# ---------------- Step 1. Load files; allowed = average allowed x services --------------------------------
frames = []
for f in sorted(glob.glob(os.path.join(RAW, "MUP_PHY_*_Geo.csv"))):
    yr = 2000 + int(re.search(r"_D(\d\d)_Geo", f).group(1))
    d = pd.read_csv(f, dtype={"HCPCS_Cd": str, "Rndrng_Prvdr_Geo_Cd": str, "HCPCS_Drug_Ind": str}, low_memory=False)
    d["year"] = yr
    d["allowed"] = d["Avg_Mdcr_Alowd_Amt"] * d["Tot_Srvcs"]
    d["paid"] = d["Avg_Mdcr_Pymt_Amt"] * d["Tot_Srvcs"]
    frames.append(d[["year", "Rndrng_Prvdr_Geo_Lvl", "Rndrng_Prvdr_Geo_Desc", "HCPCS_Cd", "HCPCS_Desc", "HCPCS_Drug_Ind",
                     "Place_Of_Srvc", "Tot_Rndrng_Prvdrs", "Tot_Srvcs", "allowed", "paid"]])
geo = pd.concat(frames, ignore_index=True); del frames
natrows = geo[geo.Rndrng_Prvdr_Geo_Lvl == "National"]
strows = geo[geo.Rndrng_Prvdr_Geo_Lvl == "State"]

# national code-year table (sum over place of service)
nat = natrows.groupby(["year", "HCPCS_Cd"]).agg(allowed=("allowed", "sum"), paid=("paid", "sum"),
      nat_provs=("Tot_Rndrng_Prvdrs", "sum"), desc=("HCPCS_Desc", "first"), drug=("HCPCS_Drug_Ind", "first")).reset_index()
nat["category"] = [category(c, d) for c, d in zip(nat.HCPCS_Cd, nat.drug)]
# state code-year table
st = strows.groupby(["year", "HCPCS_Cd", "Rndrng_Prvdr_Geo_Desc"]).allowed.sum().rename("allowed").reset_index()
st = st.rename(columns={"Rndrng_Prvdr_Geo_Desc": "state"})

# ---------------- Step 2. Code-level concentration ---------------------------------------------------------
def hhi_of(x):
    x = np.clip(np.asarray(x, float), 0, None); t = x.sum()
    return float(((x / t) ** 2).sum() * 1e4) if t > 0 else 0.0
cc = st.groupby(["year", "HCPCS_Cd"]).agg(state_sum=("allowed", lambda s: s.clip(lower=0).sum()),
                                           hhi=("allowed", hhi_of),
                                           n_states=("allowed", lambda s: int((s > 0).sum())),
                                           top1=("allowed", lambda s: s.clip(lower=0).max() / s.clip(lower=0).sum() if s.clip(lower=0).sum() > 0 else np.nan)).reset_index()
nat = nat.merge(cc, on=["year", "HCPCS_Cd"], how="left")
nat["state_coverage"] = nat.state_sum / nat.allowed

# ---------------- Step 3. Classes (latest description and category of each code) -------------------------
latest = nat.sort_values("year").groupby("HCPCS_Cd").agg(desc=("desc", "last"), category=("category", "last"))
cl = [assign_class(c, r.desc, r.category) for c, r in latest.iterrows()]
latest["cls"] = [a for a, b in cl]; latest["stratum"] = [b for a, b in cl]
latest.to_csv(os.path.join(OUT, "tables/code_to_class_map.csv"))
nat = nat.join(latest[["cls", "stratum"]], on="HCPCS_Cd")
named = latest[~latest.cls.map(is_single)]
V["n_codes_total_2019_2024"] = len(latest)
V["n_codes_named_classes"] = len(named)
V["n_named_classes"] = named.cls.nunique()
V["n_single_code_classes"] = len(latest) - len(named)
V["pct_codes_named"] = 100 * len(named) / len(latest)
V["n_drug_classes_populated"] = named[named.stratum.eq("other") & ~named.cls.isin([n for n, _ in __import__("class_rules").SERVICE_FAMILIES])].cls.nunique()
V["n_lab_families"] = named[named.stratum == "lab"].cls.nunique()
V["n_service_families_populated"] = named.cls.isin([n for n, _ in __import__("class_rules").SERVICE_FAMILIES]).pipe(lambda s: named.cls[s].nunique())

# class-year table
st = st.join(latest.cls, on="HCPCS_Cd")
cy = nat.groupby(["cls", "year"]).agg(allowed=("allowed", "sum"), nat_provs=("nat_provs", "sum"),
                                       n_codes=("HCPCS_Cd", "nunique"), stratum=("stratum", "first")).reset_index()
pooled = st.groupby(["cls", "year", "state"]).allowed.sum().groupby(["cls", "year"]).apply(
    lambda s: float(((s / s.sum()) ** 2).sum() * 1e4)).rename("hhi")
nat["w"] = nat.allowed * nat.hhi
wmean = (nat.groupby(["cls", "year"]).w.sum(min_count=0) / nat.groupby(["cls", "year"]).allowed.sum()).rename("wmean_hhi")
cy = cy.join(pooled, on=["cls", "year"]).join(wmean, on=["cls", "year"])

# ---------------- Step 4. Overview and skin-substitute trend ---------------------------------------------
n24 = nat[nat.year == 2024]
V["total_allowed_2024_B"] = n24.allowed.sum() / 1e9
V["n_codes_2024"] = n24.HCPCS_Cd.nunique()
skin = nat[nat.stratum == "skin"]
for y in YEARS:
    s = skin[skin.year == y]
    V[f"skin_allowed_{y}_M"] = s.allowed.sum() / 1e6
    V[f"skin_paid_{y}_M"] = s.paid.sum() / 1e6
    V[f"skin_ncodes_{y}"] = int((s.allowed > 0).sum())
    V[f"skin_ncodes_rows_{y}"] = int(s.HCPCS_Cd.nunique())
    V[f"skin_share_of_total_{y}_pct"] = 100 * s.allowed.sum() / nat[nat.year == y].allowed.sum()
    V[f"skin_state_coverage_{y}_pct"] = 100 * s.state_sum.sum() / s.allowed.sum()
    V[f"skin_pooled_hhi_{y}"] = cy.query("cls == @SKIN and year == @y").hhi.iloc[0]
    V[f"skin_wmean_hhi_{y}"] = cy.query("cls == @SKIN and year == @y").wmean_hhi.iloc[0]
    if y > 2019:
        V[f"skin_class_growth_{y}_pct"] = 100 * (V[f"skin_allowed_{y}_M"] / V[f"skin_allowed_{y-1}_M"] - 1)
V["skin_fold_2019_2024"] = V["skin_allowed_2024_M"] / V["skin_allowed_2019_M"]
first_year = nat[nat.allowed > 0].groupby("HCPCS_Cd").year.min()
s24 = skin[skin.year == 2024].set_index("HCPCS_Cd").allowed
fy = first_year.reindex(s24.index)
V["skin_2024_in_codes_first_billed_2023plus_B"] = s24[fy >= 2023].sum() / 1e9
V["skin_n_codes_first_billed_2023plus"] = int(((fy >= 2023) & (s24 > 0)).sum())
present21 = set(nat[nat.year == 2021].HCPCS_Cd)
V["skin_2024_pct_in_codes_absent_2021"] = 100 * s24[~s24.index.isin(present21)].sum() / s24.sum()
V["skin_n_codes_absent_2021"] = int((~s24.index.isin(present21) & (s24 > 0)).sum())
vint = s24.groupby(fy).sum() / 1e6
vint.rename("allowed_2024_M").to_csv(os.path.join(OUT, "tables/skin_2024_by_first_year.csv"))
app = nat[nat.cls == "Skin-substitute application procedures"]
V["app_proc_allowed_2019_M"] = app[app.year == 2019].allowed.sum() / 1e6
V["app_proc_allowed_2024_M"] = app[app.year == 2024].allowed.sum() / 1e6
sst = st[(st.cls == SKIN) & (st.year == 2024)].groupby("state").allowed.sum().sort_values(ascending=False)
V["skin_top5_state_share_2024_pct"] = 100 * sst.iloc[:5].sum() / sst.sum()
V["skin_top5_states_2024"] = {k: round(v / 1e6, 1) for k, v in sst.iloc[:5].items()}

# worked example 2021
s21 = nat[(nat.stratum == "skin") & (nat.year == 2021)].copy()
s21["share"] = s21.allowed / s21.allowed.sum()
V["skin2021_n_member_codes"] = len(s21)
V["skin2021_n_codes_hhi_ge1500"] = int((s21.hhi >= 1500).sum())
V["skin2021_share_in_codes_hhi_ge1500_pct"] = 100 * s21[s21.hhi >= 1500].allowed.sum() / s21.allowed.sum()
top5 = s21.sort_values("allowed", ascending=False).head(5)
tops = st[(st.year == 2021) & st.HCPCS_Cd.isin(top5.HCPCS_Cd)].sort_values("allowed").groupby("HCPCS_Cd").tail(1).set_index("HCPCS_Cd")
V["A5_rows"] = [{"code": r.HCPCS_Cd, "allowed_M": r.allowed / 1e6, "share_pct": 100 * r.share, "top_state": tops.loc[r.HCPCS_Cd, "state"],
                 "top_state_share_pct": 100 * r.top1, "hhi": r.hhi, "share_x_hhi": r.share * r.hhi} for r in top5.itertuples()]
rest = s21[~s21.HCPCS_Cd.isin(top5.HCPCS_Cd)]
V["A5_other_allowed_M"] = rest.allowed.sum() / 1e6
V["A5_other_share_pct"] = 100 * rest.allowed.sum() / s21.allowed.sum()
V["A5_other_share_x_hhi"] = float((rest.share * rest.hhi).sum())
V["A5_total_M"] = s21.allowed.sum() / 1e6

# ---------------- Step 5. Unit features for the screen ---------------------------------------------------
codeP = nat.pivot_table(index="HCPCS_Cd", columns="year", values="allowed", aggfunc="sum").reindex(columns=YEARS).fillna(0)
clsP = cy.pivot_table(index="cls", columns="year", values="allowed", aggfunc="sum").reindex(columns=YEARS).fillna(0)

def units(t, level):
    base = (cy[cy.year == t].set_index("cls") if level == "class" else nat[nat.year == t].set_index("HCPCS_Cd")).copy()
    P = clsP if level == "class" else codeP
    prev = P[t - 1].reindex(base.index).fillna(0) if t - 1 in P.columns else pd.Series(0.0, index=base.index)
    base["prev"] = prev
    base["growth"] = np.where(prev > 0, base.allowed / prev.where(prev > 0) - 1, np.inf)
    base["a2024"] = P[2024].reindex(base.index).fillna(0)
    base["inc"] = base.a2024 - base.allowed
    return base

def rule(d, kind, spend=10e6, growth=0.5, hhi=1500, provs=100):
    s = (d.allowed >= spend) & (d.growth >= growth)
    if kind == "growth":
        return s
    conc = d["wmean_hhi"] if kind == "wmean" else d["hhi"]
    return s & ((conc >= hhi) | (d.nat_provs <= provs))

APPROACHES = [
    ("code", "composite", "Prespecified code rule"),
    ("code", "growth", "Code-level growth screen"),
    ("code_escalate", "composite", "Code-to-class escalation"),
    ("class", "composite", "Prespecified class rule"),
    ("class", "growth", "Secondary class growth screen"),
    ("class", "wmean", "Exploratory weighted-HHI rule"),
]
rows = []
for t in FLAG_YEARS:
    C = units(t, "class"); C = C[(C.stratum != "lab") & (C.allowed >= 10e6)]
    D = units(t, "code"); D = D[(D.stratum != "lab") & (D.allowed >= 10e6)]
    dbl = set(C.index[C.a2024 >= 2 * C.allowed])
    top = set(C.inc.nlargest(int(math.ceil(0.1 * len(C)))).index)
    pos = C.inc.clip(lower=0).sum(); pos_x = C.drop(SKIN, errors="ignore").inc.clip(lower=0).sum()
    skin24 = clsP.loc[SKIN, 2024]
    for level, kind, label in APPROACHES:
        if level == "code_escalate":
            sel_codes = D[rule(D, "composite")]
            fl = set(sel_codes.cls)
            sel = C.loc[list(fl)]
            n_named = sum(not is_single(c) for c in fl)
            isskin = pd.Series(sel.index == SKIN, index=sel.index)
            skin_cap = (skin24 if SKIN in fl else 0) / skin24
            rows.append(dict(t=t, approach=label, eligible=len(D), flagged=len(sel_codes), classes_touched=len(fl), named=n_named,
                single=len(fl) - n_named, flagged_spend_t_M=sel.allowed.sum() / 1e6, n_doubling=len(dbl),
                sens_dbl=100 * len(dbl & fl) / len(dbl), ppv_dbl=100 * len(dbl & fl) / len(fl) if fl else np.nan,
                sens_top=100 * len(top & fl) / len(top), ppv_top=100 * len(top & fl) / len(fl) if fl else np.nan,
                growth_cap=100 * sel.inc.sum() / pos, growth_cap_xskin=100 * sel[~isskin].inc.sum() / pos_x,
                skin24_cap=100 * skin_cap, skin_flagged=bool(SKIN in fl)))
        else:
            U = D if level == "code" else C
            sel = U[rule(U, kind)]
            fl = set(sel.cls) if level == "code" else set(sel.index)
            n_named = sum(not is_single(c) for c in fl)
            isskin = (sel.cls == SKIN) if level == "code" else pd.Series(sel.index == SKIN, index=sel.index)
            skin_cap = (sel[isskin].a2024.sum() if level == "code" else (skin24 if SKIN in fl else 0)) / skin24
            rows.append(dict(t=t, approach=label, eligible=len(U), flagged=len(sel), classes_touched=len(fl), named=n_named,
                single=len(fl) - n_named, flagged_spend_t_M=sel.allowed.sum() / 1e6, n_doubling=len(dbl),
                sens_dbl=100 * len(dbl & fl) / len(dbl), ppv_dbl=100 * len(dbl & fl) / len(fl) if fl else np.nan,
                sens_top=100 * len(top & fl) / len(top), ppv_top=100 * len(top & fl) / len(fl) if fl else np.nan,
                growth_cap=100 * sel.inc.sum() / pos, growth_cap_xskin=100 * sel[~isskin].inc.sum() / pos_x,
                skin24_cap=100 * skin_cap, skin_flagged=bool(SKIN in fl)))
T = pd.DataFrame(rows); T.to_csv(os.path.join(OUT, "tables/tradeoff_by_year.csv"), index=False)
S = T.groupby("approach", sort=False).agg(flagged_mean=("flagged", "mean"), flagged_min=("flagged", "min"), flagged_max=("flagged", "max"),
      classes_mean=("classes_touched", "mean"), classes_min=("classes_touched", "min"), classes_max=("classes_touched", "max"),
      single_mean=("single", "mean"), sens_dbl=("sens_dbl", "mean"), ppv_dbl=("ppv_dbl", "mean"), sens_top=("sens_top", "mean"),
      ppv_top=("ppv_top", "mean"), growth_cap=("growth_cap", "mean"), growth_cap_xskin=("growth_cap_xskin", "mean"),
      skin24_cap=("skin24_cap", "mean"), named_min=("named", "min"), named_max=("named", "max"), single_min=("single", "min"), single_max=("single", "max"))
S.to_csv(os.path.join(OUT, "tables/tradeoff_mean_2020_2023.csv"))
V["tradeoff_by_year"] = T.to_dict("records"); V["tradeoff_mean"] = S.reset_index().to_dict("records")
g = T[T.approach == "Secondary class growth screen"]
V["growth_screen_single_share_all_years_pct"] = 100 * g.single.sum() / g.classes_touched.sum()
V["skin_flagged_years"] = {a: T[(T.approach == a) & T.skin_flagged].t.tolist() for _, _, a in APPROACHES}
V["range_growth_cap_2022"] = [T[(T.t == 2022) & (T.approach != "Code-to-class escalation")].growth_cap.min(), T[(T.t == 2022) & (T.approach != "Code-to-class escalation")].growth_cap.max()]
V["escalate_growth_cap_2022"] = float(T[(T.t == 2022) & (T.approach == "Code-to-class escalation")].growth_cap.iloc[0])

# ---------------- Step 6. Code-rule look-back details (2021, 2022) -----------------------------------------
skin_codes = set(latest.index[latest.stratum == "skin"])
for t in (2021, 2022):
    d = units(t, "code"); nonlab = d[d.stratum != "lab"]
    elig = nonlab[nonlab.allowed >= 10e6]; f = rule(elig, "composite"); fl = elig[f]; un = elig[~f]
    V[f"lb{t}_eligible"] = len(elig); V[f"lb{t}_flagged"] = len(fl); V[f"lb{t}_flagged_skin"] = int((fl.stratum == "skin").sum())
    V[f"lb{t}_flag_ratio"] = fl.a2024.sum() / fl.allowed.sum(); V[f"lb{t}_unflag_ratio"] = un.a2024.sum() / un.allowed.sum()
    V[f"lb{t}_flag_pct_doubled"] = 100 * (fl.a2024 >= 2 * fl.allowed).mean(); V[f"lb{t}_unflag_pct_doubled"] = 100 * (un.a2024 >= 2 * un.allowed).mean()
    V[f"lb{t}_skin2024_captured_pct"] = 100 * fl[fl.stratum == "skin"].a2024.sum() / s24.sum()
    V[f"lb{t}_flagged_codes"] = fl.index.tolist()
    if t == 2021:
        a1 = fl.sort_values("allowed", ascending=False)
        a1 = a1.assign(growth_pct=np.where(np.isinf(a1.growth), np.nan, 100 * a1.growth))
        a1[["category", "allowed", "growth_pct", "hhi", "nat_provs", "a2024"]].to_csv(os.path.join(OUT, "tables/A1_flags_2021.csv"))
        V["A1_rows"] = [{"code": c, "category": r.category, "allowed_M": r.allowed / 1e6, "growth_pct": None if np.isnan(r.growth_pct) else r.growth_pct,
                         "hhi": r.hhi, "provs": r.nat_provs, "a2024_M": r.a2024 / 1e6} for c, r in a1.iterrows()]
    # threshold grid (81 combos)
    combos = list(itertools.product([5e6, 10e6, 25e6], [0.25, 0.5, 1.0], [1000, 1500, 2500], [50, 100, 250]))
    nskin = [int((nonlab[rule(nonlab, "composite", *c)].stratum == "skin").sum()) for c in combos]
    V[f"grid{t}_n"] = len(combos); V[f"grid{t}_any_skin"] = sum(n > 0 for n in nskin)

# ---------------- Step 7. Applied demonstration on 2024 data -----------------------------------------------
d = units(2024, "code"); d23 = units(2023, "code")
def flagset(dd, strat):
    x = dd[(dd.stratum != "lab") if strat == "nonlab" else (dd.stratum == "lab")]
    return x[rule(x, "composite")]
w = flagset(d, "nonlab").sort_values("allowed", ascending=False); wl = flagset(d, "lab")
V["demo_n"] = len(w); V["demo_allowed_B"] = w.allowed.sum() / 1e9
V["demo_n_skin"] = int((w.stratum == "skin").sum()); V["demo_skin_B"] = w[w.stratum == "skin"].allowed.sum() / 1e9
V["demo_n_other"] = int((w.stratum != "skin").sum()); V["demo_other_M"] = w[w.stratum != "skin"].allowed.sum() / 1e6
V["demo_n_first_2024"] = int((first_year.reindex(w.index) == 2024).sum())
V["demo_n_prev_zero"] = int(np.isinf(w.growth).sum())
f23 = flagset(d23, "nonlab")
V["n_flags_2023"] = len(f23); V["n_2023_reflagged_2024"] = len(set(f23.index) & set(w.index))
V["demo_lab_n"] = len(wl); V["demo_lab_B"] = wl.allowed.sum() / 1e9
V["demo_classes_touched"] = int(w.cls.nunique())
V["demo_classes_named"] = int(sum(not is_single(c) for c in w.cls.unique()))
V["demo_classes_single"] = int(sum(is_single(c) for c in w.cls.unique()))
w = w.assign(desc=latest.desc.reindex(w.index), first_year=first_year.reindex(w.index),
             growth_pct=np.where(np.isinf(w.growth), np.nan, 100 * w.growth))
w[["stratum", "desc", "first_year", "prev", "allowed", "growth_pct", "hhi", "nat_provs", "state_coverage"]].to_csv(os.path.join(OUT, "tables/A3_flags_2024.csv"))
V["A3_rows"] = [{"code": c, "stratum": r.stratum, "prev_M": r.prev / 1e6, "allowed_M": r.allowed / 1e6,
                 "growth_pct": None if np.isnan(r.growth_pct) else r.growth_pct, "hhi": None if pd.isna(r.hhi) else r.hhi,
                 "provs": r.nat_provs, "first_year": int(r.first_year)} for c, r in w.iterrows()]
V["code_history"] = {c: {int(y): round(codeP.loc[c, y] / 1e6, 3) for y in YEARS} for c in ["Q4193", "J1095", "Q4275", "Q4191", "Q4205", "Q4164"] if c in codeP.index}
V["code_meta"] = {c: {"desc": latest.desc.get(c), "category": latest.category.get(c), "cls": latest.cls.get(c),
                      "drug_ind_by_year": nat[nat.HCPCS_Cd == c].set_index("year").drug.to_dict()} for c in ["J1095", "Q4193"]}

# ---------------- Step 8. Earlier concentration analysis (CMSresults / SGIM abstract) ---------------------
y = n24.merge(cc[cc.year == 2024][["HCPCS_Cd"]], on="HCPCS_Cd", how="left")
y = nat[nat.year == 2024]
hi = y[y.allowed >= 50e6]
conc = hi[(hi.hhi >= 2500) | (hi.n_states <= 10)]
V["n_ge50M_2024"] = len(hi); V["n_concentrated_ge50M"] = len(conc)
grp = lambda c: "lab" if c in ("PLA lab (U)", "Other lab") else ("skin" if c == "Skin substitute product" else "other")
hi = hi.assign(g=hi.category.map(grp)); conc = conc.assign(g=conc.category.map(grp))
for k in ("lab", "skin", "other"):
    V[f"conc_n_{k}"] = int((conc.g == k).sum()); V[f"conc_B_{k}"] = conc[conc.g == k].allowed.sum() / 1e9
    V[f"conc_pct_of_ge50M_{k}"] = 100 * (conc.g == k).sum() / (hi.g == k).sum()
    V[f"median_hhi_ge50M_{k}"] = hi[hi.g == k].hhi.median()
pla = y[(y.category == "PLA lab (U)") & (y.allowed >= 10e6)]
V["pla_ge10M_n"] = len(pla); V["pla_ge10M_one_state_pct"] = 100 * (pla.n_states == 1).mean()
V["conc_codes"] = conc.sort_values("allowed", ascending=False).HCPCS_Cd.tolist()
z = nat[nat.HCPCS_Cd == "0242U"].set_index("year")
V["0242U_allowed_M"] = {int(k): round(v / 1e6, 1) for k, v in z.allowed.items()}

json.dump(V, open(os.path.join(OUT, "rebuilt_values.json"), "w"), indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
print("ok", len(V), "top-level values")

# ---------------- Step 9. Extras used by the abstracts -------------------------------------------------------
for t in FLAG_YEARS:
    d = units(t, "code"); lab = d[(d.stratum == "lab") & (d.allowed >= 10e6)]; fl = lab[rule(lab, "composite")]
    V[f"lab_lb{t}_flagged"] = len(fl); V[f"lab_lb{t}_flag_ratio"] = fl.a2024.sum() / fl.allowed.sum() if len(fl) else None
json.dump(V, open(os.path.join(OUT, "rebuilt_values.json"), "w"), indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
print("extras ok")


# ---------------- Step 10. Figure data ---------------------------------------------------------------------
sk = nat[nat.stratum == "skin"].copy(); sk["cohort"] = sk.HCPCS_Cd.map(first_year)
sk.groupby(["year", "cohort"]).allowed.sum().div(1e6).rename("allowed_M").reset_index().to_csv(os.path.join(OUT, "tables/fig1_skin_by_year_cohort.csv"), index=False)
rr = []
for t in FLAG_YEARS:
    d = units(t, "code"); e = d[(d.stratum != "lab") & (d.allowed >= 10e6)]; f = rule(e, "composite")
    rr.append(dict(t=t, flagged_ratio=e[f].a2024.sum() / e[f].allowed.sum(), unflagged_ratio=e[~f].a2024.sum() / e[~f].allowed.sum(),
                   n_flagged=int(f.sum()), n_skin=int((e[f].stratum == "skin").sum()), skin_cap_pct=100 * e[f & (e.stratum == "skin")].a2024.sum() / s24.sum()))
pd.DataFrame(rr).to_csv(os.path.join(OUT, "tables/figA4_ratios_by_year.csv"), index=False)
V["ratios_by_year"] = rr
json.dump(V, open(os.path.join(OUT, "rebuilt_values.json"), "w"), indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
print("fig data ok")


# ---------------- Step 11. Frozen 2024 watchlist (all approaches) for the prospective test ------------------
wl = []
for level, kind, label in APPROACHES:
    if level == "code_escalate":
        Uc = units(2024, "code"); Uc = Uc[Uc.allowed >= 10e6]
        fl_cls = set(Uc[rule(Uc, "composite")].cls)
        U = units(2024, "class"); sel = U.loc[U.index.isin(fl_cls)]
    else:
        U = units(2024, level); U = U[U.allowed >= 10e6]
        sel = U[rule(U, kind)]
    for idx, r in sel.iterrows():
        wl.append(dict(approach=label, unit=idx, stratum=r.stratum, allowed_2024=r.allowed, allowed_2023=r.prev,
                       growth_pct=(np.nan if np.isinf(r.growth) else 100 * r.growth), hhi=r.get("hhi", np.nan),
                       wmean_hhi=r.get("wmean_hhi", np.nan), nat_provs=r.nat_provs))
WL = pd.DataFrame(wl); WL.to_csv(os.path.join(OUT, "tables/watchlist_2024_all_approaches.csv"), index=False)
print(WL.groupby(["approach", WL.stratum == "lab"]).size().to_string())

