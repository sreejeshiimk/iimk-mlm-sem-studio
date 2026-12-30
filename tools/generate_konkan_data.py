"""Simulate the Konkan Fresh case data (fictional supermarket chain): frontline associates (Level 1) in stores (Level 2).

    python tools/generate_konkan_data.py

Writes sample_data/konkan_associates.csv (Level 1), sample_data/konkan_stores.csv (Level 2),
sample_data/Konkan_Fresh_MSEM_Data.xlsx (both sheets + codebook) and sample_data/konkan_truth.json.
All people, stores and numbers are simulated. The generating model is documented below and in the teaching note.

Level 2 (store j):
  SL  service leadership of the store manager, rated by the regional manager (1–7 composite; independent source)
  WL  workload pressure = customers served per staff hour (POS and rota records)
  Service climate (between) SC_b = 0.40·SLc − 0.030·WLc − 0.035·SLc·WLc + u1      Var(u1) = 0.10
  Psychological safety      PS_b = 0.30·SLc − 0.020·WLc − 0.030·SLc·WLc + u2      Var(u2) = 0.12, Cov(u1,u2) = 0.03
  Customer orientation      COB_b = 0.55·SC_b + 0.40·PS_b + 0.05·SLc + u3         Var(u3) = 0.06
Level 1 (associate i in store j):
  SC_w, PS_w ~ N(0, [[0.90, 0.30], [0.30, 1.00]]);  COB_w = 0.25·SC_w + 0.30·PS_w + e,  Var(e) = 0.55
Items (7-point, rounded): SC1–SC4, PS1–PS4 (PS3 negatively worded in the raw file), COB1–COB4 (rated by the shift supervisor).
Two item pairs share error variance (PS2–PS4: 0.15; COB1–COB2: 0.12), a realistic source of misfit for the CFA diagnostics.
"""
import json
import pathlib

import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "sample_data"
rng = np.random.default_rng(20261230)

T = dict(a1=0.40, a1_w=-0.030, a1_int=-0.035, a2=0.30, a2_w=-0.020, a2_int=-0.030, b1=0.55, b2=0.40, c=0.05,
         var_u1=0.10, var_u2=0.12, cov_u12=0.03, var_u3=0.06,
         var_scw=0.90, var_psw=1.00, cov_w=0.30, b1_w=0.25, b2_w=0.30, var_e=0.55,
         lam_sc=[1.0, 0.90, 1.05, 0.85], lam_ps=[1.0, 0.95, 0.90, 1.00], lam_cob=[1.0, 1.10, 0.90, 0.95],
         res_sc=[0.45, 0.55, 0.40, 0.60], res_ps=[0.50, 0.45, 0.65, 0.50], res_cob=[0.40, 0.35, 0.50, 0.45],
         mu_sc=[4.9, 5.0, 4.7, 5.1], mu_ps=[4.6, 4.8, 4.4, 4.7], mu_cob=[5.2, 5.0, 5.3, 5.1], cov_ps24=0.15, cov_cob12=0.12)

REGIONS = {"Konkan Coast": ["Ratnagiri", "Malvan", "Sawantwadi", "Alibag"], "Goa": ["Panaji", "Margao", "Mapusa", "Vasco"],
           "Coastal Karnataka": ["Mangaluru", "Udupi", "Karwar", "Kundapura"], "North Kerala": ["Kasaragod", "Kannur", "Kozhikode", "Thalassery"]}
FORMATS = [("Express", 0.35, 8), ("Super", 0.45, 15), ("Hyper", 0.20, 26)]

stores = []
J = 150
for j in range(J):
    region = rng.choice(list(REGIONS))
    town = rng.choice(REGIONS[region])
    fmt = rng.choice([f[0] for f in FORMATS], p=[f[1] for f in FORMATS])
    base_staff = dict((f[0], f[2]) for f in FORMATS)[fmt]
    sl = float(np.clip(np.round(rng.normal(4.9, 0.8), 1), 1.8, 7.0))
    wl = float(np.clip(np.round(rng.normal(18.0, 4.0) + (2.5 if fmt == "Express" else 0) - 0.6 * (sl - 4.9), 1), 7, 34))
    stores.append(dict(Store_ID=f"KF{j + 1:03d}", Region=region, Town=town, Format=fmt,
                       Store_Age_Years=int(np.clip(rng.gamma(2.2, 3.0), 1, 24)), Sales_Area_sqft=int(base_staff * rng.uniform(300, 420) // 10 * 10),
                       Manager_Tenure_Years=float(np.round(np.clip(rng.gamma(2.5, 1.6), 0.3, 18), 1)),
                       Service_Leadership=sl, Workload_Pressure=wl, Mystery_Shopper_Score=None))
S = pd.DataFrame(stores)
slc = S.Service_Leadership - S.Service_Leadership.mean(); wlc = S.Workload_Pressure - S.Workload_Pressure.mean()
cov_u = np.array([[T["var_u1"], T["cov_u12"]], [T["cov_u12"], T["var_u2"]]])
u = rng.multivariate_normal([0, 0], cov_u, J)
S["_scb"] = T["a1"] * slc + T["a1_w"] * wlc + T["a1_int"] * slc * wlc + u[:, 0]
S["_psb"] = T["a2"] * slc + T["a2_w"] * wlc + T["a2_int"] * slc * wlc + u[:, 1]
S["_cobb"] = T["b1"] * S._scb + T["b2"] * S._psb + T["c"] * slc + rng.normal(0, np.sqrt(T["var_u3"]), J)
# an external store-level outcome for discussion (not in the core model): mystery-shopper score, 0–100
S["Mystery_Shopper_Score"] = np.round(np.clip(72 + 9 * S._cobb + rng.normal(0, 5, J), 35, 99), 1)

rows = []
ROLES = [("Cashier", 0.40), ("Floor associate", 0.35), ("Fresh counter", 0.25)]
for j, s in S.iterrows():
    n = int(np.clip(rng.normal(dict((f[0], f[2]) for f in FORMATS)[s.Format] + 4, 3.5), 9, 34))
    W = rng.multivariate_normal([0, 0], [[T["var_scw"], T["cov_w"]], [T["cov_w"], T["var_psw"]]], n)
    cobw = T["b1_w"] * W[:, 0] + T["b2_w"] * W[:, 1] + rng.normal(0, np.sqrt(T["var_e"]), n)
    for i in range(n):
        sc, ps, cob = s._scb + W[i, 0], s._psb + W[i, 1], s._cobb + cobw[i]
        r = dict(Associate_ID=f"{s.Store_ID}-{i + 1:02d}", Store_ID=s.Store_ID,
                 Gender=rng.choice(["Female", "Male"], p=[0.56, 0.44]), Age=int(np.clip(rng.normal(27, 5.5), 18, 55)),
                 Tenure_Months=int(np.clip(rng.gamma(1.6, 14), 1, 180)), Role=rng.choice([x[0] for x in ROLES], p=[x[1] for x in ROLES]),
                 Shift=rng.choice(["Morning", "Evening", "Rotating"], p=[0.38, 0.32, 0.30]))
        # item errors; two pairs of similarly worded items share some error variance (realistic misfit)
        e_ps = rng.multivariate_normal(np.zeros(4), np.diag(T["res_ps"]) + T["cov_ps24"] * (np.eye(4)[[1]].T @ np.eye(4)[[3]] + np.eye(4)[[3]].T @ np.eye(4)[[1]]))
        e_cob = rng.multivariate_normal(np.zeros(4), np.diag(T["res_cob"]) + T["cov_cob12"] * (np.eye(4)[[0]].T @ np.eye(4)[[1]] + np.eye(4)[[1]].T @ np.eye(4)[[0]]))
        for k in range(4):
            r[f"SC{k + 1}"] = T["mu_sc"][k] + T["lam_sc"][k] * sc + rng.normal(0, np.sqrt(T["res_sc"][k]))
            r[f"PS{k + 1}"] = T["mu_ps"][k] + T["lam_ps"][k] * ps + e_ps[k]
            r[f"COB{k + 1}"] = T["mu_cob"][k] + T["lam_cob"][k] * cob + e_cob[k]
        rows.append(r)
A = pd.DataFrame(rows)
items = [f"{p}{k}" for p in ("SC", "PS", "COB") for k in range(1, 5)]
A = A[[c for c in A.columns if c not in items] + items]
for c in items:
    A[c] = np.clip(np.round(A[c]), 1, 7).astype(int)
A["PS3"] = 8 - A["PS3"]                  # negatively worded item, as answered
for c in items:                           # item non-response (about 0.4 % per item)
    A[c] = A[c].astype("Int64")
    A.loc[rng.random(len(A)) < 0.004, c] = pd.NA
S_out = S.drop(columns=[c for c in S if c.startswith("_")])
A.to_csv(OUT / "konkan_associates.csv", index=False)
S_out.to_csv(OUT / "konkan_stores.csv", index=False)
book = [
    ("Associate_ID", "Associates", "Level 1", "Associate identifier", "text"),
    ("Store_ID", "Both", "Level 2 key", "Store identifier (links the two files)", "text"),
    ("Gender", "Associates", "Level 1", "Female / Male", "category"), ("Age", "Associates", "Level 1", "Age in years", "18–55"),
    ("Tenure_Months", "Associates", "Level 1", "Months with Konkan Fresh", "1–180"),
    ("Role", "Associates", "Level 1", "Cashier / Floor associate / Fresh counter", "category"), ("Shift", "Associates", "Level 1", "Morning / Evening / Rotating", "category"),
    ("SC1", "Associates", "Level 1", "Service climate: In my store, we are recognised for delivering superior service", "1–7"),
    ("SC2", "Associates", "Level 1", "Service climate: My store has the tools and support needed to serve customers well", "1–7"),
    ("SC3", "Associates", "Level 1", "Service climate: Service quality is discussed in every team briefing", "1–7"),
    ("SC4", "Associates", "Level 1", "Service climate: Customer complaints are resolved quickly in my store", "1–7"),
    ("PS1", "Associates", "Level 1", "Psychological safety: In my team it is safe to take a risk with a customer request", "1–7"),
    ("PS2", "Associates", "Level 1", "Psychological safety: Members of my team are able to bring up problems and tough issues", "1–7"),
    ("PS3", "Associates", "Level 1", "Psychological safety (negatively worded): If you make a mistake in this team, it is often held against you", "1–7 (reverse before use)"),
    ("PS4", "Associates", "Level 1", "Psychological safety: It is easy to ask other members of this team for help", "1–7"),
    ("COB1", "Associates", "Level 1", "Customer-oriented behaviour (supervisor-rated): tries to find out what a customer needs", "1–7"),
    ("COB2", "Associates", "Level 1", "Customer-oriented behaviour (supervisor-rated): recommends products that match the customer's need", "1–7"),
    ("COB3", "Associates", "Level 1", "Customer-oriented behaviour (supervisor-rated): stays courteous with demanding customers", "1–7"),
    ("COB4", "Associates", "Level 1", "Customer-oriented behaviour (supervisor-rated): follows up so that the customer's problem is solved", "1–7"),
    ("Region", "Stores", "Level 2", "Konkan Coast / Goa / Coastal Karnataka / North Kerala", "category"), ("Town", "Stores", "Level 2", "Town", "text"),
    ("Format", "Stores", "Level 2", "Express / Super / Hyper", "category"), ("Store_Age_Years", "Stores", "Level 2", "Years since opening", "1–24"),
    ("Sales_Area_sqft", "Stores", "Level 2", "Sales area in square feet", "number"), ("Manager_Tenure_Years", "Stores", "Level 2", "Store manager's years in the role", "0.3–18"),
    ("Service_Leadership", "Stores", "Level 2", "Store manager's service leadership, rated by the regional manager (mean of 6 items)", "1–7"),
    ("Workload_Pressure", "Stores", "Level 2", "Customers served per staff hour, average of the quarter (POS and rota data)", "7–34"),
    ("Mystery_Shopper_Score", "Stores", "Level 2", "Mystery-shopper service score, following quarter (for discussion)", "0–100"),
]
codebook = pd.DataFrame(book, columns=["Variable", "File", "Level", "Description", "Range"])
codebook.to_csv(OUT / "konkan_codebook.csv", index=False)
with pd.ExcelWriter(OUT / "Konkan_Fresh_MSEM_Data.xlsx") as xw:
    A.to_excel(xw, sheet_name="Associates", index=False); S_out.to_excel(xw, sheet_name="Stores", index=False); codebook.to_excel(xw, sheet_name="Codebook", index=False)
truth = dict(T, n_associates=int(len(A)), n_stores=J, sl_mean=float(S.Service_Leadership.mean()), sl_sd=float(S.Service_Leadership.std()),
             wl_mean=float(S.Workload_Pressure.mean()), wl_sd=float(S.Workload_Pressure.std()),
             note="Population values of the generating model. Items are rounded to 1–7, which attenuates loadings slightly; estimates also vary by sampling.")
(OUT / "konkan_truth.json").write_text(json.dumps(truth, indent=1))
print(f"{len(A)} associates in {J} stores (mean {len(A) / J:.1f}); SL mean {S.Service_Leadership.mean():.2f} SD {S.Service_Leadership.std():.2f}; "
      f"WL mean {S.Workload_Pressure.mean():.2f} SD {S.Workload_Pressure.std():.2f}; complete cases {A[items].dropna().shape[0]}")
