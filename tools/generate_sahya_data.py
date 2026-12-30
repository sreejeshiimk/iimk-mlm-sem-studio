"""Generate the Sahya FinServ teaching dataset (fictional company, simulated data).

Two-level design: Relationship Managers (RMs, Level 1) nested in branches (Level 2).
Outcome: Target_Achievement (% of six-month sales target achieved).
"""
import numpy as np
import pandas as pd

rng = np.random.default_rng(20261211)
J = 120

# ------------------------------------------------------------------ Level-2: branches
zones = rng.choice(["North Kerala", "Central Kerala", "South Kerala"], J, p=[.32, .36, .32])
loc = rng.choice(["Urban", "Semi-urban", "Rural"], J, p=[.35, .40, .25])
style = np.array(["Coaching"] * 58 + ["Directive"] * 62)
rng.shuffle(style)
size = np.clip(np.round(rng.normal(15.5, 4.2, J)), 8, 26).astype(int)
size = np.where(loc == "Rural", np.clip(size - 3, 8, 26), size)
size = np.where(loc == "Urban", np.clip(size + 2, 8, 26), size)
market = np.round(np.clip(rng.normal(6.0, 1.6, J) + np.select([loc == "Urban", loc == "Rural"], [1.0, -1.1], 0), 1.5, 10), 1)
branch_age = np.clip(np.round(rng.gamma(4, 3.2, J)), 1, 38).astype(int)
mgr_tenure = np.round(np.clip(rng.gamma(3, 1.4, J), 0.5, 14), 1)
bid = [f"BR{k:03d}" for k in range(1, J + 1)]
coach = (style == "Coaching").astype(float)

# branch random effects
u0 = rng.normal(0, 5.2, J)          # intercept
u1 = rng.normal(0, 1.15, J)         # slope of self-efficacy
climate_b = 2.95 + 0.95 * coach + rng.normal(0, 0.32, J)        # true coaching climate (1-5)
se_branch = 4.55 + 0.22 * coach + rng.normal(0, 0.36, J)         # branch mean self-efficacy

rows = []
k = 0
for j in range(J):
    for i in range(size[j]):
        k += 1
        gender = rng.choice(["Female", "Male"], p=[.44, .56])
        tenure_m = int(np.clip(round(rng.gamma(2.2, 18)), 2, 190))
        age = int(np.clip(round(23 + tenure_m / 12 * 0.9 + rng.normal(3.5, 3.0)), 22, 58))
        edu = rng.choice(["Graduate", "Postgraduate"], p=[.62, .38])
        training = int(np.clip(round(rng.normal(22 + 4 * coach[j], 8)), 0, 60))
        se = np.clip(se_branch[j] + 0.05 * min(tenure_m, 96) / 12 + rng.normal(0, 0.95), 1, 7)
        rows.append(dict(j=j, RM_ID=f"{bid[j]}-RM{i + 1:02d}", Branch_ID=bid[j], Gender=gender, Age=age,
                         Tenure_Months=tenure_m, Education=edu, Training_Hours=training, se=se))
d = pd.DataFrame(rows)
jj = d.j.values
grand = d.se.mean()
se_bar = d.groupby("j").se.transform("mean").values
se_w = d.se.values - se_bar

# ------------------------------------------------------------------ outcome
loc_eff = {"Urban": 3.0, "Semi-urban": 0.0, "Rural": -2.5}
y = (88.0
     + (4.2 + 2.6 * coach[jj] + u1[jj]) * se_w                       # within-branch slope, steeper with coaching
     + 6.5 * (se_bar - grand)                                          # between-branch effect (> within: positive context)
     + 5.0 * coach[jj]                                                 # coaching style
     + np.array([loc_eff[x] for x in loc[jj]])
     + 1.3 * (market[jj] - market.mean())
     + 0.10 * (d.Training_Hours.values - 24)
     + 0.035 * np.minimum(d.Tenure_Months.values, 120)
     + 0.0 * (d.Gender.values == "Female")                             # no true gender effect
     + u0[jj]
     + rng.normal(0, 10.5, len(d)))
d["Target_Achievement"] = np.round(np.clip(y, 25, 165), 1)


# ------------------------------------------------------------------ survey items
def likert(true, points, loading_sd, reverse=False):
    lo, hi = 1, points
    x = true + rng.normal(0, loading_sd, len(true))
    if reverse:
        x = lo + hi - x
    return np.clip(np.round(x), lo, hi).astype(float)


se_true = d.se.values
d["SE1"] = likert(se_true, 7, 0.75)
d["SE2"] = likert(se_true + 0.15, 7, 0.80)
d["SE3"] = likert(se_true - 0.10, 7, 0.85)
d["SE4"] = likert(se_true, 7, 0.95, reverse=True)       # reverse-worded
cc_ind = climate_b[jj] + rng.normal(0, 0.45, len(d))
d["CC1"] = likert(cc_ind, 5, 0.55)
d["CC2"] = likert(cc_ind + 0.1, 5, 0.60)
d["CC3"] = likert(cc_ind, 5, 0.65, reverse=True)        # reverse-worded
d["CC4"] = likert(cc_ind - 0.1, 5, 0.60)

# realistic item non-response
for c in ["SE1", "SE2", "SE3", "SE4", "CC1", "CC2", "CC3", "CC4"]:
    m = rng.random(len(d)) < 0.012
    d.loc[m, c] = np.nan
d.loc[rng.random(len(d)) < 0.006, "Training_Hours"] = np.nan
d.loc[rng.random(len(d)) < 0.004, "Target_Achievement"] = np.nan

# ------------------------------------------------------------------ consistency rules (deterministic, no random draws)
# graduates join at 21 or older, postgraduates at 23 or older
min_join = np.where(d.Education == "Postgraduate", 23, 21)
d["Age"] = np.maximum(d.Age.values, np.ceil(d.Tenure_Months.values / 12 + min_join)).astype(int)
# a manager cannot have led a branch for longer than the branch has existed
branch_age = np.maximum(branch_age, np.ceil(mgr_tenure)).astype(int)

rm = d[["RM_ID", "Branch_ID", "Gender", "Age", "Tenure_Months", "Education", "Training_Hours",
        "SE1", "SE2", "SE3", "SE4", "CC1", "CC2", "CC3", "CC4", "Target_Achievement"]]
for c in ["Training_Hours", "SE1", "SE2", "SE3", "SE4", "CC1", "CC2", "CC3", "CC4"]:
    rm[c] = rm[c].astype("Int64")

br = pd.DataFrame(dict(Branch_ID=bid, Zone=zones, Location=loc, Manager_Style=style, Manager_Tenure_Years=mgr_tenure,
                       Branch_Age_Years=branch_age, Market_Potential=market, RM_Headcount=size))

codebook = pd.DataFrame([
    ["RM_Survey", "RM_ID", "Relationship Manager ID (branch code + serial)", "Text", "Identifier", "1"],
    ["RM_Survey", "Branch_ID", "Branch the RM works in (links to Branch_Records)", "Text", "Group ID", "1"],
    ["RM_Survey", "Gender", "Gender of the RM", "Female / Male", "Categorical", "1"],
    ["RM_Survey", "Age", "Age in completed years", "22–43", "Continuous", "1"],
    ["RM_Survey", "Tenure_Months", "Months with Sahya FinServ", "2–190", "Continuous", "1"],
    ["RM_Survey", "Education", "Highest qualification", "Graduate / Postgraduate", "Categorical", "1"],
    ["RM_Survey", "Training_Hours", "Sales-training hours attended, Apr–Sep 2026 (HR LMS)", "0–51", "Continuous", "1"],
    ["RM_Survey", "SE1", "Self-efficacy: I can explain any of our loan products clearly to a customer", "1 Strongly disagree – 7 Strongly agree", "Item", "1"],
    ["RM_Survey", "SE2", "Self-efficacy: I am confident I can meet my monthly target", "1–7", "Item", "1"],
    ["RM_Survey", "SE3", "Self-efficacy: I can handle customer objections on interest rates", "1–7", "Item", "1"],
    ["RM_Survey", "SE4", "Self-efficacy (REVERSE-WORDED): I often doubt I can close a difficult sale", "1–7", "Item (reverse)", "1"],
    ["RM_Survey", "CC1", "Coaching climate: My branch manager gives me useful feedback after customer meetings", "1 Strongly disagree – 5 Strongly agree", "Item", "1 → aggregate to 2"],
    ["RM_Survey", "CC2", "Coaching climate: In this branch we review lost deals to learn from them", "1–5", "Item", "1 → aggregate to 2"],
    ["RM_Survey", "CC3", "Coaching climate (REVERSE-WORDED): My manager only talks to me about numbers, not how to improve", "1–5", "Item (reverse)", "1 → aggregate to 2"],
    ["RM_Survey", "CC4", "Coaching climate: My manager helps me plan how to approach key customers", "1–5", "Item", "1 → aggregate to 2"],
    ["RM_Survey", "Target_Achievement", "OUTCOME: % of six-month (Apr–Sep 2026) sales target achieved, from the sales MIS", "45.9–149.6 (100 = target met)", "Continuous outcome", "1"],
    ["Branch_Records", "Branch_ID", "Branch code (key for merging)", "BR001–BR120", "Group ID", "2"],
    ["Branch_Records", "Zone", "Operating zone", "North / Central / South Kerala", "Categorical", "2"],
    ["Branch_Records", "Location", "Branch catchment type", "Urban / Semi-urban / Rural", "Categorical", "2"],
    ["Branch_Records", "Manager_Style", "Branch manager's leadership style, from the 2025 L&D assessment centre", "Coaching / Directive", "Categorical (moderator)", "2"],
    ["Branch_Records", "Manager_Tenure_Years", "Years the current manager has led this branch", "0.5–11.8", "Continuous", "2"],
    ["Branch_Records", "Branch_Age_Years", "Years since the branch opened", "3–38", "Continuous", "2"],
    ["Branch_Records", "Market_Potential", "Market-potential index from the strategy team (households, income, credit demand)", "2.0–10.0", "Continuous", "2"],
    ["Branch_Records", "RM_Headcount", "Number of RMs in the branch", "8–26", "Continuous", "2"],
], columns=["Sheet", "Variable", "Description", "Values / range", "Type", "Level"])

out = "/home/claude/case/data"
import os
os.makedirs(out, exist_ok=True)
with pd.ExcelWriter(f"{out}/Sahya_FinServ_MLM_Data.xlsx") as xw:
    rm.to_excel(xw, sheet_name="RM_Survey", index=False)
    br.to_excel(xw, sheet_name="Branch_Records", index=False)
    codebook.to_excel(xw, sheet_name="Codebook", index=False)
rm.to_csv(f"{out}/sahya_rm_survey.csv", index=False)
br.to_csv(f"{out}/sahya_branch_records.csv", index=False)
print(rm.shape, br.shape, rm.Target_Achievement.describe().round(1).to_dict())
print(br.Manager_Style.value_counts().to_dict(), br.Location.value_counts().to_dict())
