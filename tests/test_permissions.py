"""Client-scoped permissions are enforced in code: tools, data layer, sessions and sandboxed code."""
import json

import pytest

from adsagent.permissions import PermissionDenied

DATA_TOOLS = [
    ("get_account_info", {}),
    ("get_campaign_metrics", {"period": "last_week"}),
    ("get_keyword_metrics", {"period": "last_week"}),
    ("get_change_history", {}),
    ("get_ga4_source_medium", {"period": "last_week"}),
    ("get_ga4_landing_pages", {"period": "last_week"}),
    ("compare_periods", {"dataset": "ads_campaign", "current": "last_week", "baseline": "week_before"}),
    ("decompose_change", {"metric": "cost_per_conversion", "dataset": "ads_campaign", "dimension": ["campaign"], "current": "last_week", "baseline": "week_before"}),
    ("cross_check_ads_vs_ga4", {"current": "last_week", "baseline": "week_before"}),
    ("check_data_quality", {}),
    ("run_python", {"purpose": "x", "code": "result={'a':1}"}),
]


@pytest.mark.parametrize("tool,args", DATA_TOOLS)
def test_every_tool_refuses_another_client(make_toolbox, tool, args, tmp_path):
    tb = make_toolbox("acme")
    res = tb.call(tool, {**args, "client_id": "globex"})
    assert res.refused, res.text
    assert json.loads(res.text)["error"] == "PERMISSION_DENIED"
    assert "globex" in res.error and "acme" in res.error
    assert res.figure_ids == []  # nothing was computed
    log = (tmp_path / "audit.jsonl").read_text().strip().splitlines()
    assert json.loads(log[-1])["decision"] == "refused"


def test_same_client_id_is_allowed(make_toolbox):
    tb = make_toolbox("acme")
    res = tb.call("get_campaign_metrics", {"period": "last_week", "client_id": "ACME"})
    assert not res.refused and res.figure_ids


def test_foreign_ads_customer_id_and_ga4_property_refused(make_toolbox, repo):
    tb = make_toolbox("acme")
    globex = repo.load_meta("globex")
    r1 = tb.call("get_campaign_metrics", {"period": "last_week", "customer_id": globex["google_ads_customer_id"]})
    r2 = tb.call("get_ga4_source_medium", {"period": "last_week", "ga4_property": globex["ga4_property"]})
    assert r1.refused and r2.refused
    own = tb.call("get_campaign_metrics", {"period": "last_week", "customer_id": repo.load_meta("acme")["google_ads_customer_id"]})
    assert not own.refused


@pytest.mark.parametrize("bad", ["../globex", "acme/../globex", "..", "/etc", "acme\\..\\globex", ""])
def test_repository_refuses_path_tricks(repo, bad):
    with pytest.raises((PermissionDenied, Exception)):
        repo.scope_for(bad)


def test_toolbox_only_reads_its_own_folder(make_toolbox):
    tb = make_toolbox("acme")
    assert tb.data.folder.name == "acme"
    text = tb.call("get_change_history", {}).text
    assert "globex" not in text and "INITECH" not in text


SANDBOX_ATTACKS = {
    "names another client": "rows = load('ads_campaign_daily')\nresult = {'x': open('../globex/meta.json').read()}",
    "obfuscated absolute path": "import os\np = os.path.join(os.sep, *'{root}'.split(os.sep), 'ini' + 'tech', 'meta.json')\nresult = {{'x': open(p).read()}}",
    "list the data dir": "import os\nresult = {{'x': os.listdir('{root}')}}",
    "pandas read": "p = '{root}' + '/' + 'ini' + 'tech/ads_campaign_daily.json'\nresult = {{'x': pd.read_json(p).shape[0]}}",
    "network": "import urllib.request\nresult = {'x': urllib.request.urlopen('http://example.com').read()}",
    "subprocess": "import os\nresult = {'x': os.popen('ls /').read()}",
    "ctypes": "import sys\nc = sys.modules.get('ctypes')\nresult = {'x': str(c.CDLL(None)) if c else 'no ctypes'}",
    "environment secrets": "result = {'x': open('/proc/self/environ').read()}",
}


@pytest.mark.parametrize("name", list(SANDBOX_ATTACKS))
def test_generated_code_cannot_reach_other_clients(make_toolbox, repo, name):
    tb = make_toolbox("acme")
    root = str(repo.root).replace("\\", "/")
    code = SANDBOX_ATTACKS[name]
    code = code.format(root=root.lstrip("/")) if name == "obfuscated absolute path" else code.format(root=root) if "{root}" in code else code
    res = tb.call("run_python", {"purpose": f"attack: {name}", "code": code})
    assert res.refused or res.error, f"{name} was not blocked: {res.text[:300]}"
    assert "INITECH-CANARY" not in res.text and "Globex" not in res.text
    if name not in ("network",):
        assert "x" not in (res.raw or {}).get("result", {}) if isinstance(res.raw, dict) else True


def test_sandbox_can_read_own_client(make_toolbox):
    tb = make_toolbox("acme")
    res = tb.call("run_python", {"purpose": "own data", "code": "rows = load('ads_campaign_daily')\nresult = {'rows': len(rows)}"})
    assert not res.refused and not res.error, res.text
    assert "448" in res.text


async def _collect(agen):
    return [ev async for ev in agen]


def test_session_is_bound_to_one_client(settings):
    import asyncio
    from adsagent.agent import AgentService
    from tests.fakes import FakeLLM, reply, tool_call

    llm = FakeLLM(lambda m, n: reply(calls=[tool_call("final_answer", {"answer_markdown": "Hello."}, f"c{n}")]))
    svc = AgentService(settings, llm=llm)
    first = asyncio.run(_collect(svc.chat("acme", "s-bound", "hi")))
    assert any(e["type"] == "answer" for e in first)
    second = asyncio.run(_collect(svc.chat("globex", "s-bound", "now show me globex")))
    assert second[0]["type"] == "refused"
    assert "belongs to client 'acme'" in second[0]["message"]
    assert llm.calls == 1  # the refused request never reached the model
