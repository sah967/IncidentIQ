from typing import Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc

from app.tools.base import BaseSafeTool
from app.db.models.telemetry import DeploymentHistory

class DeploymentDiffTool(BaseSafeTool):
    """
    Read-only tool to inspect recent software deployments and git commit diffs.
    """
    name = "inspect_deployments"
    description = (
        "Check recent deployments and code changes for a service. "
        "Returns commit messages, authors, deployment timestamps, and code diff summaries."
    )

    async def _run(
        self,
        db: AsyncSession,
        service_name: str,
        limit: int = 5
    ) -> tuple[str, Dict[str, Any]]:
        stmt = (
            select(DeploymentHistory)
            .where(DeploymentHistory.service_name == service_name)
            .order_by(desc(DeploymentHistory.deployed_at))
            .limit(limit)
        )

        result = await db.execute(stmt)
        deployments = result.scalars().all()

        if not deployments:
            summary = f"No recent deployments found for service '{service_name}'."
            return summary, {"count": 0, "deployments": []}

        items = []
        for d in deployments:
            items.append({
                "version": d.version,
                "commit_sha": d.commit_sha[:8],
                "author": d.author,
                "deployed_at": d.deployed_at.isoformat(),
                "description": d.description,
                "diff_summary": d.diff_summary
            })

        latest = items[0]
        summary = (
            f"Found {len(items)} recent deployment(s) for '{service_name}'. "
            f"Latest: Version {latest['version']} ({latest['commit_sha']}) by {latest['author']} "
            f"deployed at {latest['deployed_at']}. Summary: {latest['description']}"
        )

        return summary, {"count": len(items), "deployments": items}

deployment_tool = DeploymentDiffTool()
