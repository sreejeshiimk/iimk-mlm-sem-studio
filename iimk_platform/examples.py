"""Ready-made teaching examples (data preparation + model specification), used by the app and the tests."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .lavaan_syntax import Factor, LevelSpec, MSEMSpec, build_msem

DATA = Path(__file__).resolve().parents[1] / "sample_data"


def sahya_msem_data() -> pd.DataFrame:
    """Sahya FinServ RM survey merged with branch records; reverse-coded items; target rescaled to tens of points."""
    rm = pd.read_csv(DATA / "sahya_rm_survey.csv")
    br = pd.read_csv(DATA / "sahya_branch_records.csv")
    d = rm.merge(br, on="Branch_ID", how="left", validate="many_to_one")
    d["SE4r"] = 8 - d["SE4"]
    d["CC3r"] = 6 - d["CC3"]
    d["Coaching"] = (d["Manager_Style"] == "Coaching").astype(int)
    d["Target"] = d["Target_Achievement"] / 10
    return d


SE = ["SE1", "SE2", "SE3", "SE4r"]
CC = ["CC1", "CC2", "CC3r", "CC4"]


def sahya_msem_spec() -> MSEMSpec:
    return MSEMSpec(
        within=LevelSpec(factors=[Factor("SEw", SE), Factor("CCw", CC)], regressions=[("Target", ["SEw"])], covariances=[("SEw", "CCw")]),
        between=LevelSpec(factors=[Factor("SEb", SE), Factor("CCb", CC)], regressions=[("Target", ["SEb", "CCb"]), ("CCb", ["Coaching"])],
                          zero_residuals=SE + CC),
        contextual=[("Target", "SEw", "Target", "SEb")],
        indirect=[("2", "Coaching", "CCb", "Target")],
        equal_loadings=[("SEw", "SEb"), ("CCw", "CCb")],
    )


def sahya_msem_model() -> str:
    return build_msem(sahya_msem_spec())


# ------------------------------------------------------------------ Kerala Schools Learning Study (three levels; fictional, simulated)
KERALA_FILE = DATA / "kerala_schools_students.csv"


def kerala_raw() -> pd.DataFrame:
    return pd.read_csv(KERALA_FILE)


def kerala_schools_data() -> pd.DataFrame:
    """Students in classrooms in schools, with centred predictors for the teaching models."""
    d = kerala_raw()
    d["Hours_cwc"] = d["Study_Hours"] - d.groupby("Class_ID")["Study_Hours"].transform("mean")
    cl = d.drop_duplicates("Class_ID"); sc = d.drop_duplicates("School_ID")
    d["Support_c"] = d["Teacher_Support"] - cl["Teacher_Support"].mean()
    d["Resources_c"] = d["School_Resources"] - sc["School_Resources"].mean()
    return d


def kerala_spec_observed():
    """Three levels; random slope of study hours across classrooms, moderated by teacher support (cross-level)."""
    from .omx_spec import OmxSpec
    return OmxSpec(cluster2="Class_ID", cluster3="School_ID",
                   regressions=[{"y": "Achievement", "x": ["Hours_cwc", "SES"]}],
                   random_intercepts=[{"var": "Achievement", "levels": ["2", "3"]}],
                   random_slopes=[{"y": "Achievement", "x": "Hours_cwc", "levels": ["2"]}],
                   level2_predictors=[{"target": "ri:Achievement", "x": ["Support_c"]}, {"target": "rs:Achievement:Hours_cwc", "x": ["Support_c"]}],
                   level3_predictors=[{"target": "ri:Achievement", "x": ["Resources_c"]}])


def kerala_spec_latent():
    """Three-level SEM: engagement factor (4 items) with random intercepts at Levels 2 and 3, predicted by teacher support."""
    from .omx_spec import OmxSpec
    return OmxSpec(cluster2="Class_ID", cluster3="School_ID",
                   factors=[{"name": "ENG", "items": ["ENG1", "ENG2", "ENG3", "ENG4"]}],
                   regressions=[{"y": "Achievement", "x": ["ENG", "Hours_cwc", "SES"]}],
                   random_intercepts=[{"var": "Achievement", "levels": ["2", "3"]}, {"var": "ENG", "levels": ["2", "3"]}],
                   level2_predictors=[{"target": "ri:Achievement", "x": ["Support_c"]}, {"target": "ri:ENG", "x": ["Support_c"]}],
                   level3_predictors=[{"target": "ri:Achievement", "x": ["Resources_c"]}])
