import os
from pathlib import Path

import pytest

from adsagent.config import Settings
from adsagent.data.repository import FixtureRepository
from adsagent.figures import FigureRegistry
from adsagent.permissions import AuditLog
from adsagent.tools import Toolbox

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = Path(os.environ.get("FIXTURES_DIR", ROOT / "fixtures")).resolve()


@pytest.fixture
def repo():
    return FixtureRepository(FIXTURES)


@pytest.fixture
def settings(tmp_path):
    return Settings(fixtures_dir=FIXTURES, state_dir=tmp_path / "state", reports_dir=tmp_path / "reports",
                    llm_base_url=None, llm_api_key="test", llm_model="fake-model", web_search="off")


@pytest.fixture
def make_toolbox(repo, tmp_path):
    def _make(client_id: str = "acme") -> Toolbox:
        return Toolbox(repo=repo, scope=repo.scope_for(client_id), registry=FigureRegistry(), results={},
                       audit=AuditLog(tmp_path / "audit.jsonl"), session_id="test", reports_dir=tmp_path / "reports")
    return _make
