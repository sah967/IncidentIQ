import time
import uuid
from typing import Dict, Any, Optional
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.incident import ToolExecution

class ToolResult(BaseModel):
    """
    Standard envelope returned by every diagnostic tool.
    Ensures uniform structure for the LangGraph agent.
    """
    tool_name: str
    success: bool
    summary: str
    data: Dict[str, Any] = Field(default_factory=dict)
    error: Optional[str] = None
    execution_time_ms: int = 0

class BaseSafeTool:
    """
    Base class for controlled, read-only diagnostic tools.
    Provides safety boundaries and audit logging into the database.
    """
    name: str = "base_tool"
    description: str = "Base safe diagnostic tool"

    async def execute(self, db: AsyncSession, run_id: Optional[uuid.UUID], **kwargs) -> ToolResult:
        """
        Executes the tool with timing and automatic audit logging in PostgreSQL.
        """
        start_time = time.time()
        status = "SUCCESS"
        error_msg = None
        result_data: Dict[str, Any] = {}
        summary = ""

        try:
            summary, result_data = await self._run(db, **kwargs)
            success = True
        except Exception as e:
            success = False
            status = "ERROR"
            error_msg = str(e)
            summary = f"Tool '{self.name}' failed: {error_msg}"

        elapsed_ms = int((time.time() - start_time) * 1000)

        # Audit log into PostgreSQL if an investigation run_id is provided
        if run_id:
            audit = ToolExecution(
                run_id=run_id,
                tool_name=self.name,
                input_arguments=kwargs,
                output_result=result_data if success else {"error": error_msg},
                duration_ms=elapsed_ms,
                status=status
            )
            db.add(audit)
            await db.commit()

        return ToolResult(
            tool_name=self.name,
            success=success,
            summary=summary,
            data=result_data,
            error=error_msg,
            execution_time_ms=elapsed_ms
        )

    async def _run(self, db: AsyncSession, **kwargs) -> tuple[str, Dict[str, Any]]:
        """
        Subclasses implement this method with read-only SELECT queries.
        Must return: (summary_string, detailed_dict)
        """
        raise NotImplementedError
