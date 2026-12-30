"""Optional AI explanations, grounded on verified results.

* Provider-independent: OpenAI, Anthropic and Google Gemini through their official SDKs; model names are configurable.
* Only aggregated, verified result facts (with stable IDs) are sent — never raw data rows.
* Every number in the reply is checked against the facts; unsupported numbers are flagged, and the tables stay authoritative.
* Nothing here is needed for the statistics, plots or reports to work.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass

SYSTEM_GUARDRAIL = (
    "You are a statistical explanation assistant. Interpret only the verified results supplied as FACTS. "
    "Do not fabricate numbers, references, tests, model output or causal claims. Cite the fact IDs you use in square brackets, e.g. [F3]. "
    "Explain coefficients with their units, scale, coding and centring; distinguish statistical from practical significance; "
    "disclose model warnings and limitations. Separate what the results show from your recommendations. "
    "If the facts do not contain what is needed, say what is missing. You may propose a next analysis but must not claim to have run it."
)

PROMPTS = {
    "Student explanation": "Explain these results to a student who has just learned regression. Use plain language and short paragraphs.",
    "Research write-up": "Draft a concise results paragraph in APA style for a journal article, reporting estimates with their uncertainty.",
    "ICC and variance": "Explain what the intraclass correlation and variance components mean here, and why they changed across models.",
    "Cross-level moderation": "Explain the cross-level interaction: what the slope is in each type of cluster and what that means in practice.",
    "CFA and reliability": "Explain the measurement model: fit, loadings, reliability (omega, AVE) and discriminant validity (HTMT).",
    "Multilevel SEM": "Explain the within-level and between-level effects, any contextual or indirect effects, and the level-specific fit.",
    "Diagnostics and limitations": "List the diagnostic warnings and limitations a careful reviewer would raise, citing the facts.",
    "Can I compare these models?": "Explain which of these models can be compared statistically, with which test, and why.",
}

PROVIDERS = {
    "OpenAI": {"default_model": "gpt-5", "env": "OPENAI_API_KEY"},
    "Anthropic Claude": {"default_model": "claude-sonnet-5-5", "env": "ANTHROPIC_API_KEY"},
    "Google Gemini": {"default_model": "gemini-2.5-pro", "env": "GEMINI_API_KEY"},
}


@dataclass
class Fact:
    id: str
    label: str
    value: float | str


def _walk(prefix: str, obj, out: list, depth=0):
    if depth > 6 or len(out) > 400:
        return
    if isinstance(obj, dict):
        for k, v in obj.items():
            if str(k).startswith("_") or k in ("matrix_raw",):
                continue
            _walk(f"{prefix}.{k}" if prefix else str(k), v, out, depth + 1)
    elif isinstance(obj, (list, tuple)):
        for i, v in enumerate(obj[:60]):
            lab = None
            if isinstance(v, dict):
                lab = "/".join(str(v[k]) for k in ("level", "lhs", "op", "rhs", "term", "model") if k in v and v[k] is not None) or None
            _walk(f"{prefix}[{lab or i}]", v, out, depth + 1)
    elif isinstance(obj, bool) or obj is None:
        return
    elif isinstance(obj, (int, float)):
        if isinstance(obj, float) and not math.isfinite(obj):
            return
        out.append((prefix, float(obj)))


def facts_from_output(output: dict) -> list[Fact]:
    raw: list = []
    _walk("", output, raw)
    return [Fact(f"F{i + 1}", lab, round(v, 6)) for i, (lab, v) in enumerate(raw)]


def build_messages(facts: list[Fact], context: str, task: str) -> tuple[str, str]:
    body = "\n".join(f"[{f.id}] {f.label} = {f.value:g}" if isinstance(f.value, float) else f"[{f.id}] {f.label} = {f.value}" for f in facts)
    user = f"CONTEXT\n{context}\n\nFACTS (verified output of the statistical engine)\n{body}\n\nTASK\n{task}"
    return SYSTEM_GUARDRAIL, user


_NUM = re.compile(r"(?<![\w.])[-−]?\d+(?:[.,]\d+)?(?:\.\d+)?|(?<![\w\d])\.\d+")


def verify_numbers(text: str, facts: list[Fact], extra_allowed: set[float] | None = None) -> list[str]:
    """Return the numbers in ``text`` that do not match any fact at the precision written (also as a percentage)."""
    vals = [f.value for f in facts if isinstance(f.value, float)]
    allowed = set(extra_allowed or set())
    bad = []
    for m in _NUM.finditer(text):
        tok = m.group(0).replace("−", "-").replace(",", "")
        if re.fullmatch(r"F\d+", text[max(0, m.start() - 1):m.end()]) or text[max(0, m.start() - 2):m.start()] == "[F":
            continue
        try:
            x = float(tok)
        except ValueError:
            continue
        dec = len(tok.split(".")[1]) if "." in tok else 0
        tol = 0.5 * 10 ** (-dec) + 1e-9
        if dec == 0 and abs(x) <= 10:          # small integers (model numbers, list counts, H1…) are not checked
            continue
        if x in allowed:
            continue
        ok = any(abs(abs(v) - abs(x)) <= tol or abs(abs(100 * v) - abs(x)) <= tol for v in vals)
        if not ok:
            bad.append(m.group(0))
    return bad


class AIError(RuntimeError):
    pass


def generate(provider: str, model: str, api_key: str, system: str, user: str, timeout: float = 60.0, max_tokens: int = 1200) -> str:
    if not api_key:
        raise AIError("No API key is set for this provider.")
    try:
        if provider == "OpenAI":
            from openai import OpenAI
            c = OpenAI(api_key=api_key, timeout=timeout, max_retries=2)
            r = c.responses.create(model=model, instructions=system, input=user, max_output_tokens=max_tokens)
            return r.output_text
        if provider == "Anthropic Claude":
            import anthropic
            c = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=2)
            r = c.messages.create(model=model, max_tokens=max_tokens, system=system, messages=[{"role": "user", "content": user}])
            return "".join(getattr(b, "text", "") for b in r.content)
        if provider == "Google Gemini":
            from google import genai
            from google.genai import types
            c = genai.Client(api_key=api_key)
            r = c.models.generate_content(model=model, contents=user,
                                          config=types.GenerateContentConfig(system_instruction=system, max_output_tokens=max_tokens))
            return r.text or ""
    except Exception as e:  # noqa: BLE001 — surface the provider's message (authentication, quota, model name…)
        raise AIError(f"{provider} request failed: {type(e).__name__}: {e}") from e
    raise AIError(f"Unknown provider '{provider}'.")
