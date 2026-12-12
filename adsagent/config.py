"""All configuration comes from environment variables, so the same code runs on any data directory or model."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env(name: str, default: str | None = None) -> str | None:
    value = os.environ.get(name)
    return value if value not in (None, "") else default


@dataclass(frozen=True)
class Settings:
    fixtures_dir: Path = field(default_factory=lambda: Path(_env("FIXTURES_DIR", "./fixtures")).resolve())
    state_dir: Path = field(default_factory=lambda: Path(_env("STATE_DIR", "./var")).resolve())
    reports_dir: Path = field(default_factory=lambda: Path(_env("REPORTS_DIR", "./reports")).resolve())
    llm_base_url: str | None = field(default_factory=lambda: _env("LLM_BASE_URL"))
    llm_api_key: str | None = field(default_factory=lambda: _env("LLM_API_KEY"))
    # Main model for investigation; a cheaper one can be used for web-search summaries.
    llm_model: str = field(default_factory=lambda: _env("LLM_MODEL", "claude-sonnet-5-5"))
    llm_search_model: str = field(default_factory=lambda: _env("LLM_SEARCH_MODEL", "claude-haiku-5-5"))
    # Guards against runaway spend and the proxy's 10 calls/minute limit.
    llm_calls_per_minute: int = field(default_factory=lambda: int(_env("LLM_CALLS_PER_MINUTE", "9")))
    max_steps_per_turn: int = field(default_factory=lambda: int(_env("MAX_STEPS_PER_TURN", "14")))
    max_usd_per_session: float = field(default_factory=lambda: float(_env("MAX_USD_PER_SESSION", "1.50")))
    sandbox_timeout_s: int = field(default_factory=lambda: int(_env("SANDBOX_TIMEOUT_S", "20")))
    web_search: str = field(default_factory=lambda: _env("WEB_SEARCH", "llm"))  # llm | off
    port: int = field(default_factory=lambda: int(_env("PORT", "8080")))


def load_dotenv(path: str = ".env") -> None:
    """Minimal .env loader (KEY=VALUE lines); real environment variables win."""
    p = Path(path)
    if not p.is_file():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def get_settings() -> Settings:
    load_dotenv()
    return Settings()
