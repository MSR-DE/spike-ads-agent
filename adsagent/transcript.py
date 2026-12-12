"""Renders a session's stored events as a readable markdown transcript."""
from __future__ import annotations

import json

from adsagent.store import Store


def render_transcript(store: Store, session_id: str) -> str:
    row = store.get_session(session_id)
    evs = store.events(session_id)
    msgs, _, _ = store.load_state(session_id)
    users = [m["content"] for m in msgs if m.get("role") == "user" and isinstance(m.get("content"), str)
             and not m["content"].startswith(("[Format]", "[Verifier]"))]  # loop-internal nudges are not new turns
    out = [f"# Transcript: session `{session_id}`", "", f"- client: `{row['client_id']}`", f"- model: `{row['model']}`",
           f"- LLM usage: {json.dumps(row.get('usage', {}))}", ""]
    turn = 0
    u_iter = iter(users)
    for ev in evs:
        if ev["turn"] != turn:
            turn = ev["turn"]
            msg = next(u_iter, "")
            out += ["", "---", "", f"## Turn {turn}", "", "**Account manager:** " + msg.split("\n")[-1] if msg.startswith("[New message") else "**Account manager:** " + msg, ""]
        t = ev.get("type")
        if t == "tool_call":
            args = ev.get("args") or {}
            code = args.pop("code", None) if isinstance(args, dict) else None
            out.append(f"- `tool_call` **{ev.get('tool')}** `{json.dumps(args, ensure_ascii=False)}`")
            if code:
                out.append(f"\n```python\n{code}\n```\n")
        elif t == "tool_result":
            flag = " **REFUSED**" if ev.get("refused") else ""
            out.append(f"  - `{ev.get('result_id') or '-'}` {ev.get('summary')} ({ev.get('figures', 0)} figures){flag}")
        elif t == "narration":
            out.append(f"- _agent:_ {ev.get('message')}")
        elif t == "verifier":
            v = ev
            out.append(f"- `verifier` ok={v.get('ok')}, numbers checked={v.get('numbers_checked')}, problems={len(v.get('violations') or [])}")
            for x in v.get("violations") or []:
                out.append(f"  - caught **{x['kind']}**: {x['detail']}" + (f" — in: \"{x['snippet']}\"" if x.get("snippet") else ""))
        elif t == "answer":
            out += ["", "### Answer", "", ev.get("markdown", ""), ""]
        elif t in ("refused", "redirected", "error"):
            out.append(f"- **{t}**: {ev.get('message')}" + (f" → \"{ev.get('new_message')}\"" if ev.get("new_message") else ""))
        elif t == "status":
            out.append(f"- _status:_ {ev.get('message')}")
        elif t == "done":
            out.append(f"- `done` usage {json.dumps(ev.get('usage'))}")
    return "\n".join(out) + "\n"
