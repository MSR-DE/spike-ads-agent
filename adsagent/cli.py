"""Terminal chat. In-process by default; --server http://localhost:8080 talks to a running server instead.

  python -m adsagent.cli --client acme --session s-1                 # interactive
  python -m adsagent.cli --client acme --session s-1 -m "question" -m "follow-up" --save transcripts/acme.md
"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

import httpx

from adsagent.config import get_settings

COLORS = {"tool_call": "\033[36m", "tool_result": "\033[2m", "narration": "\033[33m", "verifier": "\033[35m",
          "refused": "\033[31m", "redirected": "\033[31m", "error": "\033[31m", "status": "\033[2m"}
RESET = "\033[0m"


def show(ev: dict, color: bool) -> None:
    t = ev.get("type")
    c = COLORS.get(t, "") if color else ""
    r = RESET if color and c else ""
    if t == "answer":
        print("\n" + ev.get("markdown", "") + "\n", flush=True)
    elif t == "tool_call":
        args = {k: v for k, v in (ev.get("args") or {}).items() if k != "code"}
        print(f"{c}  -> {ev.get('tool')} {json.dumps(args, ensure_ascii=False)[:220]}{r}", flush=True)
        if "code" in (ev.get("args") or {}):
            print(f"{c}{ev['args']['code']}{r}", flush=True)
    elif t == "tool_result":
        print(f"{c}     {ev.get('result_id') or ''} {ev.get('summary')}{r}", flush=True)
    elif t == "narration":
        print(f"{c}  {ev.get('message')}{r}", flush=True)
    elif t == "verifier":
        v = ev
        print(f"{c}  [verifier] ok={v.get('ok')} checked={v.get('numbers_checked')} problems={len(v.get('violations') or [])}{r}", flush=True)
        for x in v.get("violations") or []:
            print(f"{c}     caught {x['kind']}: {x['detail'][:200]}{r}", flush=True)
    elif t == "done":
        print(f"{c}  [done] session cost ${ev.get('session_usd_total', 0)}{r}", flush=True)
    elif t == "thinking":
        pass
    else:
        print(f"{c}  [{t}] {ev.get('message', '')}{r}", flush=True)


async def run_local(client: str, session: str, messages: list[str], color: bool, save: str | None) -> None:
    from adsagent.agent import AgentService
    from adsagent.transcript import render_transcript
    svc = AgentService(get_settings())
    interactive = not messages
    while True:
        if interactive:
            try:
                msg = input(f"\n[{client}/{session}] you> ").strip()
            except EOFError:
                break
            if not msg or msg in ("exit", "quit"):
                break
        else:
            if not messages:
                break
            msg = messages.pop(0)
            print(f"\n[{client}/{session}] you> {msg}", flush=True)
        async for ev in svc.chat(client, session, msg):
            show(ev, color)
    if save:
        Path(save).parent.mkdir(parents=True, exist_ok=True)
        Path(save).write_text(render_transcript(svc.store, session), encoding="utf-8")
        print(f"Saved transcript to {save}")


def run_remote(server: str, client: str, session: str, messages: list[str], color: bool) -> None:
    interactive = not messages
    with httpx.Client(timeout=None) as http:
        while True:
            if interactive:
                try:
                    msg = input(f"\n[{client}/{session}] you> ").strip()
                except EOFError:
                    break
                if not msg or msg in ("exit", "quit"):
                    break
            else:
                if not messages:
                    break
                msg = messages.pop(0)
                print(f"\n[{client}/{session}] you> {msg}", flush=True)
            with http.stream("POST", f"{server.rstrip('/')}/chat", json={"client_id": client, "session_id": session, "message": msg, "format": "ndjson"}) as resp:
                for line in resp.iter_lines():
                    if line.strip():
                        show(json.loads(line), color)


def main() -> None:
    ap = argparse.ArgumentParser(description="Chat with the ads investigation agent")
    ap.add_argument("--client", required=True)
    ap.add_argument("--session", required=True)
    ap.add_argument("-m", "--message", action="append", default=[], help="Send this message (repeat for follow-ups). Omit for interactive mode.")
    ap.add_argument("--server", help="Use a running server, e.g. http://localhost:8080")
    ap.add_argument("--save", help="Save the transcript (markdown) here after the run (local mode)")
    ap.add_argument("--no-color", action="store_true")
    a = ap.parse_args()
    if hasattr(sys.stdout, "reconfigure"):  # Windows consoles and redirected output default to a legacy code page
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    color = sys.stdout.isatty() and not a.no_color
    if a.server:
        run_remote(a.server, a.client, a.session, list(a.message), color)
    else:
        asyncio.run(run_local(a.client, a.session, list(a.message), color, a.save))


if __name__ == "__main__":
    main()
