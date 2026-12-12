"""Agent loop and session service.

One Session = one client + one conversation. The loop is a plain tool-calling loop:
model -> tool calls -> tool results -> ... -> final_answer (verified in code) -> rendered answer.
Events stream out as the agent works. A message that arrives while a turn is running redirects it at the
next step boundary instead of starting a parallel run.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, AsyncIterator

from adsagent.config import Settings
from adsagent.data.repository import ClientNotFound, FixtureRepository
from adsagent.figures import Figure, FigureRegistry
from adsagent.llm import LLM, Usage
from adsagent.permissions import AuditLog, PermissionDenied, valid_client_id
from adsagent.prompts import SYSTEM
from adsagent.render import render_answer
from adsagent.store import Store
from adsagent.tools import Toolbox
from adsagent.verifier import redact_unverified

MAX_FINAL_ATTEMPTS = 3
_END = object()
FORMAT_NUDGE = ("[Format] Submit that reply through the final_answer tool: the same text in answer_markdown (every number cited as [Fn]), "
                "causes with label, change_event_ids and figure_ids, contribution_check with figure IDs, and gaps. Do not change any number.")


@dataclass
class Session:
    id: str
    client_id: str
    toolbox: Toolbox
    messages: list[dict]
    usage: Usage = field(default_factory=Usage)
    running: bool = False
    channel: asyncio.Queue | None = None
    pending: list[tuple[str, asyncio.Queue]] = field(default_factory=list)
    turn: int = 0
    seq: int = 0
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)


class AgentService:
    def __init__(self, settings: Settings, llm: LLM | None = None):
        self.settings = settings
        self.repo = FixtureRepository(settings.fixtures_dir)
        self.store = Store(settings.state_dir / "sessions.db")
        self.audit = AuditLog(settings.state_dir / "permission_audit.jsonl")
        self._llm = llm
        self.sessions: dict[str, Session] = {}

    @property
    def llm(self) -> LLM:
        if self._llm is None:
            s = self.settings
            self._llm = LLM(s.llm_base_url, s.llm_api_key, s.llm_model, s.llm_calls_per_minute)
        return self._llm

    # ------------------------------------------------------------------ sessions
    def _web_search(self, query: str) -> dict:
        if self.settings.web_search == "off":
            return {"error": "web search disabled"}
        return asyncio.run_coroutine_threadsafe(self._web_search_async(query), self._loop).result(timeout=120)

    async def _web_search_async(self, query: str) -> dict:
        prompt = ("Search the web and answer briefly for a marketing analyst. Return JSON only: "
                  '{"findings":[{"finding":"one sentence","url":"source url","date":"publication date if known"}],"none_found":true|false}. '
                  f"Query: {query}")
        try:
            resp, usage = await self.llm.chat([{"role": "user", "content": prompt}], model=self.settings.llm_search_model, max_tokens=700,
                                              extra={"web_search_options": {"search_context_size": "low"}})
            self._search_usage = usage
            text = resp.choices[0].message.content or ""
            m = re.search(r"\{.*\}", text, re.S)
            data = json.loads(m.group(0)) if m else {"findings": [{"finding": text[:500], "url": None}]}
            data["query"] = query
            data["provider"] = f"{self.settings.llm_search_model} web search via LLM proxy"
            return data
        except Exception as e:  # web context is optional; never fail the investigation over it
            return {"query": query, "error": f"web search unavailable: {type(e).__name__}"}

    def get_or_create(self, client_id: str, session_id: str) -> Session:
        if not valid_client_id(client_id):
            raise PermissionDenied(f"Refused: '{client_id}' is not a valid client id.", requested=client_id)
        if session_id in self.sessions:
            s = self.sessions[session_id]
            if s.client_id != client_id:
                raise PermissionDenied(f"Refused: session '{session_id}' belongs to client '{s.client_id}', not '{client_id}'. Start a new session for another client.",
                                       requested=client_id)
            return s
        row = self.store.get_session(session_id)
        if row and row["client_id"] != client_id:
            raise PermissionDenied(f"Refused: session '{session_id}' belongs to client '{row['client_id']}', not '{client_id}'. Start a new session for another client.",
                                   requested=client_id)
        if client_id not in self.repo.list_clients():
            raise ClientNotFound(f"No data for client '{client_id}'.")
        scope = self.repo.scope_for(client_id)
        msgs, figs, results = (self.store.load_state(session_id) if row else ([], {}, {}))
        meta = self.repo.load_meta(client_id)
        registry = FigureRegistry(meta.get("currency", "USD"), {k: Figure.from_dict(v) for k, v in figs.items()})
        tb = Toolbox(repo=self.repo, scope=scope, registry=registry, results=results, audit=self.audit, session_id=session_id,
                     reports_dir=self.settings.reports_dir, sandbox_timeout_s=self.settings.sandbox_timeout_s, web_search_fn=self._web_search)
        if not row:
            self.store.create_session(session_id, client_id, self.settings.llm_model)
        sess = Session(id=session_id, client_id=client_id, toolbox=tb, messages=msgs, turn=self.store.max_turn(session_id))
        if row:
            sess.usage = Usage(**{k: v for k, v in row["usage"].items() if k in Usage.__dataclass_fields__})
        self.sessions[session_id] = sess
        return sess

    def system_prompt(self, s: Session) -> str:
        tb = s.toolbox
        meta = tb.data.meta
        lw, wb = tb.periods.get("last_week"), tb.periods.get("week_before")
        return SYSTEM.format(
            client_id=s.client_id, client_name=meta.get("client_name"), customer_id=meta.get("google_ads_customer_id"),
            ga4_property=meta.get("ga4_property"), currency=tb.currency, data_start=tb.data_start, data_end=tb.data_end,
            timezone=tb.tz, last_week=f"{lw.start}..{lw.end}" if lw else "n/a", week_before=f"{wb.start}..{wb.end}" if wb else "n/a",
        )

    # ------------------------------------------------------------------ public entry point
    async def chat(self, client_id: str, session_id: str, message: str) -> AsyncIterator[dict]:
        """Yields events for this message. If a turn is already running in the session, the message redirects it."""
        self._loop = asyncio.get_running_loop()
        try:
            s = self.get_or_create(client_id, session_id)
        except PermissionDenied as e:
            self.audit.record({"session_id": session_id, "client_id": client_id, "tool": "chat", "requested": e.requested, "decision": "refused", "reason": str(e)})
            yield {"type": "refused", "message": str(e)}
            yield {"type": "answer", "markdown": f"**Refused.** {e}"}
            yield {"type": "done"}
            return
        except ClientNotFound as e:
            yield {"type": "error", "message": str(e)}
            yield {"type": "done"}
            return
        q: asyncio.Queue = asyncio.Queue()
        async with s.lock:
            if s.running:
                s.pending.append((message, q))
                await q.put({"type": "status", "message": "A turn is already running in this session: your message will redirect it at the next step."})
            else:
                s.running = True
                s.channel = q
                s.messages.append({"role": "user", "content": message})
                s.turn += 1
                s.seq = 0
                asyncio.create_task(self._run(s))
        while True:
            ev = await q.get()
            if ev is _END:
                break
            yield ev

    async def _emit(self, s: Session, ev: dict) -> None:
        s.seq += 1
        ev = {"session_id": s.id, "turn": s.turn, **ev}
        self.store.add_event(s.id, s.turn, s.seq, ev)
        if s.channel is not None:
            await s.channel.put(ev)

    async def _absorb_pending(self, s: Session) -> None:
        async with s.lock:
            pending, s.pending = s.pending, []
        for msg, q in pending:
            await self._emit(s, {"type": "redirected", "message": "A new message arrived; continuing in the newer request's stream.", "new_message": msg})
            if s.channel is not None:
                await s.channel.put(_END)
            s.channel = q
            s.messages.append({"role": "user", "content": f"[New message from the account manager while you were working. It takes priority; adjust or redirect your work.]\n{msg}"})
            await self._emit(s, {"type": "status", "message": f"Redirected by new message: {msg[:200]}"})

    def _persist(self, s: Session) -> None:
        self.store.save_state(s.id, s.messages, {k: f.to_dict() for k, f in s.toolbox.registry.figures.items()}, s.toolbox.results, s.usage.to_dict())

    async def _run(self, s: Session) -> None:
        try:
            await self._emit(s, {"type": "status", "message": f"Working on client '{s.client_id}' (session {s.id})"})
            while True:
                await self._turn(s)
                async with s.lock:
                    if not s.pending:
                        s.running = False
                        break
                await self._absorb_pending(s)
                s.turn += 1
        except Exception as e:  # surface, never hang the stream
            await self._emit(s, {"type": "error", "message": f"{type(e).__name__}: {e}"})
            async with s.lock:
                s.running = False
        finally:
            self._persist(s)
            await self._emit(s, {"type": "done", "usage": s.usage.to_dict(), "session_usd_total": round(s.usage.usd, 4)})
            if s.channel is not None:
                await s.channel.put(_END)
                s.channel = None

    async def _turn(self, s: Session) -> None:
        tb = s.toolbox
        tb.final_attempts = 0
        tools = tb.specs()
        last_rejection = None
        force_next = False  # set when the model replied in plain text: next call must submit it via final_answer
        for step in range(self.settings.max_steps_per_turn + MAX_FINAL_ATTEMPTS + 1):
            await self._absorb_pending(s)
            over_budget = s.usage.usd >= self.settings.max_usd_per_session
            force_final = step >= self.settings.max_steps_per_turn or over_budget or force_next
            force_next = False
            if force_final and step == self.settings.max_steps_per_turn:
                await self._emit(s, {"type": "status", "message": "Step limit reached: asking for the final answer with the evidence gathered so far."})
            if over_budget:
                await self._emit(s, {"type": "status", "message": f"Session cost cap (${self.settings.max_usd_per_session}) reached: finishing with evidence gathered so far."})
            messages = [{"role": "system", "content": [{"type": "text", "text": self.system_prompt(s), "cache_control": {"type": "ephemeral"}}]}] + _cacheable(s.messages)
            await self._emit(s, {"type": "thinking", "message": f"Step {step + 1}: asking {self.llm.model}"})

            async def on_wait(msg: str) -> None:
                await self._emit(s, {"type": "status", "message": msg})

            resp, usage = await self.llm.chat(messages, tools=tools, on_wait=on_wait,
                                              tool_choice={"type": "function", "function": {"name": "final_answer"}} if force_final else None)
            s.usage.add(usage)
            if getattr(self, "_search_usage", None):
                s.usage.add(self._search_usage)
                self._search_usage = None
            msg = resp.choices[0].message
            model_msg: dict[str, Any] = {"role": "assistant", "content": msg.content or ""}
            if msg.tool_calls:
                model_msg["tool_calls"] = [{"id": tc.id, "type": "function", "function": {"name": tc.function.name, "arguments": tc.function.arguments or "{}"}} for tc in msg.tool_calls]
            s.messages.append(model_msg)
            has_final = any(tc.function.name == "final_answer" for tc in (msg.tool_calls or []))
            if msg.content and msg.content.strip() and msg.tool_calls and not has_final:
                await self._emit(s, {"type": "narration", "message": msg.content.strip()})
            if not msg.tool_calls and not force_final and (msg.content or "").strip():
                # Plain-text reply: ask for it once more through final_answer, so causes, labels and the
                # contribution check arrive as structured fields the verifier can check.
                s.messages.append({"role": "user", "content": FORMAT_NUDGE})
                await self._emit(s, {"type": "status", "message": "Submitting the draft answer for verification"})
                force_next = True
                continue
            if not msg.tool_calls:
                # Plain-text reply even when final_answer was required: verify it like a final answer.
                calls = [("auto-final", "final_answer", {"answer_markdown": msg.content or ""})]
            else:
                calls = []
                for tc in msg.tool_calls:
                    try:
                        args = json.loads(tc.function.arguments or "{}")
                    except json.JSONDecodeError:
                        args = {"__invalid_json__": tc.function.arguments}
                    if tc.function.name == "final_answer" and not str(args.get("answer_markdown") or "").strip() and (msg.content or "").strip():
                        args["answer_markdown"] = msg.content.strip()
                    calls.append((tc.id, tc.function.name, args))
            final = None
            for call_id, name, args in calls:
                if name != "final_answer":
                    await self._emit(s, {"type": "tool_call", "tool": name, "args": _short_args(args)})
                if "__invalid_json__" in args:
                    text = json.dumps({"error": "BAD_REQUEST", "message": "Tool arguments were not valid JSON."})
                    res = None
                else:
                    res = await asyncio.to_thread(tb.call, name, args)
                    text = res.text
                if res is not None and name != "final_answer":
                    await self._emit(s, {"type": "tool_result", "tool": name, "result_id": res.result_id, "summary": res.summary,
                                         "figures": len(res.figure_ids), "refused": res.refused, "error": bool(res.error)})
                    if res.refused:
                        await self._emit(s, {"type": "refused", "tool": name, "message": res.error})
                if call_id == "auto-final":
                    if res and res.final and res.final["rejected"]:
                        s.messages.append({"role": "user", "content": "[Verifier] " + text + "\nCall final_answer with every number cited as [Fn]."})
                else:
                    s.messages.append({"role": "tool", "tool_call_id": call_id, "content": text})
                if res is not None and res.final is not None:
                    final = res.final
            self._persist(s)
            if final is None:
                continue
            rep = final["report"]
            await self._emit(s, {"type": "verifier", **rep.to_dict()})
            if not final["rejected"]:
                md = render_answer(final["args"], rep, tb.registry, tb.results, s.client_id)
                await self._emit(s, {"type": "answer", "markdown": md, "causes": final["args"].get("causes") or [], "verifier": rep.to_dict()})
                return
            last_rejection = final
            if tb.final_attempts >= MAX_FINAL_ATTEMPTS:
                break
        # Repair attempts exhausted: show the last draft with unverifiable numbers removed, and say so.
        if last_rejection:
            args = dict(last_rejection["args"])
            rep = last_rejection["report"]
            args["answer_markdown"] = redact_unverified(str(args.get("answer_markdown", "")), rep)
            args.setdefault("gaps", []).append("The verifier could not match some numbers in the draft to tool output; they were removed. See the verifier event for details.")
            md = render_answer(args, rep, tb.registry, tb.results, s.client_id)
            await self._emit(s, {"type": "answer", "markdown": md, "verifier": rep.to_dict(), "redacted": True})
        else:
            await self._emit(s, {"type": "answer", "markdown": "I could not finish this investigation within the step limit. Please narrow the question.", "verifier": None})


def _short_args(args: dict) -> dict:
    out = {}
    for k, v in args.items():
        if k == "code":
            out[k] = v if len(v) < 1200 else v[:1200] + "\n# ... (truncated in stream; full code in transcript)"
        else:
            out[k] = v
    return out


def _cacheable(messages: list[dict]) -> list[dict]:
    """Mark the conversation prefix as cacheable (prompt caching, passed through by the proxy)."""
    if not messages:
        return messages
    out = [dict(m) for m in messages]
    # Put a cache breakpoint on the last message that has plain-string content.
    for m in reversed(out):
        if isinstance(m.get("content"), str) and m["content"] and m.get("role") in ("user", "tool"):
            m["content"] = [{"type": "text", "text": m["content"], "cache_control": {"type": "ephemeral"}}]
            break
    return out
