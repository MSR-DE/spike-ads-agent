"""Client scoping. Every tool call is checked here, in code, against the client bound to the session.

The model never chooses which client's data it reads: the toolbox is built for one client and refuses
any argument that names another client, Ads customer ID or GA4 property.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


class PermissionDenied(Exception):
    """Raised when a request reaches outside the session's client."""

    def __init__(self, message: str, *, requested: str | None = None, tool: str | None = None):
        super().__init__(message)
        self.requested = requested
        self.tool = tool


def _digits(value: str | None) -> str:
    return re.sub(r"\D", "", value or "")


def _norm(value: str | None) -> str:
    return (value or "").strip().lower()


def valid_client_id(client_id: str) -> bool:
    return bool(CLIENT_ID_RE.match(client_id or "")) and ".." not in client_id


@dataclass(frozen=True)
class ClientScope:
    client_id: str
    google_ads_customer_id: str | None = None
    ga4_property: str | None = None

    def check(
        self,
        *,
        tool: str,
        client_id: str | None = None,
        customer_id: str | None = None,
        ga4_property: str | None = None,
    ) -> None:
        if client_id not in (None, "") and _norm(client_id) != _norm(self.client_id):
            raise PermissionDenied(
                f"Refused: this session is scoped to client '{self.client_id}'. "
                f"Tool '{tool}' was asked for client '{client_id}'.",
                requested=str(client_id),
                tool=tool,
            )
        if customer_id not in (None, "") and _digits(customer_id) != _digits(self.google_ads_customer_id):
            raise PermissionDenied(
                f"Refused: Google Ads customer ID '{customer_id}' does not belong to client '{self.client_id}'.",
                requested=str(customer_id),
                tool=tool,
            )
        if ga4_property not in (None, ""):
            want = _digits(self.ga4_property)
            if _digits(ga4_property) != want:
                raise PermissionDenied(
                    f"Refused: GA4 property '{ga4_property}' does not belong to client '{self.client_id}'.",
                    requested=str(ga4_property),
                    tool=tool,
                )


class AuditLog:
    """Append-only log of every permission decision that refused something."""

    def __init__(self, path: Path | None):
        self.path = path

    def record(self, event: dict) -> None:
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        event = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **event}
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(event) + "\n")


AuditHook = Callable[[dict], None]
