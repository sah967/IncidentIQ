from typing import Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, desc

from app.tools.base import BaseSafeTool
from app.db.models.telemetry import ServiceLog

class LogInspectionTool(BaseSafeTool):
    """
    Read-only tool to inspect application logs for errors, exceptions, and specific keywords.
    """
    name = "inspect_logs"
    description = (
        "Search application logs for a given service. Allows filtering by log level (e.g. ERROR, WARN) "
        "and searching for error messages or keywords (e.g. 'timeout', 'FATAL', 'connection')."
    )

    async def _run(
        self,
        db: AsyncSession,
        service_name: str,
        level: Optional[str] = None,
        keyword: Optional[str] = None,
        limit: int = 15
    ) -> tuple[str, Dict[str, Any]]:
        stmt = select(ServiceLog).where(ServiceLog.service_name == service_name)

        if level:
            stmt = stmt.where(ServiceLog.level == level.upper())
        if keyword:
            stmt = stmt.where(ServiceLog.message.ilike(f"%{keyword}%"))

        stmt = stmt.order_by(desc(ServiceLog.timestamp)).limit(limit)

        result = await db.execute(stmt)
        logs = result.scalars().all()

        if not logs:
            summary = f"No logs found for service '{service_name}' matching filters (level={level}, keyword={keyword})."
            return summary, {"count": 0, "logs": []}

        log_entries = []
        for log in logs:
            log_entries.append({
                "timestamp": log.timestamp.isoformat(),
                "level": log.level,
                "message": log.message,
                "metadata": log.log_metadata
            })

        summary = (
            f"Found {len(logs)} log entries for service '{service_name}' "
            f"(showing latest {len(logs)} entries, latest level: {logs[0].level})."
        )
        return summary, {"count": len(logs), "logs": log_entries}

log_tool = LogInspectionTool()
