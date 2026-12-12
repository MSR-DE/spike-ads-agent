"""The only code that reads client data. Swap this class to point the agent at the real Ads / GA4 APIs.

A repository hands out a `ClientData` object for exactly one client; that object can only open files
inside that client's folder, and checks each file's embedded client_id.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from adsagent.permissions import ClientScope, PermissionDenied, valid_client_id

FILES = {
    "meta": "meta.json",
    "ads_campaign_daily": "ads_campaign_daily.json",
    "ads_keyword_daily": "ads_keyword_daily.json",
    "ads_change_history": "ads_change_history.json",
    "ga4_source_medium": "ga4_source_medium.json",
    "ga4_landing_page": "ga4_landing_page.json",
}


class ClientNotFound(Exception):
    pass


class FixtureRepository:
    def __init__(self, root: Path):
        self.root = Path(root).resolve()

    def list_clients(self) -> list[str]:
        if not self.root.is_dir():
            return []
        return sorted(p.name for p in self.root.iterdir() if p.is_dir() and (p / FILES["meta"]).exists())

    def _client_dir(self, client_id: str) -> Path:
        if not valid_client_id(client_id):
            raise PermissionDenied(f"Refused: '{client_id}' is not a valid client id.", requested=client_id)
        path = (self.root / client_id).resolve()
        if path.parent != self.root:
            raise PermissionDenied(f"Refused: '{client_id}' resolves outside the data directory.", requested=client_id)
        if not (path / FILES["meta"]).exists():
            raise ClientNotFound(f"No data for client '{client_id}' in {self.root}")
        return path

    def load_meta(self, client_id: str) -> dict:
        path = self._client_dir(client_id) / FILES["meta"]
        meta = json.loads(path.read_text(encoding="utf-8"))
        if str(meta.get("client_id", client_id)) != client_id:
            raise PermissionDenied(
                f"Refused: meta.json in folder '{client_id}' declares client '{meta.get('client_id')}'.",
                requested=client_id,
            )
        return meta

    def scope_for(self, client_id: str) -> ClientScope:
        meta = self.load_meta(client_id)
        return ClientScope(
            client_id=client_id,
            google_ads_customer_id=meta.get("google_ads_customer_id"),
            ga4_property=meta.get("ga4_property"),
        )

    def open_client(self, scope: ClientScope) -> "ClientData":
        return ClientData(scope=scope, folder=self._client_dir(scope.client_id))


@dataclass
class ClientData:
    scope: ClientScope
    folder: Path
    _cache: dict[str, Any] = field(default_factory=dict)

    def _load(self, name: str) -> dict:
        if name not in FILES:
            raise KeyError(name)
        if name not in self._cache:
            path = (self.folder / FILES[name]).resolve()
            if path.parent != self.folder:
                raise PermissionDenied("Refused: path escapes the client folder.")
            doc = json.loads(path.read_text(encoding="utf-8"))
            declared = doc.get("client_id")
            if declared is not None and str(declared) != self.scope.client_id:
                raise PermissionDenied(
                    f"Refused: {FILES[name]} declares client '{declared}', session is '{self.scope.client_id}'."
                )
            self._cache[name] = doc
        return self._cache[name]

    @property
    def meta(self) -> dict:
        return self._load("meta")

    def rows(self, name: str) -> list[dict]:
        return list(self._load(name).get("rows", []))

    def file_path(self, name: str) -> Path:
        return self.folder / FILES[name]
