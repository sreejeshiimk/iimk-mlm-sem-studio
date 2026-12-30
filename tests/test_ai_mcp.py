"""AI grounding/safety and MCP permission tests (no network: provider SDKs are mocked)."""
import asyncio
import json
import shutil
import sys
import types

import pandas as pd
import pytest

from iimk_platform import ai
from iimk_platform.project import Project, software_versions

OUTPUT = {"N": 1860, "J": 120, "icc": 0.302187, "models": {"M4": {"fixed": {"Self_Efficacy_cwc_x_Manager_Style_Coaching": {"b": 2.4922, "se": 0.5254, "p": 2.1e-6}}}}}


# --------------------------------------------------------------------------------------------- AI
def test_facts_have_stable_ids_and_no_raw_rows():
    f = ai.facts_from_output(OUTPUT)
    assert [x.id for x in f][:3] == ["F1", "F2", "F3"]
    assert any(abs(x.value - 2.4922) < 1e-9 for x in f)
    system, user = ai.build_messages(f, "context", "task")
    assert "Do not fabricate numbers" in system and "[F1]" in user


def test_number_verification_flags_unsupported_values():
    f = ai.facts_from_output(OUTPUT)
    ok = "The ICC was .30 [F3], so 30.2% of the variance lies between branches; the interaction was 2.49 (SE 0.53)."
    assert ai.verify_numbers(ok, f) == []
    bad = "The interaction was 3.71 and the ICC was .45."
    assert set(ai.verify_numbers(bad, f)) == {"3.71", ".45"}


def test_no_key_gives_clear_error():
    with pytest.raises(ai.AIError):
        ai.generate("OpenAI", "any-model", "", "s", "u")


@pytest.mark.parametrize("provider", list(ai.PROVIDERS))
def test_provider_adapters_call_the_sdk_and_return_text(monkeypatch, provider):
    calls = {}

    class R:
        output_text = "OpenAI text"
        content = [types.SimpleNamespace(text="Claude text")]
        text = "Gemini text"

    class Fake:
        def __init__(self, **kw):
            calls["init"] = kw
            ns = types.SimpleNamespace(create=self._create, generate_content=self._create)
            self.responses = self.messages = self.models = ns

        def _create(self, **kw):
            calls["call"] = kw
            return R()

    if provider == "OpenAI":
        monkeypatch.setitem(sys.modules, "openai", types.SimpleNamespace(OpenAI=Fake))
    elif provider == "Anthropic Claude":
        monkeypatch.setitem(sys.modules, "anthropic", types.SimpleNamespace(Anthropic=Fake))
    else:
        g = types.ModuleType("google.genai"); g.Client = Fake
        t = types.ModuleType("google.genai.types"); t.GenerateContentConfig = lambda **kw: kw
        g.types = t
        monkeypatch.setitem(sys.modules, "google.genai", g)
        monkeypatch.setitem(sys.modules, "google.genai.types", t)
        import google
        monkeypatch.setattr(google, "genai", g, raising=False)
    out = ai.generate(provider, "configured-model", "sk-test-123", "SYSTEM", "USER")
    assert out.endswith("text")
    assert calls["call"]["model"] == "configured-model"
    assert "SYSTEM" in json.dumps(calls["call"], default=str)


def test_project_export_never_contains_api_key():
    p = Project("t")
    p.set_original(pd.DataFrame({"a": [1, 2], "g": [1, 1]}), "x.csv")
    rec = p.add_result("cfa", "x", {"model": "f =~ a"}, "lavaan", OUTPUT)
    rec.interpretation_ai = "Text"
    blob = p.export_json(software_versions()).decode()
    assert "sk-" not in blob and "AI-assisted" in blob and "data_sha256" in blob


# --------------------------------------------------------------------------------------------- MCP
@pytest.fixture()
def mcp_env(tmp_path, monkeypatch):
    p = Project("Demo")
    p.set_original(pd.DataFrame({"x1": [1.0, 2.0, 3.0], "g": [1, 1, 2]}), "demo.csv")
    p.add_result("hlm", "HLM demo", {"group": "g"}, "mlm_engine", OUTPUT, ["a warning"])
    (tmp_path / "demo_project.json").write_bytes(p.export_json(software_versions()))
    monkeypatch.setenv("IIMK_MCP_RESULTS_DIR", str(tmp_path))
    monkeypatch.delenv("IIMK_MCP_ENABLE_FIT", raising=False)
    import importlib
    import mcp_server
    importlib.reload(mcp_server)
    return tmp_path, mcp_server


def _call(server, tool, args):
    from mcp.client.client import Client

    async def go():
        async with Client(server) as c:
            tools = [t.name for t in (await c.list_tools()).tools]
            res = await c.call_tool(tool, args) if tool else None
            return tools, res
    return asyncio.run(go())


def _payload(res):
    if getattr(res, "structured_content", None):
        sc = res.structured_content
        return sc.get("result", sc)
    return json.loads(res.content[0].text)


def test_mcp_read_only_by_default_and_returns_verified_results(mcp_env):
    tmp, m = mcp_env
    srv = m.build_server()
    tools, _ = _call(srv, None, {})
    assert "fit_cfa" not in tools and {"list_projects", "get_verified_result", "validate_model_spec"} <= set(tools)
    _, res = _call(srv, "get_verified_result", {"project_id": "demo_project", "result_id": "hlm-001"})
    out = _payload(res)
    assert out["output"]["icc"] == pytest.approx(0.302187) and "data_sha256" in out


@pytest.mark.parametrize("pid", ["../secrets", "/etc/passwd", "a b", ""])
def test_mcp_rejects_path_traversal_and_bad_ids(mcp_env, pid):
    _, m = mcp_env
    _, res = _call(m.build_server(), "list_results", {"project_id": pid})
    assert "INVALID_ID" in json.dumps(_payload(res))


def test_mcp_validator_refuses_code_and_audit_log_has_no_content(mcp_env):
    tmp, m = mcp_env
    _, res = _call(m.build_server(), "validate_model_spec", {"syntax": 'f =~ x1\nd := system("id")', "columns": ["x1"]})
    out = _payload(res)
    assert out["valid"] is False
    log = (tmp / "mcp_audit.log").read_text()
    assert "validate_model_spec" in log and "system" not in log


@pytest.mark.skipif(shutil.which("Rscript") is None, reason="R not installed")
def test_mcp_fit_tool_only_when_enabled(mcp_env, tmp_path, monkeypatch):
    _, m = mcp_env
    data = tmp_path / "data"; data.mkdir()
    pd.read_csv("tests/fixtures/holzinger_swineford_1939.csv").to_csv(data / "hs.csv", index=False)
    monkeypatch.setenv("IIMK_MCP_DATA_DIR", str(data))
    srv = m.build_server(enable_fit=True)
    tools, res = _call(srv, "fit_cfa", {"dataset_id": "hs", "syntax": "visual =~ x1 + x2 + x3\ntextual =~ x4 + x5 + x6\nspeed =~ x7 + x8 + x9", "estimator": "ML"})
    assert "fit_cfa" in tools
    assert round(_payload(res)["fit"]["chisq"], 3) == 85.306
