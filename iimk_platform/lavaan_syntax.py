"""Build and validate lavaan model syntax.

Security: lavaan evaluates the right-hand side of ``:=`` and constraint lines as R expressions. Every model that
reaches R — whether generated here or edited by the user — must pass ``validate_syntax``: only variable names,
numbers, lavaan operators and arithmetic are allowed; function calls, strings and R punctuation are refused.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

IDENT = r"[A-Za-z][A-Za-z0-9_.]*"
_ident_re = re.compile(rf"^{IDENT}$")
_OPS = ("=~", "~~", ":=", "==", "~", "<", ">")
_FORBIDDEN = re.compile(r"[\"'`$@;{}\[\]\\!&|?]|<-|->|\b(?:system|eval|parse|library|require|source|file|Sys\.|shell|quit|q)\s*\(")
_FUNC_CALL = re.compile(rf"{IDENT}\s*\(")
_MODIFIER = re.compile(rf"^(?:(?:-?\d+(?:\.\d+)?|NA|{IDENT})\s*\*\s*)?{IDENT}$")
RESERVED_LATENT_PREFIX = ()


class SyntaxProblem(ValueError):
    pass


def is_name(s: str) -> bool:
    return bool(_ident_re.match(s or ""))


def validate_syntax(model: str, observed: set[str], two_level: bool = False) -> list[str]:
    """Return a list of problems (empty = acceptable). ``observed`` = column names available in the data."""
    probs: list[str] = []
    if not model or not model.strip():
        return ["The model is empty."]
    if len(model) > 20000:
        return ["The model syntax is too long."]
    latent: set[str] = set()
    labels: set[str] = set()
    lines = [ln.split("#", 1)[0].strip() for ln in model.splitlines()]
    lines = [ln for ln in lines if ln]
    levels_seen = []
    # first pass: collect latent names and labels
    for ln in lines:
        if ln.lower().startswith("level:"):
            continue
        if "=~" in ln:
            lhs = ln.split("=~", 1)[0].strip()
            if is_name(lhs):
                latent.add(lhs)
        for term in re.split(r"[+]", ln.split("~", 1)[-1] if "~" in ln else ""):
            m = re.match(rf"^\s*({IDENT})\s*\*\s*{IDENT}\s*$", term)
            if m and m.group(1) != "NA":
                labels.add(m.group(1))
    for i, ln in enumerate(lines, 1):
        if _FORBIDDEN.search(ln):
            probs.append(f"Line {i}: characters or calls that are not lavaan model syntax are not allowed: '{ln}'.")
            continue
        if ln.lower().startswith("level:"):
            lv = ln.split(":", 1)[1].strip()
            if lv not in ("1", "2", "within", "between"):
                probs.append(f"Line {i}: use 'level: 1' and 'level: 2'.")
            levels_seen.append(lv)
            continue
        op = next((o for o in _OPS if o in ln), None)
        if op is None:
            probs.append(f"Line {i}: no lavaan operator (=~, ~, ~~, :=, ==, <, >) found: '{ln}'.")
            continue
        lhs, rhs = (s.strip() for s in ln.split(op, 1))
        if op in (":=", "==", "<", ">"):
            if op == ":=" and not is_name(lhs):
                probs.append(f"Line {i}: the name before ':=' must be a simple name.")
            expr = rhs if op == ":=" else lhs + " " + rhs
            if _FUNC_CALL.search(expr):
                probs.append(f"Line {i}: functions are not allowed in defined parameters or constraints; use + - * / ^ and parameter labels only.")
            for tok in re.findall(IDENT, expr):
                if tok not in labels and tok != lhs:
                    probs.append(f"Line {i}: '{tok}' is not a parameter label defined in the model.")
            if re.search(r"[^A-Za-z0-9_.\s+\-*/^()]", expr):
                probs.append(f"Line {i}: only arithmetic (+ - * / ^ and brackets) is allowed in '{ln}'.")
            continue
        if not is_name(lhs):
            probs.append(f"Line {i}: '{lhs}' is not a valid variable or factor name.")
        for term in [t.strip() for t in rhs.split("+")]:
            if not term:
                probs.append(f"Line {i}: empty term.")
                continue
            if term == "1" and op == "~":
                continue
            if not _MODIFIER.match(term):
                probs.append(f"Line {i}: '{term}' is not supported (use name, label*name, number*name or NA*name).")
                continue
            var = term.split("*")[-1].strip()
            if var not in observed and var not in latent:
                probs.append(f"Line {i}: '{var}' is neither a column of the data nor a factor defined with =~.")
        if lhs not in observed and lhs not in latent:
            probs.append(f"Line {i}: '{lhs}' is neither a column of the data nor a factor defined with =~.")
    if two_level:
        if sorted(set(levels_seen)) not in (["1", "2"], ["between", "within"]):
            probs.append("A two-level model needs both a 'level: 1' (within) and a 'level: 2' (between) block.")
    elif levels_seen:
        probs.append("'level:' blocks are only allowed in the multilevel SEM module.")
    # each factor needs at least 2 indicators (3 recommended)
    return probs


# ----------------------------------------------------------------------------------------------- builders
@dataclass
class Factor:
    name: str
    items: list[str]


@dataclass
class CFASpec:
    factors: list[Factor]
    residual_covs: list[tuple[str, str]] = field(default_factory=list)
    cross_loadings: list[tuple[str, str]] = field(default_factory=list)   # (factor, item)


def build_cfa(spec: CFASpec) -> str:
    lines = []
    for f in spec.factors:
        items = list(f.items) + [it for fac, it in spec.cross_loadings if fac == f.name and it not in f.items]
        lines.append(f"{f.name} =~ " + " + ".join(items))
    for a, b in spec.residual_covs:
        lines.append(f"{a} ~~ {b}")
    return "\n".join(lines)


@dataclass
class LevelSpec:
    factors: list[Factor] = field(default_factory=list)
    regressions: list[tuple[str, list[str]]] = field(default_factory=list)   # (outcome, predictors)
    covariances: list[tuple[str, str]] = field(default_factory=list)
    observed: list[str] = field(default_factory=list)                         # observed variables to keep in the level (saturated)
    zero_residuals: list[str] = field(default_factory=list)                   # indicators whose residual variance is fixed to 0 at this level


@dataclass
class MSEMSpec:
    within: LevelSpec
    between: LevelSpec
    # (within outcome, within predictor, between outcome, between predictor); contextual = between − within
    contextual: list[tuple[str, str, str, str]] = field(default_factory=list)
    indirect: list[tuple[str, str, str, str]] = field(default_factory=list)  # (level '1'|'2', x, m, y)
    # (within factor, between factor): same loadings at both levels (cross-level invariance; needed for contextual effects)
    equal_loadings: list[tuple[str, str]] = field(default_factory=list)
    # first-stage moderated mediation: (level, x, product term x*w, m, y, moderator values for conditional indirect effects)
    moderated: list[tuple] = field(default_factory=list)


def fmt_num(v: float) -> str:
    """Number formatting shared with the browser builder (web/js/sem_core.js): 4 decimals, trailing zeros removed."""
    t = ("%.4f" % float(v)).rstrip("0").rstrip(".")
    return t if t not in ("", "-", "-0") else "0"


def _level_lines(L: LevelSpec, suffix: str, labels: dict, load_labels: dict | None = None) -> list[str]:
    out = []
    load_labels = load_labels or {}
    for f in L.factors:
        ll = load_labels.get(f.name)
        if ll:   # first loading stays fixed to 1 (marker); the others carry shared labels
            out.append(f"{f.name} =~ " + " + ".join([f.items[0]] + [f"{lab}*{it}" for lab, it in zip(ll[1:], f.items[1:])]))
        else:
            out.append(f"{f.name} =~ " + " + ".join(f.items))
    for y, xs in L.regressions:
        terms = []
        for x in xs:
            lab = labels.get((suffix, y, x))
            terms.append(f"{lab}*{x}" if lab else x)
        out.append(f"{y} ~ " + " + ".join(terms))
    for a, b in L.covariances:
        out.append(f"{a} ~~ {b}")
    used = {x for f in L.factors for x in f.items} | {y for y, _ in L.regressions} | {x for _, xs in L.regressions for x in xs}
    for v in L.observed:
        if v not in used:
            out.append(f"{v} ~~ {v}")
    for v in L.zero_residuals:
        out.append(f"{v} ~~ 0*{v}")
    return out


def build_msem(spec: MSEMSpec) -> str:
    labels, defined, load_labels = {}, [], {}
    fw = {f.name: f for f in spec.within.factors}
    fb = {f.name: f for f in spec.between.factors}
    for n, (a, b) in enumerate(spec.equal_loadings, 1):
        if a not in fw or b not in fb or fw[a].items != fb[b].items:
            raise SyntaxProblem(f"Equal loadings need the same indicators, in the same order, for '{a}' (within) and '{b}' (between).")
        lab = [f"L{n}_{i}" for i in range(len(fw[a].items))]
        load_labels[a] = load_labels[b] = lab
    k = 0
    for (yw, xw, yb, xb) in spec.contextual:
        k += 1
        labels[("w", yw, xw)] = f"bw{k}"
        labels[("b", yb, xb)] = f"bb{k}"
        defined.append(f"contextual_{k} := bb{k} - bw{k}")
    groups: dict = {}
    for j, (lvl, x, m, y) in enumerate(spec.indirect, 1):
        s = "w" if lvl == "1" else "b"
        a = labels.setdefault((s, m, x), f"a{j}{s}")
        b = labels.setdefault((s, y, m), f"b{j}{s}")
        defined.append(f"indirect_{s}{j} := {a}*{b}")
        groups.setdefault((s, x, y), []).append((j, f"{a}*{b}"))
    g = 0
    for (s, x, y), lst in groups.items():   # parallel mediators: total indirect effect and pairwise contrasts
        if len(lst) < 2:
            continue
        g += 1
        defined.append(f"total_indirect_{s}{g} := " + " + ".join(e for _, e in lst))
        for i1 in range(len(lst)):
            for i2 in range(i1 + 1, len(lst)):
                defined.append(f"contrast_{s}{lst[i1][0]}_{lst[i2][0]} := {lst[i1][1]} - {lst[i2][1]}")
    for i, (lvl, x, xw, m, y, values) in enumerate(spec.moderated, 1):
        s = "w" if lvl == "1" else "b"
        a = labels.setdefault((s, m, x), f"ma{i}{s}")
        w = labels.setdefault((s, m, xw), f"mw{i}{s}")
        b = labels.setdefault((s, y, m), f"mb{i}{s}")
        defined.append(f"index_modmed_{s}{i} := {w}*{b}")
        for k, v in enumerate(values, 1):
            defined.append(f"cond_indirect_{s}{i}_{k} := ({a} + {w}*({fmt_num(v)}))*{b}")
    lines = ["level: 1"] + ["    " + ln for ln in _level_lines(spec.within, "w", labels, load_labels)]
    lines += ["level: 2"] + ["    " + ln for ln in _level_lines(spec.between, "b", labels, load_labels)]
    lines += defined
    return "\n".join(lines)


def measurement_spec(spec: MSEMSpec) -> MSEMSpec | None:
    """The measurement model of a two-level SEM (first step of the two-step approach): the same factors, equal loadings and
    fixed residuals, with all structural paths replaced by correlations among the factors at each level. None if a level has
    no factors."""
    def lv(L: LevelSpec) -> LevelSpec:
        names = [f.name for f in L.factors]
        return LevelSpec(factors=list(L.factors), covariances=[(a, b) for i, a in enumerate(names) for b in names[i + 1:]],
                         zero_residuals=list(L.zero_residuals))
    if not spec.within.factors or not spec.between.factors:
        return None
    return MSEMSpec(within=lv(spec.within), between=lv(spec.between), equal_loadings=list(spec.equal_loadings))


def screen_spec(spec: MSEMSpec, columns) -> dict:
    """What the R script screens: each within-level factor's items (as a scale) and the observed between-level predictors."""
    items = {f.items[0] for f in spec.within.factors} | {i for f in spec.within.factors for i in f.items}
    l2 = []
    for y, xs in spec.between.regressions:
        for x in [y] + list(xs):
            if x in columns and x not in items and x not in l2:
                l2.append(x)
    return {"scales": {(f.name[:-1] if f.name.endswith("w") else f.name): list(f.items) for f in spec.within.factors}, "level2": l2}


def defined_descriptions(spec: MSEMSpec, value_labels: dict | None = None) -> dict[str, str]:
    """Plain-language description of every defined parameter build_msem creates (for tables and reports)."""
    out, lv = {}, {"w": "within", "b": "between"}
    for k, (yw, xw, yb, xb) in enumerate(spec.contextual, 1):
        out[f"contextual_{k}"] = f"Contextual effect of {xb} on {yb} (between − within)"
    groups: dict = {}
    for j, (lvl, x, m, y) in enumerate(spec.indirect, 1):
        s = "w" if lvl == "1" else "b"
        out[f"indirect_{s}{j}"] = f"Indirect effect {x} → {m} → {y} ({lv[s]})"
        groups.setdefault((s, x, y), []).append((j, m))
    g = 0
    for (s, x, y), lst in groups.items():
        if len(lst) < 2:
            continue
        g += 1
        out[f"total_indirect_{s}{g}"] = f"Total indirect effect {x} → {y} via " + " and ".join(m for _, m in lst) + f" ({lv[s]})"
        for i1 in range(len(lst)):
            for i2 in range(i1 + 1, len(lst)):
                out[f"contrast_{s}{lst[i1][0]}_{lst[i2][0]}"] = f"Contrast: indirect via {lst[i1][1]} minus indirect via {lst[i2][1]}"
    for i, (lvl, x, xw, m, y, values) in enumerate(spec.moderated, 1):
        s = "w" if lvl == "1" else "b"
        out[f"index_modmed_{s}{i}"] = f"Index of moderated mediation ({xw}) for {x} → {m} → {y}"
        labs = (value_labels or {}).get(i) or [f"moderator = {fmt_num(v)}" for v in values]
        for k, v in enumerate(values, 1):
            out[f"cond_indirect_{s}{i}_{k}"] = f"Conditional indirect effect {x} → {m} → {y} at {labs[k - 1]}"
    return out


def check_identification(factors: list[Factor]) -> list[str]:
    notes = []
    for f in factors:
        if len(f.items) < 2:
            notes.append(f"Factor '{f.name}' has fewer than two indicators and is not identified.")
        elif len(f.items) == 2:
            notes.append(f"Factor '{f.name}' has only two indicators: it is identified only if it correlates with another factor.")
    return notes
