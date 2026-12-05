from app.tools.log_tool import log_tool, LogInspectionTool
from app.tools.metric_tool import metric_tool, MetricInspectionTool
from app.tools.deployment_tool import deployment_tool, DeploymentDiffTool
from app.tools.base import BaseSafeTool, ToolResult

TOOL_REGISTRY: dict[str, BaseSafeTool] = {
    log_tool.name: log_tool,
    metric_tool.name: metric_tool,
    deployment_tool.name: deployment_tool,
}

def get_tool(name: str) -> BaseSafeTool:
    if name not in TOOL_REGISTRY:
        raise ValueError(f"Unknown diagnostic tool: '{name}'. Available: {list(TOOL_REGISTRY.keys())}")
    return TOOL_REGISTRY[name]

def get_tool_descriptions() -> str:
    """
    Returns a formatted string describing all available diagnostic tools for LLM prompts.
    """
    lines = []
    for tool in TOOL_REGISTRY.values():
        lines.append(f"- **{tool.name}**: {tool.description}")
    return "\n".join(lines)

__all__ = [
    "TOOL_REGISTRY",
    "get_tool",
    "get_tool_descriptions",
    "log_tool",
    "metric_tool",
    "deployment_tool",
    "BaseSafeTool",
    "ToolResult",
]
