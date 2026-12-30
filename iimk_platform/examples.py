"""The example case of the software (Konkan Fresh) and, separately, validation datasets used only by the test suite."""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .lavaan_syntax import Factor, LevelSpec, MSEMSpec, build_msem

DATA = Path(__file__).resolve().parents[1] / "sample_data"                      # the example case shown in the software (Konkan Fresh)
VALIDATION = Path(__file__).resolve().parents[1] / "tests" / "fixtures" / "validation"   # datasets used only by the test suite


def sahya_msem_data() -> pd.DataFrame:
    """Sahya FinServ RM survey merged with branch records; reverse-coded items; target rescaled to tens of points."""
    rm = pd.read_csv(VALIDATION / "sahya_rm_survey.csv")
    br = pd.read_csv(VALIDATION / "sahya_branch_records.csv")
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
KERALA_FILE = VALIDATION / "kerala_schools_students.csv"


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


# ------------------------------------------------------------------ Konkan Fresh (two-level moderated mediation; fictional, simulated)
KONKAN_ASSOC = DATA / "konkan_associates.csv"
KONKAN_STORES = DATA / "konkan_stores.csv"
KONKAN_ITEMS = {"SC": ["SC1", "SC2", "SC3", "SC4"], "PS": ["PS1", "PS2", "PS3r", "PS4"], "COB": ["COB1", "COB2", "COB3", "COB4"]}


def konkan_raw() -> tuple[pd.DataFrame, pd.DataFrame]:
    return pd.read_csv(KONKAN_ASSOC), pd.read_csv(KONKAN_STORES)


def konkan_msem_data() -> pd.DataFrame:
    """Associates merged with store records; PS3 reverse-coded; leadership and workload centred over stores; product term."""
    a, s = konkan_raw()
    s = s.copy()
    s["SL_c"] = s["Service_Leadership"] - s["Service_Leadership"].mean()
    s["WL_c"] = s["Workload_Pressure"] - s["Workload_Pressure"].mean()
    s["SLxWL"] = s["SL_c"] * s["WL_c"]
    d = a.merge(s, on="Store_ID", how="left")
    d["PS3r"] = 8 - d["PS3"]
    return d


def konkan_wl_sd() -> float:
    return float(konkan_raw()[1]["Workload_Pressure"].std())


def konkan_msem_spec(sd: float | None = None) -> MSEMSpec:
    sd = konkan_wl_sd() if sd is None else sd
    I = KONKAN_ITEMS
    within = LevelSpec(factors=[Factor("SCw", I["SC"]), Factor("PSw", I["PS"]), Factor("COBw", I["COB"])],
                       regressions=[("COBw", ["SCw", "PSw"])], covariances=[("SCw", "PSw")])
    between = LevelSpec(factors=[Factor("SCb", I["SC"]), Factor("PSb", I["PS"]), Factor("COBb", I["COB"])],
                        regressions=[("SCb", ["SL_c", "WL_c", "SLxWL"]), ("PSb", ["SL_c", "WL_c", "SLxWL"]), ("COBb", ["SCb", "PSb", "SL_c"])],
                        covariances=[("SCb", "PSb")], zero_residuals=I["SC"] + I["PS"] + I["COB"])
    return MSEMSpec(within=within, between=between,
                    indirect=[("2", "SL_c", "SCb", "COBb"), ("2", "SL_c", "PSb", "COBb")],
                    equal_loadings=[("SCw", "SCb"), ("PSw", "PSb"), ("COBw", "COBb")],
                    moderated=[("2", "SL_c", "SLxWL", "SCb", "COBb", [-sd, sd]), ("2", "SL_c", "SLxWL", "PSb", "COBb", [-sd, sd])])


def konkan_msem_model() -> str:
    return build_msem(konkan_msem_spec())


KONKAN_HYPOTHESES = [
    {"code": "H1", "text": "Store service leadership is positively related to store service climate.", "param": "~|2|SCb|SL_c", "dir": "+"},
    {"code": "H2", "text": "Store service leadership is positively related to store psychological safety.", "param": "~|2|PSb|SL_c", "dir": "+"},
    {"code": "H3", "text": "Service climate mediates the relationship between service leadership and store customer-oriented behaviour.", "param": ":=|indirect_b1", "dir": "+"},
    {"code": "H4", "text": "Psychological safety mediates the relationship between service leadership and store customer-oriented behaviour.", "param": ":=|indirect_b2", "dir": "+"},
    {"code": "H5a", "text": "Workload pressure weakens the relationship between service leadership and service climate.", "param": "~|2|SCb|SLxWL", "dir": "-"},
    {"code": "H5b", "text": "Workload pressure weakens the relationship between service leadership and psychological safety.", "param": "~|2|PSb|SLxWL", "dir": "-"},
    {"code": "H6a", "text": "The indirect effect through service climate is weaker in stores with higher workload pressure (moderated mediation).", "param": ":=|index_modmed_b1", "dir": "-"},
    {"code": "H6b", "text": "The indirect effect through psychological safety is weaker in stores with higher workload pressure (moderated mediation).", "param": ":=|index_modmed_b2", "dir": "-"},
]


# Advanced page (OpenMx): extensions of the Konkan Fresh case with scale means
def konkan_advanced_data() -> pd.DataFrame:
    """Analysis-ready Konkan data plus scale means and their within-store (store-mean centred) parts."""
    d = konkan_msem_data()
    for k, its in KONKAN_ITEMS.items():
        d[f"{k}_m"] = d[its].mean(axis=1, skipna=False)
        d[f"{k}_cwc"] = d[f"{k}_m"] - d.groupby("Store_ID")[f"{k}_m"].transform("mean")
    return d


def konkan_spec_observed():
    """Random slope of psychological safety on customer-oriented behaviour across stores; workload as cross-level moderator."""
    from .omx_spec import OmxSpec
    return OmxSpec(cluster2="Store_ID", regressions=[{"y": "COB_m", "x": ["PS_cwc", "SC_cwc"]}],
                   random_intercepts=[{"var": "COB_m", "levels": ["2"]}], random_slopes=[{"y": "COB_m", "x": "PS_cwc", "levels": ["2"]}],
                   level2_predictors=[{"target": "ri:COB_m", "x": ["SL_c", "WL_c"]}, {"target": "rs:COB_m:PS_cwc", "x": ["WL_c"]}])


def konkan_spec_latent():
    """Customer-oriented behaviour as a latent factor (4 items) with a store-level random intercept predicted by leadership and workload."""
    from .omx_spec import OmxSpec
    return OmxSpec(cluster2="Store_ID", factors=[{"name": "COB", "items": ["COB1", "COB2", "COB3", "COB4"]}],
                   regressions=[{"y": "COB", "x": ["PS_cwc", "SC_cwc"]}], random_intercepts=[{"var": "COB", "levels": ["2"]}],
                   level2_predictors=[{"target": "ri:COB", "x": ["SL_c", "WL_c"]}])
