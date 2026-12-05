from typing import Dict, Any, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc

from app.tools.base import BaseSafeTool
from app.db.models.telemetry import ServiceMetric

class MetricInspectionTool(BaseSafeTool):
    """
    Read-only tool to inspect time-series metrics (CPU, Memory, DB Connections, Latency, Error Rates).
    """
    name = "inspect_metrics"
    description = (
        "Retrieve time-series metric data for a service. "
        "Useful metric names: 'active_db_connections', 'cpu_percent', 'memory_mb', "
        "'5xx_error_rate', 'latency_ms', 'circuit_breaker_state', 'kafka_consumer_lag', 'disk_usage_percent'."
    )

    async def _run(
        self,
        db: AsyncSession,
        service_name: str,
        metric_name: str,
        limit: int = 30
    ) -> tuple[str, Dict[str, Any]]:
        stmt = (
            select(ServiceMetric)
            .where(
                ServiceMetric.service_name == service_name,
                ServiceMetric.metric_name == metric_name
            )
            .order_by(desc(ServiceMetric.timestamp))
            .limit(limit)
        )

        result = await db.execute(stmt)
        data_points = result.scalars().all()

        if not data_points:
            summary = f"No metric records found for service '{service_name}' with metric '{metric_name}'."
            return summary, {"count": 0, "values": []}

        values = [dp.value for dp in data_points]
        min_val = round(min(values), 2)
        max_val = round(max(values), 2)
        avg_val = round(sum(values) / len(values), 2)
        latest_val = round(values[0], 2)

        # Basic SRE threshold checks
        anomaly_detected = False
        anomaly_detail = ""
        if "connection" in metric_name and max_val >= 80:
            anomaly_detected = True
            anomaly_detail = f"CRITICAL: Connection saturation observed (Peak: {max_val})"
        elif "cpu" in metric_name and max_val >= 85:
            anomaly_detected = True
            anomaly_detail = f"HIGH CPU SPIKE: Utilization reached {max_val}%"
        elif "memory" in metric_name and max_val >= 3000:
            anomaly_detected = True
            anomaly_detail = f"HIGH MEMORY PRESSURE: Memory usage climbed to {max_val} MB"
        elif "latency" in metric_name and max_val >= 1000:
            anomaly_detected = True
            anomaly_detail = f"HIGH LATENCY SPIKE: Peak latency reached {max_val} ms"
        elif "circuit_breaker" in metric_name and max_val >= 1:
            anomaly_detected = True
            anomaly_detail = "CIRCUIT BREAKER OPEN: Downstream dependency circuit tripped"
        elif "lag" in metric_name and max_val >= 1000:
            anomaly_detected = True
            anomaly_detail = f"CRITICAL CONSUMER LAG: Queue backlog reached {max_val} messages"
        elif "disk" in metric_name and max_val >= 85:
            anomaly_detected = True
            anomaly_detail = f"HIGH DISK USAGE: Volume utilization reached {max_val}%"
        elif "error" in metric_name and max_val >= 5:
            anomaly_detected = True
            anomaly_detail = f"ELEVATED ERROR RATE: Error rate peaked at {max_val}%"

        summary = (
            f"Metric '{metric_name}' for '{service_name}': "
            f"Latest={latest_val}, Min={min_val}, Max={max_val}, Avg={avg_val}. "
            f"{anomaly_detail if anomaly_detected else 'Within nominal operating limits.'}"
        )

        points = [
            {"timestamp": dp.timestamp.isoformat(), "value": dp.value}
            for dp in data_points
        ]

        return summary, {
            "service_name": service_name,
            "metric_name": metric_name,
            "data_point_count": len(points),
            "latest": latest_val,
            "min": min_val,
            "max": max_val,
            "avg": avg_val,
            "anomaly_detected": anomaly_detected,
            "anomaly_detail": anomaly_detail,
            "recent_points": points[:10]
        }

metric_tool = MetricInspectionTool()
