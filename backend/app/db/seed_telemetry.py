import asyncio
from datetime import datetime, timezone, timedelta
import logging
from sqlalchemy import select, delete
from app.core.database import AsyncSessionLocal
from app.db.models.telemetry import ServiceLog, ServiceMetric, DeploymentHistory
from app.db.models.incident import Incident

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def _ensure_incident(session, title: str, service_name: str, severity: str, raw_alert_payload: str):
    existing = await session.execute(
        select(Incident).where(Incident.service_name == service_name).limit(1)
    )
    inc = existing.scalar_one_or_none()
    if inc is not None:
        logger.info(f"Incident already exists for '{service_name}' (ID: {inc.id}); preserving existing runs.")
        return inc
    inc = Incident(
        title=title,
        service_name=service_name,
        severity=severity,
        status="OPEN",
        raw_alert_payload=raw_alert_payload,
    )
    session.add(inc)
    await session.flush()
    logger.info(f"Seeded Incident: {inc.title} (ID: {inc.id})")
    return inc


async def _refresh_service_telemetry(session, service_name: str):
    await session.execute(delete(ServiceLog).where(ServiceLog.service_name == service_name))
    await session.execute(delete(ServiceMetric).where(ServiceMetric.service_name == service_name))
    await session.execute(delete(DeploymentHistory).where(DeploymentHistory.service_name == service_name))


async def seed_canonical_scenario():
    """
    Seeds realistic telemetry for multiple services so testers get rich evidence across scenarios:
    - Pre-seeded incidents: payment-service, order-processing, checkout-gateway
    - Telemetry ready for manual incident creation tests: auth-service, api-gateway, notification-service
    """
    async with AsyncSessionLocal() as session:
        now = datetime.now(timezone.utc)

        # ------------------------------------------------------------------
        # Scenario 1: payment-service (DB Connection Pool Exhaustion)
        # ------------------------------------------------------------------
        await _refresh_service_telemetry(session, "payment-service")
        await _ensure_incident(
            session,
            title="payment-service 504 Gateway Timeout and DB Connection Saturation",
            service_name="payment-service",
            severity="SEV1",
            raw_alert_payload=(
                "P1 ALERT [Critical] Service 'payment-service' error rate breached 35%. "
                "Downstream clients experiencing HTTP 504 Gateway Timeout on /api/v1/checkout. "
                "Database pool saturation warning: ERR_PG_POOL_EXHAUSTED."
            ),
        )

        session.add_all([
            DeploymentHistory(
                service_name="payment-service",
                version="v2.4.1",
                commit_sha="a8f3b92c4e12739810fba088219472301981293a",
                author="alice.dev@company.internal",
                deployed_at=now - timedelta(minutes=25),
                description="Refactor checkout flow to verify anti-fraud risk score synchronously inside DB transaction context.",
                diff_summary=(
                    "--- a/src/services/checkout.py\n"
                    "+++ b/src/services/checkout.py\n"
                    "@@ -42,6 +42,9 @@ async def process_checkout(order_id):\n"
                    "-    risk_score = await fraud_service.check_risk(order_id)\n"
                    "     async with db.transaction():\n"
                    "+        # Moved fraud verification INSIDE transaction block\n"
                    "+        risk_score = await fraud_service.check_risk(order_id) # Holds DB connection open during 3s HTTP call!\n"
                    "         await db.execute('UPDATE orders SET status = ...')\n"
                ),
            ),
            DeploymentHistory(
                service_name="payment-service",
                version="v2.4.0",
                commit_sha="c1e8790184712093847293840192837491029384",
                author="bob.sre@company.internal",
                deployed_at=now - timedelta(days=2),
                description="Routine security patch & bump asyncpg driver to 0.30.0",
                diff_summary="requirements.txt: asyncpg==0.30.0",
            ),
        ])

        conn_values = [20, 22, 21, 24, 25, 45, 68, 85, 94, 98, 98, 97]
        err_values = [0.02, 0.04, 0.01, 0.05, 1.2, 8.4, 18.5, 29.1, 35.8, 38.2, 37.9, 39.1]
        cpu_values = [28.2, 31.0, 29.5, 33.1, 34.0, 36.2, 35.8, 37.1, 36.9, 38.0, 37.4, 38.2]
        for i in range(12):
            point_time = now - timedelta(minutes=(11 - i) * 3)
            session.add_all([
                ServiceMetric(
                    service_name="payment-service",
                    timestamp=point_time,
                    metric_name="active_db_connections",
                    value=float(conn_values[i]),
                    labels={"pool": "primary-hikari-pool", "max_capacity": "100"},
                ),
                ServiceMetric(
                    service_name="payment-service",
                    timestamp=point_time,
                    metric_name="5xx_error_rate",
                    value=float(err_values[i]),
                    labels={"endpoint": "/api/v1/checkout"},
                ),
                ServiceMetric(
                    service_name="payment-service",
                    timestamp=point_time,
                    metric_name="cpu_percent",
                    value=float(cpu_values[i]),
                    labels={"host": "payment-pod-7fa8"},
                ),
            ])

        payment_logs = [
            (now - timedelta(minutes=24), "INFO", "payment-service v2.4.1 initialized. HikariCP pool max_size=100 initialized."),
            (now - timedelta(minutes=20), "INFO", "Processing payment checkout request #ord_849201 for amount: $89.50"),
            (now - timedelta(minutes=16), "WARN", "Slow transaction detected: db connection held for 3840ms (> 1000ms threshold)."),
            (now - timedelta(minutes=14), "WARN", "HikariPool-1 - Connection pool usage at 85% (85/100 connections in use)."),
            (now - timedelta(minutes=12), "ERROR", "HikariPool-1 - Connection is not available, request timed out after 30000ms. code=ERR_PG_POOL_EXHAUSTED"),
            (now - timedelta(minutes=10), "ERROR", "FATAL: remaining connection slots are reserved for non-replication superuser connections (code: ERR_PG_POOL_EXHAUSTED)"),
            (now - timedelta(minutes=8), "ERROR", "HTTP 504 Gateway Timeout on POST /api/v1/checkout - upstream db connection timeout."),
            (now - timedelta(minutes=5), "ERROR", "CircuitBreaker 'payment-db' tripped to HALF-OPEN due to consecutive pool timeouts."),
            (now - timedelta(minutes=2), "ERROR", "FATAL: remaining connection slots are reserved for non-replication superuser connections (code: ERR_PG_POOL_EXHAUSTED)"),
        ]
        for log_time, level, msg in payment_logs:
            session.add(ServiceLog(
                service_name="payment-service",
                timestamp=log_time,
                level=level,
                message=msg,
                log_metadata={"service": "payment-service", "env": "production"},
            ))

        # ------------------------------------------------------------------
        # Scenario 2: order-processing (Memory Leak & GC Thrashing)
        # ------------------------------------------------------------------
        await _refresh_service_telemetry(session, "order-processing")
        await _ensure_incident(
            session,
            title="order-processing OOM CrashLoop & 100% CPU GC Storm",
            service_name="order-processing",
            severity="SEV1",
            raw_alert_payload=(
                "P1 ALERT: Pod order-processing-6c9d restarted 4 times with exit code 137 "
                "(OOM_HEAP_LIMIT_EXCEEDED). CPU pinned at 98% due to garbage collection thrashing."
            ),
        )

        session.add(
            DeploymentHistory(
                service_name="order-processing",
                version="v3.1.2",
                commit_sha="f49c118d2b704e1092a3b4c5d6e7f8091a2b3c4d",
                author="charlie.eng@company.internal",
                deployed_at=now - timedelta(minutes=40),
                description="Add in-memory order enrichment cache to reduce downstream DB lookups.",
                diff_summary=(
                    "--- a/src/cache/order_cache.py\n"
                    "+++ b/src/cache/order_cache.py\n"
                    "@@ -12,4 +12,7 @@\n"
                    "+ORDER_CACHE = {}  # Unbounded dict without maxsize or TTL eviction!\n"
                    "+def cache_order(order_id, payload):\n"
                    "+    ORDER_CACHE[order_id] = payload\n"
                ),
            )
        )

        mem_values = [620, 940, 1380, 1890, 2410, 2950, 3380, 3720, 3960, 4010]
        order_cpu = [24, 31, 38, 49, 64, 78, 88, 95, 98, 99.4]
        for i in range(10):
            point_time = now - timedelta(minutes=(9 - i) * 4)
            session.add_all([
                ServiceMetric(
                    service_name="order-processing",
                    timestamp=point_time,
                    metric_name="memory_mb",
                    value=float(mem_values[i]),
                    labels={"pod": "order-processing-6c9d", "limit_mb": "4096"},
                ),
                ServiceMetric(
                    service_name="order-processing",
                    timestamp=point_time,
                    metric_name="cpu_percent",
                    value=float(order_cpu[i]),
                    labels={"pod": "order-processing-6c9d"},
                ),
            ])

        order_logs = [
            (now - timedelta(minutes=35), "INFO", "order-processing v3.1.2 started with ORDER_CACHE enabled."),
            (now - timedelta(minutes=18), "WARN", "GC pause exceeded 1800ms; heap usage at 84% (3440MB / 4096MB)."),
            (now - timedelta(minutes=10), "ERROR", "GC overhead limit exceeded; worker thread stalled for 4200ms."),
            (now - timedelta(minutes=4), "FATAL", "OOM_HEAP_LIMIT_EXCEEDED: container killed with exit code 137."),
        ]
        for log_time, level, msg in order_logs:
            session.add(ServiceLog(
                service_name="order-processing",
                timestamp=log_time,
                level=level,
                message=msg,
                log_metadata={"service": "order-processing", "env": "production"},
            ))

        # ------------------------------------------------------------------
        # Scenario 3: checkout-gateway (Upstream Stripe 502 Outage)
        # ------------------------------------------------------------------
        await _refresh_service_telemetry(session, "checkout-gateway")
        await _ensure_incident(
            session,
            title="checkout-gateway Upstream Stripe 502 & Circuit Breaker Open",
            service_name="checkout-gateway",
            severity="SEV2",
            raw_alert_payload=(
                "ALERT: checkout-gateway returning STRIPE_API_UNAVAILABLE_502 on card authorization. "
                "Circuit breaker state transitioned to OPEN."
            ),
        )

        session.add(
            DeploymentHistory(
                service_name="checkout-gateway",
                version="v1.9.0",
                commit_sha="9d8e7f6a5b4c3d2e1f0a9b8c7d6e5f4a3b2c1d0e",
                author="dana.platform@company.internal",
                deployed_at=now - timedelta(days=5),
                description="Upgrade TLS root certificates (no payment client code changes).",
                diff_summary="Dockerfile: update ca-certificates package",
            )
        )

        gw_err = [0.1, 0.2, 0.1, 4.5, 19.2, 34.8, 42.1, 44.6]
        cb_state = [0.0, 0.0, 0.0, 0.0, 1.0, 1.0, 1.0, 1.0]
        for i in range(8):
            point_time = now - timedelta(minutes=(7 - i) * 3)
            session.add_all([
                ServiceMetric(
                    service_name="checkout-gateway",
                    timestamp=point_time,
                    metric_name="5xx_error_rate",
                    value=float(gw_err[i]),
                    labels={"partner": "stripe"},
                ),
                ServiceMetric(
                    service_name="checkout-gateway",
                    timestamp=point_time,
                    metric_name="circuit_breaker_state",
                    value=float(cb_state[i]),
                    labels={"partner": "stripe", "meaning": "1=OPEN"},
                ),
            ])

        gw_logs = [
            (now - timedelta(minutes=15), "WARN", "Upstream Stripe API latency 4800ms on POST https://api.stripe.com/v1/charges"),
            (now - timedelta(minutes=10), "ERROR", "STRIPE_API_UNAVAILABLE_502: Upstream payment gateway returned HTTP 502 Bad Gateway"),
            (now - timedelta(minutes=6), "ERROR", "CircuitBreaker 'stripe-gateway' state changed from CLOSED to OPEN (failure rate 42%)."),
            (now - timedelta(minutes=2), "ERROR", "STRIPE_API_UNAVAILABLE_502: Upstream payment gateway timeout after 5000ms"),
        ]
        for log_time, level, msg in gw_logs:
            session.add(ServiceLog(
                service_name="checkout-gateway",
                timestamp=log_time,
                level=level,
                message=msg,
                log_metadata={"service": "checkout-gateway", "partner": "stripe"},
            ))

        # ------------------------------------------------------------------
        # Scenario 4: auth-service (Telemetry ready for Create Incident tests)
        # ------------------------------------------------------------------
        await _refresh_service_telemetry(session, "auth-service")
        session.add(
            DeploymentHistory(
                service_name="auth-service",
                version="v4.2.0",
                commit_sha="7b3a1c9e4f2081a2b3c4d5e6f708192a3b4c5d6e",
                author="evan.auth@company.internal",
                deployed_at=now - timedelta(minutes=30),
                description="Store full user permission graph inside Redis session cache with uniform 1h TTL.",
                diff_summary=(
                    "--- a/src/session/store.py\n"
                    "+++ b/src/session/store.py\n"
                    "+await redis.setex(f'session:{uid}', 3600, json.dumps(full_acl_graph)) # 180KB/key causing maxmemory evictions\n"
                ),
            )
        )
        for i, (lat, cpu) in enumerate([(45, 22), (52, 25), (380, 58), (1120, 79), (1850, 91), (2140, 94)]):
            point_time = now - timedelta(minutes=(5 - i) * 5)
            session.add_all([
                ServiceMetric(
                    service_name="auth-service",
                    timestamp=point_time,
                    metric_name="latency_ms",
                    value=float(lat),
                    labels={"endpoint": "/oauth/token"},
                ),
                ServiceMetric(
                    service_name="auth-service",
                    timestamp=point_time,
                    metric_name="cpu_percent",
                    value=float(cpu),
                    labels={"host": "auth-pod-1"},
                ),
            ])
        for log_time, level, msg in [
            (now - timedelta(minutes=18), "WARN", "Redis maxmemory reached 98%; allkeys-lru eviction storm triggered."),
            (now - timedelta(minutes=10), "ERROR", "ERR_REDIS_TIMEOUT: Timeout reading session key after 2000ms; falling back to auth DB."),
            (now - timedelta(minutes=3), "ERROR", "CACHE_MISS_STORM on /oauth/token causing p99 latency > 2100ms."),
        ]:
            session.add(ServiceLog(
                service_name="auth-service",
                timestamp=log_time,
                level=level,
                message=msg,
                log_metadata={"service": "auth-service", "cache": "redis-primary"},
            ))

        # ------------------------------------------------------------------
        # Scenario 5: api-gateway (Telemetry ready for Create Incident tests)
        # ------------------------------------------------------------------
        await _refresh_service_telemetry(session, "api-gateway")
        session.add(
            DeploymentHistory(
                service_name="api-gateway",
                version="v5.0.3",
                commit_sha="3e4d5c6b7a8901f2e3d4c5b6a79801f2e3d4c5b6",
                author="frank.k8s@company.internal",
                deployed_at=now - timedelta(minutes=15),
                description="Update gateway Helm ConfigMap to add rate-limiter upstream block.",
                diff_summary=(
                    "--- a/deploy/configmap.yaml\n"
                    "+++ b/deploy/configmap.yaml\n"
                    "+  RATE_LIMIT_REDIS_URL: '' # Left blank, fails startup validation\n"
                ),
            )
        )
        for i, err in enumerate([0.1, 0.2, 12.4, 48.0, 67.5, 72.1]):
            session.add(
                ServiceMetric(
                    service_name="api-gateway",
                    timestamp=now - timedelta(minutes=(5 - i) * 3),
                    metric_name="5xx_error_rate",
                    value=float(err),
                    labels={"ingress": "public-edge"},
                )
            )
        for log_time, level, msg in [
            (now - timedelta(minutes=12), "FATAL", "CONFIG_PARSE_ERROR: Missing required env RATE_LIMIT_REDIS_URL on startup."),
            (now - timedelta(minutes=8), "ERROR", "Kubernetes pod api-gateway-7d8f entered CrashLoopBackOff (restart count: 5)."),
            (now - timedelta(minutes=2), "ERROR", "HTTP 503 Service Unavailable: zero ready endpoints for api-gateway."),
        ]:
            session.add(ServiceLog(
                service_name="api-gateway",
                timestamp=log_time,
                level=level,
                message=msg,
                log_metadata={"service": "api-gateway", "namespace": "prod"},
            ))

        # ------------------------------------------------------------------
        # Scenario 6: notification-service (Kafka Consumer Lag ready for tests)
        # ------------------------------------------------------------------
        await _refresh_service_telemetry(session, "notification-service")
        session.add(
            DeploymentHistory(
                service_name="notification-service",
                version="v2.8.4",
                commit_sha="1a2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b",
                author="grace.msg@company.internal",
                deployed_at=now - timedelta(minutes=35),
                description="Switch SMTP confirmation sender to synchronous per-message call with 15s timeout.",
                diff_summary=(
                    "--- a/src/consumers/email_consumer.py\n"
                    "+++ b/src/consumers/email_consumer.py\n"
                    "-await async_mailer.enqueue(event)\n"
                    "+smtp_client.send_sync(event, timeout=15) # Blocks Kafka consumer poll loop\n"
                ),
            )
        )
        for i, lag in enumerate([40, 120, 850, 4200, 11800, 18400]):
            session.add(
                ServiceMetric(
                    service_name="notification-service",
                    timestamp=now - timedelta(minutes=(5 - i) * 5),
                    metric_name="kafka_consumer_lag",
                    value=float(lag),
                    labels={"topic": "order.notifications", "group": "notif-workers"},
                )
            )
        for log_time, level, msg in [
            (now - timedelta(minutes=20), "WARN", "ERR_KAFKA_CONSUMER_LAG: consumer group lag exceeded 4000 messages."),
            (now - timedelta(minutes=10), "ERROR", "REBALANCE_STORM: max.poll.interval.ms exceeded while waiting on synchronous SMTP send."),
            (now - timedelta(minutes=3), "ERROR", "ERR_KAFKA_CONSUMER_LAG: backlog reached 18400 messages on topic order.notifications."),
        ]:
            session.add(ServiceLog(
                service_name="notification-service",
                timestamp=log_time,
                level=level,
                message=msg,
                log_metadata={"service": "notification-service", "topic": "order.notifications"},
            ))

        # ------------------------------------------------------------------
        # Scenario 7: media-worker (Simple: Server Disk Full)
        # ------------------------------------------------------------------
        await _refresh_service_telemetry(session, "media-worker")
        await _ensure_incident(
            session,
            title="Users cannot upload photos because server disk is full",
            service_name="media-worker",
            severity="SEV2",
            raw_alert_payload=(
                "Simple Alert: Image and video uploads are failing for users. "
                "Server reported ENOSPC: no space left on device (ERR_DISK_FULL) at 99% disk usage."
            ),
        )
        session.add(
            DeploymentHistory(
                service_name="media-worker",
                version="v2.1.5",
                commit_sha="4c5d6e7f8a9b0c1d2e3f4a5b6c7d8e9f0a1b2c3d",
                author="hannah.media@company.internal",
                deployed_at=now - timedelta(hours=3),
                description="Enable raw frame debug dumps for video uploads without cleaning temp files.",
                diff_summary=(
                    "--- a/src/worker/transcode.py\n"
                    "+++ b/src/worker/transcode.py\n"
                    "+SAVE_DEBUG_RAW_FRAMES = True  # Writes 500MB temp files per upload and skips cleanup\n"
                ),
            )
        )
        for i, disk in enumerate([42.0, 58.0, 71.0, 83.0, 94.0, 99.2]):
            session.add(
                ServiceMetric(
                    service_name="media-worker",
                    timestamp=now - timedelta(minutes=(5 - i) * 20),
                    metric_name="disk_usage_percent",
                    value=disk,
                    labels={"mount": "/tmp/uploads"},
                )
            )
        for log_time, level, msg in [
            (now - timedelta(minutes=30), "WARN", "Disk usage on /tmp/uploads reached 88%; logrotate skipped."),
            (now - timedelta(minutes=12), "ERROR", "ERR_DISK_FULL: ENOSPC: no space left on device while saving user upload."),
            (now - timedelta(minutes=3), "FATAL", "Pod media-worker-3b12 evicted due to DiskPressure (99.2% full)."),
        ]:
            session.add(ServiceLog(
                service_name="media-worker",
                timestamp=log_time,
                level=level,
                message=msg,
                log_metadata={"service": "media-worker"},
            ))

        # ------------------------------------------------------------------
        # Scenario 8: edge-proxy (Simple: Expired HTTPS / SSL Certificate)
        # ------------------------------------------------------------------
        await _refresh_service_telemetry(session, "edge-proxy")
        await _ensure_incident(
            session,
            title="Website showing security warning because HTTPS certificate expired",
            service_name="edge-proxy",
            severity="SEV1",
            raw_alert_payload=(
                "Simple Alert: Visitors see a browser security warning when opening the website. "
                "Errors show ERR_TLS_CERT_EXPIRED and x509: certificate has expired."
            ),
        )
        session.add(
            DeploymentHistory(
                service_name="edge-proxy",
                version="v1.4.2",
                commit_sha="8e9f0a1b2c3d4e5f6a7b8c9d0e1f2a3b4c5d6e7f",
                author="ivan.sec@company.internal",
                deployed_at=now - timedelta(days=3),
                description="Update ingress cert-manager annotation (accidentally disabled auto-renewal).",
                diff_summary=(
                    "--- a/deploy/ingress.yaml\n"
                    "+++ b/deploy/ingress.yaml\n"
                    "-  cert-manager.io/cluster-issuer: letsencrypt-prod\n"
                    "+  # cert-manager auto-renew temporarily commented out\n"
                ),
            )
        )
        for i, err in enumerate([0.1, 0.1, 18.0, 54.0, 82.0, 91.5]):
            session.add(
                ServiceMetric(
                    service_name="edge-proxy",
                    timestamp=now - timedelta(minutes=(5 - i) * 5),
                    metric_name="5xx_error_rate",
                    value=err,
                    labels={"listener": "https-443"},
                )
            )
        for log_time, level, msg in [
            (now - timedelta(minutes=20), "ERROR", "TLS handshake failed: x509: certificate has expired or is not yet valid."),
            (now - timedelta(minutes=8), "ERROR", "ERR_TLS_CERT_EXPIRED on domain api.incidentiq.internal (expired 25m ago)."),
            (now - timedelta(minutes=2), "FATAL", "91.5% of incoming HTTPS connections rejected due to expired leaf certificate."),
        ]:
            session.add(ServiceLog(
                service_name="edge-proxy",
                timestamp=log_time,
                level=level,
                message=msg,
                log_metadata={"service": "edge-proxy"},
            ))

        # ------------------------------------------------------------------
        # Scenario 9: rate-limiter (Simple: All Users Blocked / HTTP 429)
        # ------------------------------------------------------------------
        await _refresh_service_telemetry(session, "rate-limiter")
        session.add(
            DeploymentHistory(
                service_name="rate-limiter",
                version="v3.0.1",
                commit_sha="2b3c4d5e6f7a8b9c0d1e2f3a4b5c6d7e8f9a0b1c",
                author="julia.edge@company.internal",
                deployed_at=now - timedelta(minutes=22),
                description="Switch rate limiter key lookup to direct socket IP instead of X-Forwarded-For.",
                diff_summary=(
                    "--- a/src/middleware/ratelimit.py\n"
                    "+++ b/src/middleware/ratelimit.py\n"
                    "-client_ip = request.headers.get('X-Forwarded-For', request.client.host)\n"
                    "+client_ip = request.client.host  # All users share the CDN proxy IP bucket!\n"
                ),
            )
        )
        for i, err in enumerate([0.2, 0.3, 19.5, 45.0, 62.3, 74.8]):
            session.add(
                ServiceMetric(
                    service_name="rate-limiter",
                    timestamp=now - timedelta(minutes=(5 - i) * 4),
                    metric_name="http_429_error_rate",
                    value=err,
                    labels={"rule": "global-ip-limit"},
                )
            )
        for log_time, level, msg in [
            (now - timedelta(minutes=15), "WARN", "ERR_RATE_LIMIT_EXCEEDED: 429 Too Many Requests for IP 10.0.0.1 (shared proxy)."),
            (now - timedelta(minutes=6), "ERROR", "HTTP 429 burst throttling blocking 74% of legitimate user traffic."),
        ]:
            session.add(ServiceLog(
                service_name="rate-limiter",
                timestamp=log_time,
                level=level,
                message=msg,
                log_metadata={"service": "rate-limiter"},
            ))

        # ------------------------------------------------------------------
        # Scenario 10: storage-service (Simple: File Uploads Blocked 403)
        # ------------------------------------------------------------------
        await _refresh_service_telemetry(session, "storage-service")
        session.add(
            DeploymentHistory(
                service_name="storage-service",
                version="v2.3.0",
                commit_sha="5f6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2e3f4a",
                author="kevin.cloud@company.internal",
                deployed_at=now - timedelta(minutes=28),
                description="Tighten S3 IAM policy for uploads bucket via Terraform.",
                diff_summary=(
                    "--- a/infra/iam_storage.tf\n"
                    "+++ b/infra/iam_storage.tf\n"
                    "-  actions = ['s3:GetObject', 's3:PutObject']\n"
                    "+  actions = ['s3:GetObject']  # Removed PutObject permission by mistake!\n"
                ),
            )
        )
        for i, err in enumerate([0.0, 0.0, 14.5, 39.2, 61.0, 68.4]):
            session.add(
                ServiceMetric(
                    service_name="storage-service",
                    timestamp=now - timedelta(minutes=(5 - i) * 4),
                    metric_name="http_403_error_rate",
                    value=err,
                    labels={"bucket": "user-attachments"},
                )
            )
        for log_time, level, msg in [
            (now - timedelta(minutes=16), "ERROR", "ERR_S3_FORBIDDEN: AccessDenied (403) calling PutObject on bucket user-attachments."),
            (now - timedelta(minutes=4), "ERROR", "Upload request failed with HTTP 403 AccessDenied from cloud storage."),
        ]:
            session.add(ServiceLog(
                service_name="storage-service",
                timestamp=log_time,
                level=level,
                message=msg,
                log_metadata={"service": "storage-service"},
            ))

        # ------------------------------------------------------------------
        # Scenario 11: user-profile-service (Simple: Profile Page Very Slow)
        # ------------------------------------------------------------------
        await _refresh_service_telemetry(session, "user-profile-service")
        session.add(
            DeploymentHistory(
                service_name="user-profile-service",
                version="v1.12.0",
                commit_sha="6a7b8c9d0e1f2a3b4c5d6e7f8a9b0c1d2e3f4a5b",
                author="liam.db@company.internal",
                deployed_at=now - timedelta(minutes=32),
                description="Add city filter query on user_profiles table (missing DB index).",
                diff_summary=(
                    "--- a/src/repo/profile_repo.py\n"
                    "+++ b/src/repo/profile_repo.py\n"
                    "+SELECT * FROM user_profiles WHERE last_login_city = :city ORDER BY updated_at DESC; -- No index on last_login_city!\n"
                ),
            )
        )
        for i, (lat, conns) in enumerate([(65, 18), (80, 22), (1450, 54), (3200, 76), (5800, 88), (7400, 92)]):
            point_time = now - timedelta(minutes=(5 - i) * 5)
            session.add_all([
                ServiceMetric(
                    service_name="user-profile-service",
                    timestamp=point_time,
                    metric_name="latency_ms",
                    value=float(lat),
                    labels={"endpoint": "/api/profile"},
                ),
                ServiceMetric(
                    service_name="user-profile-service",
                    timestamp=point_time,
                    metric_name="active_db_connections",
                    value=float(conns),
                    labels={"db": "profiles-primary"},
                ),
            ])
        for log_time, level, msg in [
            (now - timedelta(minutes=18), "WARN", "Slow SQL query (> 2000ms): sequential scan on user_profiles took 6840ms."),
            (now - timedelta(minutes=5), "ERROR", "ERR_DB_LOCK_WAIT_TIMEOUT: profile update timed out waiting on table lock."),
        ]:
            session.add(ServiceLog(
                service_name="user-profile-service",
                timestamp=log_time,
                level=level,
                message=msg,
                log_metadata={"service": "user-profile-service"},
            ))

        # ------------------------------------------------------------------
        # Scenario 12: search-service (Simple: Search Bar Frozen / High CPU)
        # ------------------------------------------------------------------
        await _refresh_service_telemetry(session, "search-service")
        session.add(
            DeploymentHistory(
                service_name="search-service",
                version="v4.0.1",
                commit_sha="9f8e7d6c5b4a3f2e1d0c9b8a7f6e5d4c3b2a1f0e",
                author="maya.search@company.internal",
                deployed_at=now - timedelta(minutes=25),
                description="Add nested regex query highlighter for product search results.",
                diff_summary=(
                    "--- a/src/search/highlight.py\n"
                    "+++ b/src/search/highlight.py\n"
                    "+re.findall(r'(a+)+b', text)  # Catastrophic regex backtracking spiking CPU to 100%!\n"
                ),
            )
        )
        for i, (cpu, lat) in enumerate([(25, 90), (32, 110), (74, 1800), (92, 4100), (98.5, 5600), (99.7, 6200)]):
            point_time = now - timedelta(minutes=(5 - i) * 4)
            session.add_all([
                ServiceMetric(
                    service_name="search-service",
                    timestamp=point_time,
                    metric_name="cpu_percent",
                    value=float(cpu),
                    labels={"host": "search-pod-2"},
                ),
                ServiceMetric(
                    service_name="search-service",
                    timestamp=point_time,
                    metric_name="latency_ms",
                    value=float(lat),
                    labels={"endpoint": "/api/search"},
                ),
            ])
        for log_time, level, msg in [
            (now - timedelta(minutes=14), "WARN", "Search worker CPU utilization critical at 98.5%."),
            (now - timedelta(minutes=4), "ERROR", "ERR_RETRY_STORM: search request timed out after 5000ms; clients retrying aggressively."),
        ]:
            session.add(ServiceLog(
                service_name="search-service",
                timestamp=log_time,
                level=level,
                message=msg,
                log_metadata={"service": "search-service"},
            ))

        await session.commit()
        logger.info("Successfully seeded all telemetry & incident scenarios!")


if __name__ == "__main__":
    asyncio.run(seed_canonical_scenario())
