"""OpenAI-compatible client for the LiteLLM proxy, with a client-side rate limiter, bounded backoff and cost tracking."""
from __future__ import annotations

import asyncio
import os
import random
import time
from collections import deque
from dataclasses import dataclass, field

from openai import APIConnectionError, APIStatusError, AsyncOpenAI, RateLimitError

# USD per token, as reported by the proxy's /model/info for this key. Override with LLM_PRICE_IN / LLM_PRICE_OUT.
PRICES = {
    "claude-opus-5-5": (4e-06, 2e-05),
    "claude-sonnet-5-5": (2e-06, 1e-05),
    "claude-haiku-5-5": (1e-07, 5e-07),
    "gemini-3.8-flash": (7.5e-07, 3.75e-06),
    "gemini-3.1-pro-preview": (2e-06, 1.2e-05),
    "gemini-3.1-flash-lite": (2.5e-07, 1.5e-06),
    "gpt-5.4": (2.5e-06, 1.5e-05),
    "gpt-5-mini": (2.5e-07, 2e-06),
    "gpt-4.1-mini": (4e-07, 1.6e-06),
    "gpt-5.6-luna": (2e-07, 1.2e-06),
}


class BudgetExceeded(Exception):
    pass


@dataclass
class Usage:
    calls: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    usd: float = 0.0

    def add(self, other: "Usage") -> None:
        self.calls += other.calls
        self.prompt_tokens += other.prompt_tokens
        self.completion_tokens += other.completion_tokens
        self.cached_tokens += other.cached_tokens
        self.usd += other.usd

    def to_dict(self) -> dict:
        return {"calls": self.calls, "prompt_tokens": self.prompt_tokens, "completion_tokens": self.completion_tokens,
                "cached_tokens": self.cached_tokens, "usd": round(self.usd, 5)}


class RateLimiter:
    """At most `per_minute` calls in any rolling 60 seconds, shared by every session in the process."""

    def __init__(self, per_minute: int):
        self.per_minute = max(1, per_minute)
        self.calls: deque[float] = deque()
        self.lock = asyncio.Lock()

    async def acquire(self) -> float:
        waited = 0.0
        async with self.lock:
            while True:
                now = time.monotonic()
                while self.calls and now - self.calls[0] >= 60:
                    self.calls.popleft()
                if len(self.calls) < self.per_minute:
                    self.calls.append(now)
                    return waited
                delay = 60 - (now - self.calls[0]) + 0.05
                waited += delay
                await asyncio.sleep(delay)


class LLM:
    def __init__(self, base_url: str | None, api_key: str | None, model: str, calls_per_minute: int = 9):
        if not api_key:
            raise RuntimeError("LLM_API_KEY is not set. Export LLM_BASE_URL, LLM_API_KEY and LLM_MODEL (see README).")
        self.client = AsyncOpenAI(base_url=base_url, api_key=api_key, max_retries=0, timeout=180)
        self.model = model
        self.limiter = RateLimiter(calls_per_minute)
        self.total = Usage()

    def price(self, model: str) -> tuple[float, float]:
        pin, pout = os.environ.get("LLM_PRICE_IN"), os.environ.get("LLM_PRICE_OUT")
        if pin and pout:
            return float(pin), float(pout)
        return PRICES.get(model, (3e-06, 1.5e-05))

    async def chat(self, messages: list[dict], *, tools: list[dict] | None = None, tool_choice=None, model: str | None = None,
                   max_tokens: int = 4096, on_wait=None, extra: dict | None = None):
        model = model or self.model
        attempt = 0
        while True:
            waited = await self.limiter.acquire()
            if waited > 1 and on_wait:
                await on_wait(f"Waited {waited:.0f}s for the LLM rate limit (10 calls/minute)")
            try:
                kwargs = dict(model=model, messages=messages, max_tokens=max_tokens)
                if tools:
                    kwargs["tools"] = tools
                    if tool_choice:
                        kwargs["tool_choice"] = tool_choice
                if extra:
                    kwargs.update(extra)
                resp = await self.client.chat.completions.create(**kwargs)
                usage = self._usage(resp, model)
                self.total.add(usage)
                return resp, usage
            except RateLimitError as e:
                attempt += 1
                if attempt > 3:
                    raise
                retry_after = _retry_after(e) or (8 * attempt + random.random() * 3)
                if on_wait:
                    await on_wait(f"LLM rate-limited; backing off {retry_after:.0f}s (attempt {attempt}/3)")
                await asyncio.sleep(retry_after)
            except (APIConnectionError,) as e:
                attempt += 1
                if attempt > 2:
                    raise
                await asyncio.sleep(3 * attempt)
            except APIStatusError as e:
                if e.status_code >= 500 and attempt < 2:
                    attempt += 1
                    await asyncio.sleep(4 * attempt)
                    continue
                raise

    def _usage(self, resp, model: str) -> Usage:
        u = getattr(resp, "usage", None)
        if not u:
            return Usage(calls=1)
        pt, ct = int(u.prompt_tokens or 0), int(u.completion_tokens or 0)
        cached = 0
        details = getattr(u, "prompt_tokens_details", None)
        if details is not None:
            cached = int(getattr(details, "cached_tokens", 0) or 0)
        pin, pout = self.price(model)
        # Cached prompt tokens are billed at roughly a tenth of the input price on Anthropic models.
        usd = (pt - cached) * pin + cached * pin * 0.1 + ct * pout
        return Usage(calls=1, prompt_tokens=pt, completion_tokens=ct, cached_tokens=cached, usd=usd)


def _retry_after(e: Exception) -> float | None:
    try:
        h = e.response.headers  # type: ignore[attr-defined]
        v = h.get("retry-after") or h.get("Retry-After")
        return float(v) if v else None
    except Exception:
        return None
