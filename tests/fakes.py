"""A scripted stand-in for the LLM so the agent loop, verifier and server can be tested without API calls."""
from __future__ import annotations

import asyncio
import json
import re
from types import SimpleNamespace
from typing import Callable

from adsagent.llm import Usage


def tool_call(name: str, args: dict, cid: str) -> SimpleNamespace:
    return SimpleNamespace(id=cid, type="function", function=SimpleNamespace(name=name, arguments=json.dumps(args)))


def reply(content: str = "", calls: list | None = None) -> SimpleNamespace:
    msg = SimpleNamespace(content=content, tool_calls=calls or None)
    return SimpleNamespace(choices=[SimpleNamespace(message=msg)], usage=None)


def last_tool_text(messages: list[dict], name_hint: str | None = None) -> str:
    for m in reversed(messages):
        if m.get("role") == "tool":
            c = m["content"]
            return c if isinstance(c, str) else c[0]["text"]
    return ""


def find_fig(text: str, key: str) -> tuple[str, str]:
    """Return (display, id) of the first '"key":"<display> [Fn]"' in a tool result."""
    m = re.search(rf'"{re.escape(key)}":"([^"\[]+) \[(F\d+)\]"', text)
    assert m, f"{key} not found"
    return m.group(1), m.group(2)


class FakeLLM:
    """Each call to chat() runs script(messages, n) -> reply(...). `delay` simulates a slow model call."""

    def __init__(self, script: Callable[[list[dict], int], SimpleNamespace], delay: float = 0.0):
        self.script = script
        self.calls = 0
        self.seen: list[list[dict]] = []
        self.delay = delay
        self.model = "fake-model"
        self.total = Usage()

    async def chat(self, messages, *, tools=None, tool_choice=None, model=None, max_tokens=4096, on_wait=None, extra=None):
        self.calls += 1
        self.seen.append(messages)
        if self.delay:
            await asyncio.sleep(self.delay)
        return self.script(messages, self.calls), Usage(calls=1)
