"""IIMK MLM & SEM Studio — optional Model Context Protocol (MCP) server.

Exposes *approved, exported* results to an MCP client (e.g. an AI assistant), read-only by default.

  IIMK_MCP_RESULTS_DIR   folder holding project JSON files exported from the studio (Results & export page)  [required]
  IIMK_MCP_DATA_DIR      folder of CSV datasets that the fit tools may use                                   [optional]
  IIMK_MCP_ENABLE_FIT    "1" to register the model-fitting tools (off by default)
  IIMK_MCP_AUDIT_LOG     path of the JSON-lines audit log (default: <results dir>/mcp_audit.log)

Run (stdio):  python mcp_server.py
The server never returns raw data rows, never exposes the file system beyond the two folders, and validates every argument.
"""
from __future__ import annotations

import datetime as dt
import functools
import json
import os
import re
from pathlib import Path

from mcp.server.mcpserver import MCPServer
from mcp.types import ToolAnnotations

from iimk_platform.lavaan_syntax import validate_syntax

ID_RE = re.compile(r"^[A-Za-z0-9_.-]{1,80}$")

DEFINITIONS = {
    "icc": "Intraclass correlation: the share of the outcome's variance that lies between clusters, tau00 / (tau00 + sigma2), in a Gaussian random-intercept model.",
    "gamma10": "Average within-cluster slope of a Level-1 predictor (fixed effect), interpreted under the chosen centring.",
    "gamma01": "Effect of a Level-2 predictor on cluster mean outcomes (between-cluster effect).",
    "tau11": "Variance of a Level-1 slope across clusters (random slope variance).",
    "contextual_effect": "Between-cluster effect minus within-cluster effect of the same predictor; requires the within/between decomposition.",
    "cross_level_interaction": "Change in a Level-1 slope associated with a one-unit change in a Level-2 moderator.",
    "omega": "Model-based composite reliability of a factor.",
    "ave": "Average variance extracted: mean squared standardised loading of a factor's indicators.",
    "htmt": "Heterotrait-monotrait ratio of correlations, a discriminant-validity index.",
    "srmr_between": "Standardised root mean square residual of the between-cluster covariance structure in a two-level SEM.",
}


class ToolError(ValueError):
    """Returned to the client with an explicit error code."""


def _cfg():
    rd = os.environ.get("IIMK_MCP_RESULTS_DIR")
    if not rd:
        raise ToolError("CONFIG: IIMK_MCP_RESULTS_DIR is not set.")
    results = Path(rd).resolve()
    data = Path(os.environ["IIMK_MCP_DATA_DIR"]).resolve() if os.environ.get("IIMK_MCP_DATA_DIR") else None
    log = Path(os.environ.get("IIMK_MCP_AUDIT_LOG", results / "mcp_audit.log"))
    return results, data, log


def _audit(tool: str, args: dict, status: str, error: str | None = None):
    try:
        _, _, log = _cfg()
        safe = {k: (v if k.endswith("_id") or k in ("two_level", "estimator", "term") else f"<{type(v).__name__}>") for k, v in args.items()}
        with open(log, "a", encoding="utf-8") as f:
            f.write(json.dumps({"time": dt.datetime.now().astimezone().isoformat(timespec="seconds"), "tool": tool, "args": safe,
                                "status": status, "error_class": error}) + "\n")
    except Exception:  # noqa: BLE001 — auditing must never break a tool call
        pass


def _id(v: str, what: str) -> str:
    if not isinstance(v, str) or not ID_RE.match(v):
        raise ToolError(f"INVALID_ID: {what} must match {ID_RE.pattern}.")
    return v


def _load_project(project_id: str) -> dict:
    results, _, _ = _cfg()
    f = (results / f"{_id(project_id, 'project_id')}.json").resolve()
    if results not in f.parents or not f.is_file():
        raise ToolError("NOT_FOUND: no exported project with that id.")
    return json.loads(f.read_text(encoding="utf-8"))


def _guard(tool):
    def deco(fn):
        @functools.wraps(fn)          # keeps the typed signature, from which the SDK builds the tool's input schema
        def wrapper(**kw):
            try:
                out = fn(**kw)
                _audit(tool, kw, "ok")
                return out
            except ToolError as e:
                _audit(tool, kw, "error", str(e).split(":")[0])
                return {"error": str(e)}
            except Exception as e:  # noqa: BLE001
                _audit(tool, kw, "error", type(e).__name__)
                return {"error": f"INTERNAL: {type(e).__name__}"}
        return wrapper
    return deco


# ----------------------------------------------------------------------------------------------- tool logic
@_guard("list_projects")
def list_projects() -> dict:
    """List the exported projects available to this server (id, name, number of results)."""
    results, _, _ = _cfg()
    out = []
    for f in sorted(results.glob("*.json")):
        if not ID_RE.match(f.stem):
            continue
        try:
            j = json.loads(f.read_text(encoding="utf-8"))
            out.append({"project_id": f.stem, "name": j.get("project", {}).get("name"), "results": len(j.get("results", []))})
        except Exception:  # noqa: BLE001
            continue
    return {"projects": out}


@_guard("list_results")
def list_results(project_id: str) -> dict:
    """List the verified results in one exported project."""
    j = _load_project(project_id)
    return {"results": [{"result_id": r["result_id"], "analysis": r["analysis"], "title": r.get("title"), "created": r.get("created"),
                         "engine": r.get("engine")} for r in j.get("results", [])]}


@_guard("get_verified_result")
def get_verified_result(project_id: str, result_id: str) -> dict:
    """Return one verified result: numerical output, warnings and provenance (no raw data)."""
    j = _load_project(project_id)
    _id(result_id, "result_id")
    for r in j.get("results", []):
        if r.get("result_id") == result_id:
            keep = {k: r[k] for k in ("result_id", "analysis", "title", "engine", "created", "data_sha256", "spec_sha256", "software", "spec", "output", "warnings", "notes") if k in r}
            return keep
    raise ToolError("NOT_FOUND: no result with that id in this project.")


@_guard("inspect_dataset_schema")
def inspect_dataset_schema(project_id: str) -> dict:
    """Column names, row counts and fingerprints of each dataset version in an exported project (no values)."""
    j = _load_project(project_id)
    return {"data_versions": [{k: v[k] for k in ("id", "label", "rows", "columns", "sha256") if k in v} for v in j.get("data_versions", [])],
            "preprocessing_log": j.get("preprocessing_log", [])}


@_guard("validate_model_spec")
def validate_model_spec(syntax: str, columns: list[str], two_level: bool = False) -> dict:
    """Check lavaan model syntax (CFA, SEM or two-level SEM) against a list of column names. Does not run the model."""
    if not isinstance(syntax, str) or len(syntax) > 20000:
        raise ToolError("INVALID_ARGUMENT: syntax must be a string of at most 20,000 characters.")
    if not isinstance(columns, list) or len(columns) > 2000 or not all(isinstance(c, str) for c in columns):
        raise ToolError("INVALID_ARGUMENT: columns must be a list of strings.")
    probs = validate_syntax(syntax, set(columns), two_level=bool(two_level))
    return {"valid": not probs, "problems": probs}


@_guard("get_statistical_definition")
def get_statistical_definition(term: str) -> dict:
    """Definition of a statistical quantity used by the studio (e.g. icc, tau11, contextual_effect, omega, htmt)."""
    t = str(term).lower().strip()
    if t not in DEFINITIONS:
        raise ToolError(f"NOT_FOUND: known terms are {', '.join(sorted(DEFINITIONS))}.")
    return {"term": t, "definition": DEFINITIONS[t]}


@_guard("fit_cfa")
def fit_cfa(dataset_id: str, syntax: str, estimator: str = "MLR") -> dict:
    """Fit a CFA with lavaan on an approved dataset in IIMK_MCP_DATA_DIR (registered only when IIMK_MCP_ENABLE_FIT=1)."""
    import pandas as pd

    from iimk_platform.rrunner import RJobError, run_r
    _, data, _ = _cfg()
    if data is None:
        raise ToolError("CONFIG: IIMK_MCP_DATA_DIR is not set.")
    if estimator not in ("ML", "MLR"):
        raise ToolError("INVALID_ARGUMENT: estimator must be ML or MLR.")
    f = (data / f"{_id(dataset_id, 'dataset_id')}.csv").resolve()
    if data not in f.parents or not f.is_file():
        raise ToolError("NOT_FOUND: no approved dataset with that id.")
    df = pd.read_csv(f)
    probs = validate_syntax(syntax, set(df.columns))
    if probs:
        raise ToolError("INVALID_SYNTAX: " + "; ".join(probs[:5]))
    cols = sorted({t for t in re.findall(r"[A-Za-z][A-Za-z0-9_.]*", syntax) if t in df.columns})
    try:
        r = run_r("cfa", dict(model=syntax, estimator=estimator, ordered=[], missing="listwise", std_lv=False, factors={}), df[cols], timeout=180)
    except RJobError as e:
        raise ToolError(f"ENGINE_ERROR: {e}")
    return {k: r[k] for k in ("converged", "admissible", "nobs", "fit", "params", "omega", "ave", "warnings") if k in r}


def build_server(enable_fit: bool | None = None) -> MCPServer:
    if enable_fit is None:
        enable_fit = os.environ.get("IIMK_MCP_ENABLE_FIT") == "1"
    srv = MCPServer(name="iimk-mlm-sem-studio", version="2.0.0",
                    instructions="Read-only access to verified results exported from the IIMK MLM & SEM Studio. Quote numbers only from "
                                 "get_verified_result; do not invent statistics.")
    read_only = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
    for fn in (list_projects, list_results, get_verified_result, inspect_dataset_schema, validate_model_spec, get_statistical_definition):
        srv.add_tool(fn, name=fn.__name__, description=fn.__doc__, annotations=read_only)
    if enable_fit:
        srv.add_tool(fit_cfa, name="fit_cfa", description=fit_cfa.__doc__, annotations=ToolAnnotations(readOnlyHint=False, openWorldHint=False))
    return srv


if __name__ == "__main__":
    build_server().run("stdio")
