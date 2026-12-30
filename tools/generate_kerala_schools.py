"""Simulate the 'Kerala Schools Learning Study' — a fictional three-level teaching dataset (students in classrooms in schools).

    python tools/generate_kerala_schools.py

Writes sample_data/kerala_schools_students.csv (Level 1, with Level-2 and Level-3 variables merged),
sample_data/kerala_schools_codebook.csv and sample_data/kerala_schools_truth.json (the generating values, for teaching notes
and the recovery test). The data are simulated; the schools, classrooms and students are fictional.

Generating model (all effects on the scale of the variables in the file):
  Engagement (latent, measured by ENG1–ENG4 on 1–7 scales):
      ENG_ijk = 0.30·TeacherSupport_c(jk) + u_eng(jk) + v_eng(k) + e_eng(ijk)
  Achievement (0–100):
      Ach_ijk = 52 + (0.80 + 0.25·TeacherSupport_c(jk) + s(jk))·HoursCWC_ijk + 2.5·ENG_ijk + 1.5·SES_ijk
                + 1.2·SchoolResources_c(k) + u_ach(jk) + v_ach(k) + e_ach(ijk)
  with Var(u_ach) = 9, Var(v_ach) = 16, Var(s) = 0.04, Cov(u_ach, s) = 0.15, Var(e_ach) = 36,
  Var(u_eng) = 0.15, Var(v_eng) = 0.10, Var(e_eng) = 0.60.
"""
import json
import pathlib

import numpy as np
import pandas as pd

ROOT = pathlib.Path(__file__).resolve().parents[1]
OUT = ROOT / "tests" / "fixtures" / "validation"
rng = np.random.default_rng(20261230)

DISTRICTS = ["Kozhikode", "Malappuram", "Kannur", "Thrissur", "Ernakulam", "Kottayam", "Palakkad", "Wayanad",
             "Kollam", "Thiruvananthapuram", "Alappuzha", "Kasaragod", "Pathanamthitta", "Idukki"]
TRUE = dict(b0=52.0, b_hours=0.80, g_hours_support=0.25, b_eng=2.5, b_ses=1.5, g_ach_resources=1.2, g_eng_support=0.30,
            var_u_ach=9.0, var_v_ach=16.0, var_s=0.04, cov_u_s=0.15, var_e_ach=36.0,
            var_u_eng=0.15, var_v_eng=0.10, var_e_eng=0.60,
            loadings=[1.0, 0.9, 1.1, 0.8], item_resid=[0.45, 0.55, 0.40, 0.60], item_means=[4.2, 4.6, 4.0, 4.4])

schools, classes, students = [], [], []
n_school = 64
for k in range(n_school):
    sid = f"SCH{k + 1:03d}"
    stype = rng.choice(["Government", "Aided", "Private"], p=[0.45, 0.35, 0.20])
    loc = rng.choice(["Urban", "Semi-urban", "Rural"], p=[0.3, 0.35, 0.35])
    res = float(np.clip(np.round(rng.normal(5.5 + (0.8 if stype == "Private" else 0) + (0.5 if loc == "Urban" else 0), 1.5), 1), 1, 10))
    schools.append(dict(School_ID=sid, District=rng.choice(DISTRICTS), School_Type=stype, Location=loc, School_Resources=res,
                        v_ach=rng.normal(0, np.sqrt(TRUE["var_v_ach"])), v_eng=rng.normal(0, np.sqrt(TRUE["var_v_eng"]))))
    for j in range(int(rng.integers(3, 7))):
        cid = f"{sid}-C{j + 1}"
        support = float(np.clip(np.round(rng.normal(4.8, 0.9), 1), 1, 7))
        cov = np.array([[TRUE["var_u_ach"], TRUE["cov_u_s"]], [TRUE["cov_u_s"], TRUE["var_s"]]])
        u_ach, s = rng.multivariate_normal([0, 0], cov)
        classes.append(dict(Class_ID=cid, School_ID=sid, Grade=int(rng.choice([8, 9, 10])), Teacher_Support=support,
                            Teacher_Experience=int(np.clip(rng.gamma(3, 3.5), 1, 34)), u_ach=u_ach, s=s,
                            u_eng=rng.normal(0, np.sqrt(TRUE["var_u_eng"])), hours_mean=rng.normal(9.5, 1.8)))
        for i in range(int(rng.integers(16, 33))):
            students.append(dict(Student_ID=f"{cid}-S{i + 1:02d}", Class_ID=cid, School_ID=sid))

S = pd.DataFrame(schools); Cl = pd.DataFrame(classes); St = pd.DataFrame(students)
d = St.merge(Cl, on=["Class_ID", "School_ID"]).merge(S, on="School_ID")
n = len(d)
sup_c = d.Teacher_Support - Cl.Teacher_Support.mean()          # grand-mean centred at Level 2 (truth uses the class-level mean)
res_c = d.School_Resources - S.School_Resources.mean()
d["Gender"] = rng.choice(["Girl", "Boy"], n)
d["SES"] = np.round(rng.normal(0, 1, n) + 0.25 * res_c / 1.5, 2)
hours = np.clip(d.hours_mean + rng.normal(0, 2.6, n), 0.5, 24)
d["Study_Hours"] = np.round(hours, 1)
hours_cwc = d.Study_Hours - d.groupby("Class_ID").Study_Hours.transform("mean")
eng = TRUE["g_eng_support"] * sup_c + d.u_eng + d.v_eng + rng.normal(0, np.sqrt(TRUE["var_e_eng"]), n)
for m, (lam, rv, mu) in enumerate(zip(TRUE["loadings"], TRUE["item_resid"], TRUE["item_means"]), 1):
    d[f"ENG{m}"] = np.clip(np.round(mu + lam * eng + rng.normal(0, np.sqrt(rv), n)), 1, 7).astype(int)
ach = (TRUE["b0"] + (TRUE["b_hours"] + TRUE["g_hours_support"] * sup_c + d.s) * hours_cwc + TRUE["b_eng"] * eng + TRUE["b_ses"] * d.SES
       + TRUE["g_ach_resources"] * res_c + d.u_ach + d.v_ach + rng.normal(0, np.sqrt(TRUE["var_e_ach"]), n))
d["Achievement"] = np.round(np.clip(ach, 0, 100), 1)
# realistic missingness (about 2%) on a few student variables
for col in ["ENG2", "Study_Hours", "SES"]:
    d.loc[rng.random(n) < 0.02, col] = np.nan
cols = ["Student_ID", "Class_ID", "School_ID", "Gender", "SES", "Study_Hours", "ENG1", "ENG2", "ENG3", "ENG4", "Achievement",
        "Grade", "Teacher_Support", "Teacher_Experience", "District", "School_Type", "Location", "School_Resources"]
d[cols].to_csv(OUT / "kerala_schools_students.csv", index=False)
book = [
    ("Student_ID", "Level 1", "Student identifier", "text"), ("Class_ID", "Level 2 ID", "Classroom identifier (nested in school)", "text"),
    ("School_ID", "Level 3 ID", "School identifier", "text"), ("Gender", "Level 1", "Girl / Boy", "category"),
    ("SES", "Level 1", "Family socio-economic status index (standardised)", "about −3 to 3"),
    ("Study_Hours", "Level 1", "Self-reported hours of study per week outside school", "0.5–24"),
    ("ENG1", "Level 1", "I pay attention in class (engagement)", "1–7"), ("ENG2", "Level 1", "I take part in class discussions", "1–7"),
    ("ENG3", "Level 1", "I keep trying when the work is difficult", "1–7"), ("ENG4", "Level 1", "I look forward to this subject", "1–7"),
    ("Achievement", "Level 1", "End-of-year mathematics score", "0–100"), ("Grade", "Level 2", "Class grade", "8, 9, 10"),
    ("Teacher_Support", "Level 2", "Teacher support for learning, rated by the school's academic coordinator", "1–7"),
    ("Teacher_Experience", "Level 2", "Teacher's years of experience", "1–34"),
    ("District", "Level 3", "District (fictional assignment)", "text"), ("School_Type", "Level 3", "Government / Aided / Private", "category"),
    ("Location", "Level 3", "Urban / Semi-urban / Rural", "category"), ("School_Resources", "Level 3", "School resources index", "1–10"),
]
pd.DataFrame(book, columns=["Variable", "Level", "Description", "Range"]).to_csv(OUT / "kerala_schools_codebook.csv", index=False)
truth = dict(TRUE, n_students=int(n), n_classes=int(len(Cl)), n_schools=int(len(S)),
             teacher_support_mean=float(Cl.Teacher_Support.mean()), school_resources_mean=float(S.School_Resources.mean()),
             note="Engagement items are rounded to 1–7, which attenuates loadings and the engagement effect slightly; random effects are draws, so sample values differ from population values.")
(OUT / "kerala_schools_truth.json").write_text(json.dumps(truth, indent=1))
print(f"{n} students, {len(Cl)} classrooms, {len(S)} schools; achievement mean {d.Achievement.mean():.1f} (SD {d.Achievement.std():.1f})")
