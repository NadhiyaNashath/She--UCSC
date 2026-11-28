"""Service-role writer for unlinkable incident-analysis tool audit events."""

import asyncio

from app.agents.incident_analysis.tool_framework import AnalysisToolAuditEvent
from app.core.db import get_admin_client


class AnalysisToolAuditRepository:
    def __init__(self, *, client=None):
        self._client = client

    def _db(self):
        if self._client is None:
            try:
                self._client = get_admin_client()
            except Exception:
                raise RuntimeError("tool_audit_unavailable") from None
        return self._client

    def _append_sync(self, event: AnalysisToolAuditEvent) -> None:
        try:
            record = AnalysisToolAuditEvent.model_validate(event.model_dump(mode="python"))
            self._db().table("incident_analysis_tool_audit").insert(
                record.model_dump(mode="json"),
            ).execute()
        except Exception:
            raise RuntimeError("tool_audit_unavailable") from None

    async def append(self, event: AnalysisToolAuditEvent) -> None:
        await asyncio.to_thread(self._append_sync, event)
