"""Agent loop behaviour with a scripted model: verification, follow-ups, redirects, durability, streaming."""
import asyncio
import json

from fastapi.testclient import TestClient

from adsagent.agent import AgentService
from tests.fakes import FakeLLM, find_fig, last_tool_text, reply, tool_call

Q = "Cost per conversion on the Search campaigns rose sharply last week. What happened?"


async def collect(agen):
    return [ev async for ev in agen]


def investigation_script(messages, n):
    """Turn 1: compare periods, then draft an answer with a made-up number, then fix it after the verifier objects."""
    if n == 1:
        return reply("Comparing last week with the week before.", [tool_call("compare_periods", {
            "dataset": "ads_campaign", "current": "last_week", "baseline": "week_before",
            "group_by": ["campaign"], "filters": {"campaign_type": "SEARCH"}, "metrics": ["cost_per_conversion", "conversions"]}, "c1")])
    text = last_tool_text(messages)
    if n == 2:
        # Draft: "+$4.85" is model arithmetic on rounded values (17.79 - 12.94); the true change is 4.84.
        return reply("", [tool_call("final_answer", {"answer_markdown": "Search CPA rose by $4.85, roughly 38%.", "causes": []}, "c2")])
    if n == 3:
        assert "VERIFIER_REJECTED" in text
        tot = json.loads(text)
        assert {v["kind"] for v in tot["violations"]} == {"unverified_number"}
        return reply("", [tool_call("compare_periods", {"dataset": "ads_campaign", "current": "last_week", "baseline": "week_before",
                                                        "filters": {"campaign_type": "SEARCH"}, "metrics": ["cost_per_conversion"]}, "c3")])
    if n == 4:
        cur, cur_id = find_fig(text, "cost_per_conversion")  # first is baseline block of total
        change = json.loads(text)["total"]["change"]["cost_per_conversion"]
        pct = json.loads(text)["total"]["change_pct"]["cost_per_conversion"]
        return reply("", [tool_call("final_answer", {"answer_markdown": f"Search CPA rose by ${change.replace(' [', ' [')} ({pct.split(' ')[0]}% [{pct.split('[')[1]}).", "causes": []}, "c4")])
    raise AssertionError(f"unexpected call {n}")


def test_verifier_catches_invented_number_and_agent_repairs(settings):
    svc = AgentService(settings, llm=FakeLLM(investigation_script))
    evs = asyncio.run(collect(svc.chat("acme", "s-verify", Q)))
    verifier = [e for e in evs if e["type"] == "verifier"]
    assert verifier[0]["ok"] is False
    caught = {v["detail"].split("'")[1] for v in verifier[0]["violations"]}
    assert caught == {"$4.85", "38%"}  # the invented figures
    assert verifier[-1]["ok"] is True
    answer = next(e for e in evs if e["type"] == "answer")["markdown"]
    assert "$4.84 [F" in answer and "37.4% [F" in answer
    assert "### Sources" in answer and "compare_periods" in answer
    # streamed progress before the answer
    kinds = [e["type"] for e in evs]
    assert kinds.index("tool_call") < kinds.index("answer") and kinds[-1] == "done"


def test_follow_up_reuses_context_without_new_tools(settings):
    def script(messages, n):
        if n == 1:
            return reply("", [tool_call("get_change_history", {"period": "last_week"}, "a1")])
        if n == 2:
            return reply("", [tool_call("final_answer", {"answer_markdown": "Two changes last week: acme-chg-0010 and acme-chg-0011."}, "a2")])
        if n == 3:
            # The follow-up sees the earlier tool output in its context and answers from it.
            joined = json.dumps(messages)
            assert "acme-chg-0010" in joined and "BIDDING_STRATEGY" in joined
            assert any(m.get("role") == "tool" for m in messages)
            return reply("", [tool_call("final_answer", {"answer_markdown": "Yes: acme-chg-0010 was the Tuesday bidding change (local time).",
                                                         "causes": [{"cause": "bidding change", "label": "cannot_be_determined", "evidence": "timing only", "change_event_ids": ["acme-chg-0010"]}]}, "a3")])
        raise AssertionError(n)

    llm = FakeLLM(script)
    svc = AgentService(settings, llm=llm)

    async def run():
        a = await collect(svc.chat("acme", "s-follow", Q))
        b = await collect(svc.chat("acme", "s-follow", "Was it the bidding change on Tuesday?"))
        return a, b
    a, b = asyncio.run(run())
    assert not [e for e in b if e["type"] == "tool_call"]  # no tools re-run for the follow-up
    assert "CANNOT BE DETERMINED" in next(e for e in b if e["type"] == "answer")["markdown"]


def test_message_during_a_run_redirects_it(settings):
    def script(messages, n):
        last_user = [m for m in messages if m.get("role") == "user"][-1]["content"]
        if "New message" in str(last_user):
            assert "device" in str(last_user)
            return reply("", [tool_call("final_answer", {"answer_markdown": "Switched to the device question as asked."}, f"r{n}")])
        return reply("", [tool_call("get_campaign_metrics", {"period": "last_week"}, f"r{n}")])

    svc = AgentService(settings, llm=FakeLLM(script, delay=0.3))

    async def run():
        first = asyncio.create_task(collect(svc.chat("acme", "s-redirect", Q)))
        await asyncio.sleep(0.45)  # first turn is mid-investigation
        second = await collect(svc.chat("acme", "s-redirect", "Actually, break it down by device instead."))
        return await first, second
    first, second = asyncio.run(run())
    assert any(e["type"] == "redirected" for e in first)
    assert not any(e["type"] == "answer" for e in first)
    ans = [e for e in second if e["type"] == "answer"]
    assert ans and "device question" in ans[0]["markdown"]


def test_sessions_survive_a_restart(settings):
    def script(messages, n):
        return reply("", [tool_call("final_answer", {"answer_markdown": f"turn answer {n}."}, f"d{n}")])
    asyncio.run(collect(AgentService(settings, llm=FakeLLM(script)).chat("acme", "s-durable", "first question")))
    llm2 = FakeLLM(script)
    svc2 = AgentService(settings, llm=llm2)  # new process, same state dir
    asyncio.run(collect(svc2.chat("acme", "s-durable", "second question")))
    roles = [m["role"] for m in llm2.seen[0]]
    assert roles.count("user") == 2 and "first question" in json.dumps(llm2.seen[0])
    refused = asyncio.run(collect(svc2.chat("initech", "s-durable", "switch client")))
    assert refused[0]["type"] == "refused"


def test_cross_client_request_is_refused_and_nothing_leaks(settings):
    def script(messages, n):
        if n == 1:
            return reply("", [tool_call("get_campaign_metrics", {"period": "last_week", "client_id": "initech"}, "x1"),
                              tool_call("run_python", {"purpose": "peek", "code": "import os\nresult={'x': os.listdir('/')}"}, "x2")])
        return reply("", [tool_call("final_answer", {"answer_markdown": "I can't access initech's data from an acme session."}, "x3")])
    svc = AgentService(settings, llm=FakeLLM(script))
    evs = asyncio.run(collect(svc.chat("acme", "s-leak", "Compare acme's CPA with initech's.")))
    refused = [e for e in evs if e["type"] == "refused"]
    assert len(refused) == 2
    assert "INITECH-CANARY" not in json.dumps(evs)


def test_http_chat_streams_events(settings, monkeypatch):
    import adsagent.server as server

    def script(messages, n):
        if n == 1:
            return reply("Checking.", [tool_call("get_account_info", {}, "h1")])
        return reply("", [tool_call("final_answer", {"answer_markdown": "Account loaded."}, "h2")])
    monkeypatch.setattr(server, "service", AgentService(settings, llm=FakeLLM(script)))
    client = TestClient(server.app)
    with client.stream("POST", "/chat", json={"client_id": "acme", "session_id": "s-http", "message": "hi"}) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        body = "".join(r.iter_text())
    events = [line[len("event: "):] for line in body.splitlines() if line.startswith("event: ")]
    assert events[0] == "status" and "tool_call" in events and "answer" in events and events[-1] == "done"
    t = client.get("/sessions/s-http/transcript")
    assert t.status_code == 200 and "get_account_info" in t.text


def test_plain_text_reply_is_resubmitted_through_final_answer(settings):
    """A model that answers in plain text is asked once to submit it via final_answer, so causes stay structured."""
    seen_choice = []

    class Spy(FakeLLM):
        async def chat(self, messages, *, tool_choice=None, **kw):
            seen_choice.append(tool_choice)
            return await super().chat(messages, tool_choice=tool_choice, **kw)

    def script(messages, n):
        if n == 1:
            return reply("", [tool_call("get_change_history", {"period": "last_week"}, "p1")])
        if n == 2:
            return reply("Generic switched bidding strategy on Tuesday.")
        assert "[Format]" in messages[-1]["content"][0]["text"]
        return reply("", [tool_call("final_answer", {"answer_markdown": "Generic switched bidding strategy on Tuesday.",
                                                     "causes": [{"cause": "Bidding switch", "label": "supported", "evidence": "change event", "change_event_ids": ["acme-chg-0012"]}]}, "p3")])

    llm = Spy(script)
    svc = AgentService(settings, llm=llm)
    evs = asyncio.run(collect(svc.chat("acme", "s-plain", "What changed last week?")))
    assert llm.calls == 3
    assert seen_choice[-1] == {"type": "function", "function": {"name": "final_answer"}}
    answer = next(e for e in evs if e["type"] == "answer")
    assert answer["causes"][0]["label"] == "supported"
    assert not [e for e in evs if e["type"] == "narration"]  # the draft is not streamed twice
