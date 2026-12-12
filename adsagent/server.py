"""HTTP API. POST /chat streams the reply as the agent works.

Request: {"client_id": "acme", "session_id": "s-123", "message": "...", "format": "sse" | "ndjson" | "text"}
Default format is Server-Sent Events (event: <type> / data: <json>). "text" streams readable lines for curl.
"""
from __future__ import annotations

import json
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from adsagent.agent import AgentService
from adsagent.config import get_settings
from adsagent.transcript import render_transcript

settings = get_settings()
service = AgentService(settings)
app = FastAPI(title="Ads investigation agent", version="1.0")
WEB = Path(__file__).parent / "web"


class ChatRequest(BaseModel):
    client_id: str = Field(..., min_length=1, max_length=64)
    session_id: str = Field(..., min_length=1, max_length=128)
    message: str = Field(..., min_length=1, max_length=8000)
    format: str = "sse"


def _text_line(ev: dict) -> str:
    t = ev.get("type")
    if t == "answer":
        return "\n" + ev.get("markdown", "") + "\n"
    if t == "tool_call":
        args = {k: v for k, v in (ev.get("args") or {}).items() if k != "code"}
        return f"[tool] {ev.get('tool')} {json.dumps(args, ensure_ascii=False)[:300]}\n"
    if t == "tool_result":
        return f"[result {ev.get('result_id') or ''}] {ev.get('summary')}\n"
    if t == "verifier":
        return f"[verifier] ok={ev.get('ok')} numbers_checked={ev.get('numbers_checked')} problems={len(ev.get('violations') or [])}\n"
    if t == "done":
        return f"[done] session cost so far ${ev.get('session_usd_total', 0)}\n"
    return f"[{t}] {ev.get('message', '')}\n"


@app.post("/chat")
async def chat(req: ChatRequest):
    fmt = req.format.lower()

    async def gen():
        async for ev in service.chat(req.client_id, req.session_id, req.message):
            if fmt == "ndjson":
                yield json.dumps(ev, ensure_ascii=False) + "\n"
            elif fmt == "text":
                yield _text_line(ev)
            else:
                yield f"event: {ev.get('type')}\ndata: {json.dumps(ev, ensure_ascii=False)}\n\n"

    media = {"ndjson": "application/x-ndjson", "text": "text/plain; charset=utf-8"}.get(fmt, "text/event-stream")
    return StreamingResponse(gen(), media_type=media, headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.get("/health")
async def health():
    return {"ok": True, "fixtures_dir": str(settings.fixtures_dir), "clients": service.repo.list_clients(), "model": settings.llm_model}


@app.get("/sessions/{session_id}/transcript", response_class=PlainTextResponse)
async def transcript(session_id: str):
    row = service.store.get_session(session_id)
    if not row:
        raise HTTPException(404, "unknown session")
    return render_transcript(service.store, session_id)


@app.get("/sessions/{session_id}/figures/{figure_id}")
async def figure(session_id: str, figure_id: str):
    row = service.store.get_session(session_id)
    if not row:
        raise HTTPException(404, "unknown session")
    _, figs, _ = service.store.load_state(session_id)
    if figure_id not in figs:
        raise HTTPException(404, "unknown figure")
    return JSONResponse(figs[figure_id])


@app.get("/")
async def index():
    return FileResponse(WEB / "index.html")


def main() -> None:
    import uvicorn
    uvicorn.run("adsagent.server:app", host="0.0.0.0", port=settings.port, log_level="info")


if __name__ == "__main__":
    main()
