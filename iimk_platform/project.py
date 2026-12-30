"""Per-session project: immutable original data, versioned derived datasets, change log, verified results, provenance."""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import platform
import uuid
from dataclasses import dataclass, field
from typing import Any

import numpy as np
import pandas as pd

APP_VERSION = "2.3.0"


def fingerprint_df(df: pd.DataFrame) -> str:
    """SHA-256 of a canonical CSV rendering of the data (column order and values)."""
    b = df.to_csv(index=False, na_rep="NA", float_format="%.12g").encode()
    return hashlib.sha256(b).hexdigest()


def fingerprint_obj(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def software_versions(r_caps: dict | None = None) -> dict:
    import scipy
    import statsmodels

    import mlm_engine
    v = {"platform": APP_VERSION, "mlm_engine": mlm_engine.__version__, "python": platform.python_version(),
         "pandas": pd.__version__, "numpy": np.__version__, "statsmodels": statsmodels.__version__, "scipy": scipy.__version__}
    if r_caps and r_caps.get("status") == "ok":
        v["R"] = r_caps.get("R")
        v.update({f"R:{k}": val for k, val in r_caps.get("packages", {}).items() if val})
    return v


def now() -> str:
    return dt.datetime.now().astimezone().isoformat(timespec="seconds")


@dataclass
class DataVersion:
    id: int
    label: str
    df: pd.DataFrame
    fingerprint: str
    created: str
    parent: int | None


@dataclass
class ResultRecord:
    id: str
    kind: str                 # "hlm" | "hlm_inference" | "glmm" | "cfa" | "msem"
    title: str
    created: str
    data_version: int
    data_fingerprint: str
    spec: dict
    spec_fingerprint: str
    engine: str
    output: dict              # verified numerical output (from the statistical engine only)
    warnings: list[str] = field(default_factory=list)
    interpretation_ai: str | None = None   # optional, user-reviewed, labelled AI-assisted
    notes: str = ""
    hypotheses: list = field(default_factory=list)   # [{code, text, param, dir}] linked to estimates; evaluated, never edited

    def provenance(self, versions: dict) -> dict:
        return {"result_id": self.id, "analysis": self.kind, "created": self.created, "engine": self.engine,
                "data_version": self.data_version, "data_sha256": self.data_fingerprint, "spec_sha256": self.spec_fingerprint,
                "software": versions}


class Project:
    def __init__(self, name: str = "Untitled project"):
        self.id = uuid.uuid4().hex[:12]
        self.name = name
        self.created = now()
        self.versions: list[DataVersion] = []
        self.log: list[dict] = []
        self.results: dict[str, ResultRecord] = {}
        self.cluster: str | None = None
        self.source_names: list[str] = []

    # ---------------------------------------------------------------- data
    @property
    def original(self) -> pd.DataFrame | None:
        return self.versions[0].df if self.versions else None

    @property
    def current(self) -> DataVersion | None:
        return self.versions[-1] if self.versions else None

    @property
    def data(self) -> pd.DataFrame | None:
        return self.current.df if self.current else None

    def set_original(self, df: pd.DataFrame, label: str):
        df = df.copy()
        self.versions = [DataVersion(0, label, df, fingerprint_df(df), now(), None)]
        self.log = [{"version": 0, "time": now(), "action": "import", "detail": label, "rows": len(df), "columns": df.shape[1]}]
        self.results = {}

    def derive(self, df: pd.DataFrame, action: str, detail: str, formula: str = ""):
        """Add a new dataset version; the original and earlier versions are never modified."""
        cur = self.current
        v = DataVersion(len(self.versions), f"v{len(self.versions)}: {action}", df.copy(), fingerprint_df(df), now(), cur.id if cur else None)
        self.versions.append(v)
        self.log.append({"version": v.id, "time": v.created, "action": action, "detail": detail, "formula": formula,
                         "rows": len(df), "columns": df.shape[1]})
        return v

    def revert_to(self, vid: int):
        keep = [v for v in self.versions if v.id <= vid]
        self.versions = keep
        self.log.append({"version": vid, "time": now(), "action": "revert", "detail": f"returned to version {vid}"})

    # ---------------------------------------------------------------- results
    def add_result(self, kind: str, title: str, spec: dict, engine: str, output: dict, warnings: list[str] | None = None,
                   data: pd.DataFrame | None = None) -> ResultRecord:
        if isinstance(warnings, str):   # R returns a single warning as a string, not a list
            warnings = [warnings]
        rid = f"{kind}-{len(self.results) + 1:03d}"
        dv = self.current
        fp = fingerprint_df(data) if data is not None else dv.fingerprint
        rec = ResultRecord(rid, kind, title, now(), dv.id, fp, spec, fingerprint_obj(spec), engine, output, list(warnings or []))
        self.results[rid] = rec
        return rec

    def preprocessing_log_text(self) -> str:
        lines = [f"Project {self.name} ({self.id}); original data: {', '.join(self.source_names) or 'n/a'}"]
        for e in self.log:
            lines.append(f"[v{e['version']}] {e['time']} {e['action']}: {e['detail']}" + (f"  ({e['formula']})" if e.get("formula") else ""))
        return "\n".join(lines)

    def export_json(self, versions: dict) -> bytes:
        out = {"project": {"id": self.id, "name": self.name, "created": self.created, "sources": self.source_names},
               "data_versions": [{"id": v.id, "label": v.label, "sha256": v.fingerprint, "rows": len(v.df), "columns": list(v.df.columns),
                                  "created": v.created, "parent": v.parent} for v in self.versions],
               "preprocessing_log": self.log,
               "results": [{**r.provenance(versions), "title": r.title, "spec": r.spec, "output": r.output, "warnings": r.warnings,
                            "notes": r.notes, "hypotheses": r.hypotheses, "ai_interpretation": r.interpretation_ai,
                            "ai_label": "AI-assisted text, reviewed by the user" if r.interpretation_ai else None}
                           for r in self.results.values()]}
        return json.dumps(out, indent=2, default=_json_default).encode()


def _json_default(o):
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating,)):
        return None if not np.isfinite(o) else float(o)
    if isinstance(o, pd.DataFrame):
        return o.to_dict("records")
    return str(o)


def read_table(name: str, data: bytes, sheet: str | None = None) -> tuple[pd.DataFrame, list[str] | None]:
    """CSV/TSV/Excel/SPSS/Stata import. SPSS/Stata need the optional pyreadstat package."""
    low = name.lower()
    bio = io.BytesIO(data)
    if low.endswith((".xlsx", ".xlsm", ".xls")):
        xl = pd.ExcelFile(bio)
        sh = sheet or xl.sheet_names[0]
        df = xl.parse(sh)
        sheets = xl.sheet_names
    elif low.endswith(".sav"):
        df, sheets = pd.read_spss(bio), None
    elif low.endswith(".dta"):
        df, sheets = pd.read_stata(bio), None
    else:
        txt = data.decode("utf-8-sig", errors="replace")
        sample = txt[:5000]
        sep = "\t" if sample.count("\t") > sample.count(",") else (";" if sample.count(";") > sample.count(",") else ",")
        dec = "," if sep == ";" else "."
        df, sheets = pd.read_csv(io.StringIO(txt), sep=sep, decimal=dec), None
    df.columns = [str(c).strip() for c in df.columns]
    return df, sheets
