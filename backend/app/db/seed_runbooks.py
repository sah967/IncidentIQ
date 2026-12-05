import asyncio
import logging
from sqlalchemy import select
from app.core.database import AsyncSessionLocal
from app.db.models.runbook import Runbook
from app.rag.hybrid_retriever import hybrid_retriever

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

SAMPLE_RUNBOOKS = [
    {
        "title": "PostgreSQL Connection Pool Starvation & Saturation Runbook",
        "category": "RUNBOOK",
        "service_name": "payment-service",
        "content": (
            "Symptoms: Services emit 'FATAL: remaining connection slots are reserved for non-replication superuser connections' "
            "or 'ERR_PG_POOL_EXHAUSTED'. HTTP 504 Gateway Timeouts on checkout endpoints.\n"
            "Root Causes: 1. Unindexed slow SQL queries holding transaction connections open. "
            "2. Application code making external HTTP calls inside an open DB transaction block. "
            "3. Connection leak where connections are not closed in error handlers.\n"
            "Diagnostic Actions:\n"
            "- Query service_metrics for 'active_db_connections' exceeding 80% capacity and '5xx_error_rate'.\n"
            "- Inspect service_logs for 'ERR_PG_POOL_EXHAUSTED', 'connection pool timeout', and slow transactions.\n"
            "- Check deployment_history to see if a recent release modified database transaction boundaries.\n"
            "Remediation: Roll back the offending deployment commit, move external HTTP calls outside DB transactions, "
            "or temporarily increase pool size / restart stalled pods.\n"
            "Verification: Confirm active_db_connections drops below 50% and 5xx_error_rate returns to < 0.5%."
        ),
        "doc_metadata": {"author": "SRE Team", "tags": ["database", "postgres", "pool", "timeout", "504", "checkout"]},
    },
    {
        "title": "Service Memory Leak & Garbage Collection Storm Runbook",
        "category": "RUNBOOK",
        "service_name": "order-processing",
        "content": (
            "Symptoms: Pods crash with 'OOM_HEAP_LIMIT_EXCEEDED' or exit code 137 (OOMKilled). CPU utilization reaches 95-100% "
            "due to excessive garbage collection cycles (GC thrashing) and worker pauses.\n"
            "Root Causes: 1. Unbounded in-memory cache or dictionary without TTL or maxsize eviction policy. "
            "2. Holding long-lived references to large request/order payloads. "
            "3. Unclosed file/network streams.\n"
            "Diagnostic Actions:\n"
            "- Query service_metrics for 'memory_mb' showing continuous monotonic growth toward container limit.\n"
            "- Check service_metrics for 'cpu_percent' spiking near 100% alongside memory growth.\n"
            "- Inspect service_logs for 'GC pause', 'GC overhead', and 'OOM_HEAP_LIMIT_EXCEEDED'.\n"
            "- Inspect deployment_history for commits touching caching or in-memory data structures.\n"
            "Remediation: Roll back the offending deployment commit; replace unbounded dicts with bounded LRU/TTL caches; restart pods.\n"
            "Verification: Confirm memory_mb stabilizes in a sawtooth GC pattern below 70% limit."
        ),
        "doc_metadata": {"author": "Platform Team", "tags": ["memory", "oom", "leak", "gc", "137", "crash"]},
    },
    {
        "title": "Upstream Payment Gateway Outage Runbook",
        "category": "RUNBOOK",
        "service_name": "checkout-gateway",
        "content": (
            "Symptoms: Downstream checkout failures with 'STRIPE_API_UNAVAILABLE_502' or 'Upstream payment gateway timeout'. "
            "Circuit breaker transitions to OPEN.\n"
            "Root Causes: External payment processor (Stripe, Adyen) network degradation, regional outage, or upstream rate limiting.\n"
            "Diagnostic Actions:\n"
            "- Query service_logs for external HTTP status codes 502, 503, 504 from payment partner endpoints.\n"
            "- Check service_metrics for 'circuit_breaker_state' (= 1 OPEN) and '5xx_error_rate'.\n"
            "- Review deployment_history to rule out recent code regressions.\n"
            "Remediation: Flip feature flag to fallback payment processor (PayPal or backup gateway); communicate status to customers.\n"
            "Verification: Confirm fallback gateway transactions succeed and 5xx_error_rate drops."
        ),
        "doc_metadata": {"author": "FinTech SRE", "tags": ["payments", "stripe", "external-api", "502", "circuit-breaker"]},
    },
    {
        "title": "Redis Cache Eviction Storm & Latency Spike Runbook",
        "category": "RUNBOOK",
        "service_name": "auth-service",
        "content": (
            "Symptoms: Elevated p99 latency on login/session validation endpoints, 'ERR_REDIS_TIMEOUT', 'CACHE_MISS_STORM', "
            "and secondary CPU spikes on the auth database.\n"
            "Root Causes: 1. Cache stampede after synchronized TTL expiration or global cache flush. "
            "2. Redis maxmemory eviction storm caused by storing oversized session tokens. "
            "3. Redis connection pool exhaustion.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 'ERR_REDIS_TIMEOUT', 'evicted', or 'cache miss storm'.\n"
            "- Query service_metrics for 'latency_ms', 'cpu_percent', and '5xx_error_rate'.\n"
            "- Check deployment_history for recent session TTL, serialization, or caching key changes.\n"
            "Remediation: Add randomized TTL jitter, revert oversized session payload changes, enable request coalescing, and scale Redis memory.\n"
            "Verification: Confirm latency_ms drops under 150ms and Redis timeouts stop."
        ),
        "doc_metadata": {"author": "Core Infra SRE", "tags": ["redis", "cache", "latency", "timeout", "auth", "session"]},
    },
    {
        "title": "Kubernetes CrashLoopBackOff & Bad Config Rollout Runbook",
        "category": "RUNBOOK",
        "service_name": "api-gateway",
        "content": (
            "Symptoms: Pods repeatedly restarting with 'CrashLoopBackOff', failing readiness/liveness probes, "
            "'CONFIG_PARSE_ERROR', or missing required environment variables.\n"
            "Root Causes: 1. Malformed ConfigMap/Secret rollout or syntax error in route config. "
            "2. Missing environment variable introduced in a new release. "
            "3. Failed startup health check due to wrong port or TLS path.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for FATAL startup errors, 'CONFIG_PARSE_ERROR', or missing env keys.\n"
            "- Check deployment_history for recent ConfigMap, Helm chart, or gateway routing changes.\n"
            "- Query service_metrics for '5xx_error_rate' spikes matching deployment time.\n"
            "Remediation: Roll back the Helm release / deployment and restore the previous ConfigMap revision.\n"
            "Verification: Confirm pods reach Ready state with zero restarts and 5xx_error_rate returns to baseline."
        ),
        "doc_metadata": {"author": "Platform SRE", "tags": ["kubernetes", "crashloop", "config", "gateway", "503", "startup"]},
    },
    {
        "title": "Kafka Consumer Lag & Message Backlog Saturation Runbook",
        "category": "RUNBOOK",
        "service_name": "notification-service",
        "content": (
            "Symptoms: Emails, SMS, or push notifications delayed by 15+ minutes. Alerts emit 'ERR_KAFKA_CONSUMER_LAG' "
            "or 'REBALANCE_STORM'.\n"
            "Root Causes: 1. Slow downstream SMTP/push provider blocking consumer threads synchronously. "
            "2. Poison-pill malformed event causing repeated consumer crashes and partition rebalances. "
            "3. Insufficient consumer partitions or worker replicas for traffic spike.\n"
            "Diagnostic Actions:\n"
            "- Query service_metrics for 'kafka_consumer_lag' exceeding 1000 messages and 'latency_ms'.\n"
            "- Inspect service_logs for 'ERR_KAFKA_CONSUMER_LAG', 'rebalance', or deserialization errors.\n"
            "- Check deployment_history for recent message schema or consumer batch-size changes.\n"
            "Remediation: Route poison-pill messages to dead-letter queue (DLQ), roll back blocking consumer changes, "
            "and scale consumer replicas up to partition count.\n"
            "Verification: Confirm kafka_consumer_lag trends downward back toward 0."
        ),
        "doc_metadata": {"author": "Messaging SRE", "tags": ["kafka", "queue", "lag", "backlog", "consumer", "dlq"]},
    },
    {
        "title": "Slow Unindexed SQL Queries & Database Lock Contention Runbook",
        "category": "RUNBOOK",
        "service_name": "user-profile-service",
        "content": (
            "Symptoms: API endpoints timing out after 10s, 'ERR_DB_LOCK_WAIT_TIMEOUT', high database CPU, and elevated 'latency_ms'.\n"
            "Root Causes: 1. Missing database index after a new query filter or migration. "
            "2. Long-running analytical query or batch update acquiring table/row locks.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for slow query warnings (> 2000ms) and lock wait timeouts.\n"
            "- Query service_metrics for 'latency_ms' and 'active_db_connections'.\n"
            "- Check deployment_history for recent ORM queries or schema migrations.\n"
            "Remediation: Terminate blocking queries, revert the unindexed query deployment, and add CONCURRENTLY indexes.\n"
            "Verification: Confirm latency_ms and active_db_connections return to nominal range."
        ),
        "doc_metadata": {"author": "Database SRE", "tags": ["sql", "index", "lock", "latency", "query", "timeout"]},
    },
    {
        "title": "Disk Full & Log Rotation Failure Runbook",
        "category": "RUNBOOK",
        "service_name": "media-worker",
        "content": (
            "Symptoms: Upload/transcoding jobs fail with 'ENOSPC: no space left on device', 'ERR_DISK_FULL', "
            "and pods become unschedulable (DiskPressure).\n"
            "Root Causes: 1. Temporary media files not deleted after failed processing jobs. "
            "2. Debug logging enabled in production filling local volume when logrotate fails.\n"
            "Diagnostic Actions:\n"
            "- Query service_metrics for 'disk_usage_percent' exceeding 85%.\n"
            "- Inspect service_logs for 'ENOSPC' or temporary file cleanup errors.\n"
            "- Check deployment_history for changes to temp file cleanup or verbose debug logging flags.\n"
            "Remediation: Purge orphaned temp files, disable verbose debug logging, fix logrotate config, and expand PVC if needed.\n"
            "Verification: Confirm disk_usage_percent drops below 60% and jobs resume cleanly."
        ),
        "doc_metadata": {"author": "Storage SRE", "tags": ["disk", "enospc", "storage", "logs", "volume", "media"]},
    },
    {
        "title": "TLS Certificate Expiry & Handshake Failure Runbook",
        "category": "RUNBOOK",
        "service_name": "edge-proxy",
        "content": (
            "Symptoms: Clients fail to connect with 'ERR_TLS_CERT_EXPIRED', 'x509: certificate has expired', "
            "or sudden drop in successful HTTPS requests alongside 5xx/TLS errors.\n"
            "Root Causes: 1. Cert-manager / ACME auto-renewal failed silently. "
            "2. Ingress secret updated with wrong intermediate chain or expired leaf cert.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 'x509', 'SSL_ERROR', or 'TLS handshake'.\n"
            "- Query service_metrics for '5xx_error_rate'.\n"
            "- Check deployment_history for recent TLS/ingress/cert secret updates.\n"
            "Remediation: Renew and reload the TLS certificate secret immediately and verify cert-manager webhook health.\n"
            "Verification: Confirm TLS handshake succeeds and certificate expiry date is > 30 days out."
        ),
        "doc_metadata": {"author": "Security SRE", "tags": ["tls", "ssl", "certificate", "x509", "https", "proxy"]},
    },
    {
        "title": "CPU Saturation & Downstream Retry Storm Runbook",
        "category": "RUNBOOK",
        "service_name": "search-service",
        "content": (
            "Symptoms: CPU pegged at 95-100%, 'cpu_percent' critical alerts, 'ERR_RETRY_STORM', and cascading timeouts.\n"
            "Root Causes: 1. Aggressive client retries without exponential backoff or jitter during brief slowness. "
            "2. Expensive regex/JSON parsing loop introduced in a recent deployment.\n"
            "Diagnostic Actions:\n"
            "- Query service_metrics for 'cpu_percent', 'latency_ms', and '5xx_error_rate'.\n"
            "- Inspect service_logs for repeated retry attempts or worker timeout errors.\n"
            "- Check deployment_history for changes to retry policies or query parsing.\n"
            "Remediation: Enable circuit breakers, add exponential backoff with jitter, or roll back CPU-heavy code changes.\n"
            "Verification: Confirm cpu_percent drops below 60% and request latency normalizes."
        ),
        "doc_metadata": {"author": "Search SRE", "tags": ["cpu", "retry", "storm", "timeout", "cascade", "search"]},
    },
    {
        "title": "DNS Resolution Failure & CoreDNS Timeout Runbook",
        "category": "RUNBOOK",
        "service_name": "service-mesh",
        "content": (
            "Symptoms: Services fail with 'ERR_DNS_NXDOMAIN', 'Temporary failure in name resolution', or 5s delays before HTTP requests.\n"
            "Root Causes: 1. CoreDNS pod saturation or ndots=5 search domain amplification. "
            "2. Upstream VPC DNS throttling or stale conntrack UDP entries.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 'name resolution', 'NXDOMAIN', or 'DNS timeout'.\n"
            "- Query service_metrics for 'latency_ms' (5000ms spikes) and '5xx_error_rate'.\n"
            "- Check deployment_history for CoreDNS ConfigMap or Kubernetes pod DNSConfig changes.\n"
            "Remediation: Scale CoreDNS replicas, enable NodeLocal DNSCache, or adjust ndots configuration.\n"
            "Verification: Confirm DNS lookup latency < 5ms and resolution errors drop to 0."
        ),
        "doc_metadata": {"author": "Networking SRE", "tags": ["dns", "coredns", "nxdomain", "network", "latency"]},
    },
    {
        "title": "API Rate Limiting & HTTP 429 Burst Throttling Runbook",
        "category": "RUNBOOK",
        "service_name": "rate-limiter",
        "content": (
            "Symptoms: Legitimate clients receive HTTP 429 'Too Many Requests' or 'ERR_RATE_LIMIT_EXCEEDED'.\n"
            "Root Causes: 1. Misconfigured global rate limit threshold deployed without per-tenant keys. "
            "2. Missing X-Forwarded-For trust causing all users behind a NAT/CDN to share one IP bucket. "
            "3. Bot/scraper traffic spike exhausting token buckets.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for '429', 'ERR_RATE_LIMIT_EXCEEDED', or 'X-Forwarded-For'.\n"
            "- Query service_metrics for '5xx_error_rate' or request error spikes.\n"
            "- Check deployment_history for recent rate-limit policy or ingress header changes.\n"
            "Remediation: Revert overly strict limit rules, fix trusted proxy headers, or block abusive IP ranges at WAF.\n"
            "Verification: Confirm HTTP 429 responses return to normal baseline for legitimate traffic."
        ),
        "doc_metadata": {"author": "Edge SRE", "tags": ["ratelimit", "429", "throttle", "waf", "proxy"]},
    },
    {
        "title": "Object Storage S3 403 Access Denied & IAM Policy Drift Runbook",
        "category": "RUNBOOK",
        "service_name": "storage-service",
        "content": (
            "Symptoms: File uploads/downloads fail with 'AccessDenied (403)', 'ERR_S3_FORBIDDEN', or KMS decrypt failures.\n"
            "Root Causes: 1. IAM role trust policy or bucket policy updated by Terraform drift. "
            "2. Expired STS temporary credentials or missing KMS key grant.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 'AccessDenied', '403', or 'KMS'.\n"
            "- Query service_metrics for '5xx_error_rate'.\n"
            "- Check deployment_history for IAM, Terraform, or storage client SDK updates.\n"
            "Remediation: Restore the previous IAM/bucket policy revision and verify KMS key permissions.\n"
            "Verification: Confirm object GET/PUT smoke tests return HTTP 200."
        ),
        "doc_metadata": {"author": "Cloud Security SRE", "tags": ["s3", "iam", "403", "permissions", "kms", "storage"]},
    },
    {
        "title": "Load Balancer Unhealthy Target & Health Check Flapping Runbook",
        "category": "RUNBOOK",
        "service_name": "ingress-controller",
        "content": (
            "Symptoms: Intermittent HTTP 502/503 responses, targets marked Unhealthy/Draining in load balancer, health check timeouts.\n"
            "Root Causes: 1. `/health` endpoint performing heavy DB checks and timing out under load. "
            "2. Mismatched keep-alive timeouts between ALB/Nginx and backend server.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 'health check failed', 'reset by peer', or '502 Bad Gateway'.\n"
            "- Query service_metrics for '5xx_error_rate', 'cpu_percent', and 'latency_ms'.\n"
            "- Check deployment_history for changes to `/health` route or server keepalive settings.\n"
            "Remediation: Keep liveness probes lightweight (no external DB calls) and align idle keep-alive timeouts.\n"
            "Verification: Confirm 100% targets remain Healthy across 3 consecutive intervals."
        ),
        "doc_metadata": {"author": "Platform SRE", "tags": ["loadbalancer", "healthcheck", "502", "503", "keepalive"]},
    },
    {
        "title": "Background Worker Deadlock & Stale Distributed Lock Runbook",
        "category": "RUNBOOK",
        "service_name": "billing-worker",
        "content": (
            "Symptoms: Scheduled billing/invoice jobs stall completely, 'ERR_DISTRIBUTED_LOCK_TIMEOUT', zero progress in job queue.\n"
            "Root Causes: 1. Worker crashed while holding a Redis/DB lock without a TTL lease expiration. "
            "2. Two workers acquiring locks in opposite order causing a database deadlock.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 'deadlock detected', 'ERR_DISTRIBUTED_LOCK_TIMEOUT', or stalled job IDs.\n"
            "- Query service_metrics for 'active_db_connections' and 'latency_ms'.\n"
            "- Check deployment_history for recent worker concurrency or locking refactors.\n"
            "Remediation: Release orphaned locks with TTL safety, enforce consistent lock ordering, and restart stalled workers.\n"
            "Verification: Confirm queued billing jobs drain smoothly."
        ),
        "doc_metadata": {"author": "Billing SRE", "tags": ["deadlock", "lock", "worker", "billing", "redis", "job"]},
    },
    {
        "title": "Database Read Replica Lag & Stale Data Read Runbook",
        "category": "RUNBOOK",
        "service_name": "catalog-service",
        "content": (
            "Symptoms: Users see stale updates right after saving, 'ERR_REPLICA_LAG_EXCEEDED', or read queries failing over.\n"
            "Root Causes: 1. Heavy bulk write/backfill job saturating WAL replication stream. "
            "2. Long-running analytical query on replica blocking WAL replay.\n"
            "Diagnostic Actions:\n"
            "- Query service_metrics for 'latency_ms' and 'active_db_connections'.\n"
            "- Inspect service_logs for 'replication lag', 'conflict with recovery', or stale read warnings.\n"
            "- Check deployment_history for recent bulk migration or read-replica routing changes.\n"
            "Remediation: Throttle bulk writes, route read-after-write queries to the primary DB, and cancel blocking replica queries.\n"
            "Verification: Confirm replication lag drops below 100ms."
        ),
        "doc_metadata": {"author": "Database SRE", "tags": ["postgres", "replica", "lag", "wal", "stale", "catalog"]},
    },
    {
        "title": "IncidentIQ Platform Architecture & Workflow Overview",
        "category": "ARCHITECTURE",
        "service_name": None,
        "content": (
            "Overview: IncidentIQ is an automated AI Site Reliability Engineer (SRE) platform built with React, FastAPI, "
            "LangGraph, Hybrid RAG, and SQLite/PostgreSQL.\n"
            "Workflow Stages: 1. Triage retrieves relevant runbooks from the knowledge base. "
            "2. Hypothesis proposes 2 to 3 testable root causes. "
            "3. Investigator runs read-only diagnostic tools (inspect_logs, inspect_metrics, inspect_deployments) up to 3 times and stores EvidenceItems. "
            "4. Synthesizer confirms or refutes hypotheses, states the root cause, and generates a Markdown Post-Mortem streamed live via SSE.\n"
            "Available Telemetry Services: payment-service, order-processing, checkout-gateway, auth-service, api-gateway, "
            "notification-service, media-worker, edge-proxy, rate-limiter, storage-service, user-profile-service, search-service."
        ),
        "doc_metadata": {"author": "IncidentIQ Core", "tags": ["incidentiq", "architecture", "workflow", "how", "tools", "help", "overview"]},
    },
    {
        "title": "JWT Signing Key Rotation & HTTP 401 Auth Failure Runbook",
        "category": "RUNBOOK",
        "service_name": "identity-service",
        "content": (
            "Symptoms: Sudden spike in HTTP 401 Unauthorized responses across all API endpoints, 'ERR_JWT_INVALID_SIGNATURE', "
            "or 'JWKS kid not found' immediately after security key rotation.\n"
            "Root Causes: 1. Auth server rotated private signing key before downstream services refreshed public JWKS cache. "
            "2. Clock skew > 60s between token issuer and verifier nodes.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 'ERR_JWT_INVALID_SIGNATURE', 'kid not found', or 'token expired'.\n"
            "- Query service_metrics for '5xx_error_rate' or 'http_401_error_rate' spikes.\n"
            "- Check deployment_history for identity or secret rotation deployments.\n"
            "Remediation: Publish both old and new public keys in JWKS during a 24h overlap window, refresh JWKS cache, and sync NTP clocks.\n"
            "Verification: Confirm token validation returns HTTP 200 and 401 error rate drops to baseline."
        ),
        "doc_metadata": {"author": "Security SRE", "tags": ["jwt", "auth", "401", "jwks", "token", "signature", "login"]},
    },
    {
        "title": "CDN Cache Poisoning & Stale Static Asset 404 Runbook",
        "category": "RUNBOOK",
        "service_name": "cdn-edge",
        "content": (
            "Symptoms: Users see blank pages or broken UI after frontend deploy, 'ChunkLoadError', or HTTP 404 on hashed JS/CSS bundles.\n"
            "Root Causes: 1. CDN cached `index.html` pointing to old bundle hashes that were overwritten on origin deploy. "
            "2. Misconfigured Cache-Control headers on HTML entrypoints.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for '404' on `/assets/` or `ChunkLoadError`.\n"
            "- Check deployment_history for recent frontend or CDN cache rule updates.\n"
            "- Query service_metrics for '5xx_error_rate' and edge cache hit ratio.\n"
            "Remediation: Purge CDN cache for `index.html`, set `Cache-Control: no-cache` on HTML files and `max-age=31536000, immutable` on hashed assets.\n"
            "Verification: Confirm fresh `index.html` references valid hashed JS/CSS files returning HTTP 200."
        ),
        "doc_metadata": {"author": "Frontend Infra SRE", "tags": ["cdn", "cache", "404", "frontend", "static", "blank", "assets"]},
    },
    {
        "title": "Third-Party Webhook Delivery Failure & Retry Exhaustion Runbook",
        "category": "RUNBOOK",
        "service_name": "webhook-dispatcher",
        "content": (
            "Symptoms: Customer webhooks delayed or dropped, 'ERR_WEBHOOK_MAX_RETRIES', dead-letter queue growing rapidly.\n"
            "Root Causes: 1. Customer endpoint timing out (> 5s) or returning HTTP 500/429. "
            "2. Single slow tenant blocking shared worker pool.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 'ERR_WEBHOOK_MAX_RETRIES' and target endpoint status codes.\n"
            "- Query service_metrics for 'kafka_consumer_lag' or 'latency_ms'.\n"
            "- Check deployment_history for changes to webhook retry backoff or HTTP client timeouts.\n"
            "Remediation: Isolate slow tenants into per-tenant queues, enforce strict 5s connect/read timeouts, and replay DLQ after partner recovery.\n"
            "Verification: Confirm delivery queue depth shrinks and success rate > 99%."
        ),
        "doc_metadata": {"author": "Integrations SRE", "tags": ["webhook", "retry", "dlq", "timeout", "delivery", "queue"]},
    },
    {
        "title": "GraphQL N+1 Query & Resolver Timeout Runbook",
        "category": "RUNBOOK",
        "service_name": "graphql-gateway",
        "content": (
            "Symptoms: Nested GraphQL queries timing out, database query count exploding per API call, high 'latency_ms' and DB CPU.\n"
            "Root Causes: 1. New nested field resolver executing one SQL query per list item (N+1 anti-pattern) without DataLoader batching. "
            "2. Unbounded query depth allowing deeply nested cyclic queries.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for slow resolver traces and repeated identical SQL queries.\n"
            "- Query service_metrics for 'latency_ms' and 'active_db_connections'.\n"
            "- Check deployment_history for recently added GraphQL schema fields or resolvers.\n"
            "Remediation: Wrap child lookups in batched DataLoader calls, enforce query depth/complexity limits, or revert the unbatched resolver.\n"
            "Verification: Confirm SQL queries per request drop from O(N) to O(1) and p99 latency normalizes."
        ),
        "doc_metadata": {"author": "API SRE", "tags": ["graphql", "n+1", "dataloader", "latency", "resolver", "timeout"]},
    },
    {
        "title": "Docker ImagePullBackOff & Container Registry Outage Runbook",
        "category": "RUNBOOK",
        "service_name": "ci-cd-runner",
        "content": (
            "Symptoms: New pods stuck in 'ImagePullBackOff' or 'ErrImagePull', deployments failing rollout deadline.\n"
            "Root Causes: 1. Expired container registry pull secret (`imagePullSecrets`). "
            "2. Non-existent image tag pushed in CI/CD manifest or Docker Hub/ECR rate limiting.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 'ImagePullBackOff', 'manifest unknown', or 'unauthorized: authentication required'.\n"
            "- Check deployment_history for image tag or registry secret changes.\n"
            "Remediation: Rotate expired registry pull credentials, verify exact image tag exists in registry, and roll back broken deployment tag.\n"
            "Verification: Confirm pods transition from ContainerCreating to Running."
        ),
        "doc_metadata": {"author": "Release SRE", "tags": ["docker", "kubernetes", "imagepullbackoff", "registry", "deploy", "cicd"]},
    },
    {
        "title": "Kubernetes Node NotReady & Pod Eviction Storm Runbook",
        "category": "RUNBOOK",
        "service_name": "cluster-autoscaler",
        "content": (
            "Symptoms: Multiple pods stuck in 'Pending' or evicted simultaneously, nodes reporting 'NodeNotReady', 'MemoryPressure', or 'PIDPressure'.\n"
            "Root Causes: 1. Cloud provider node exhaustion or autoscaler failing to provision capacity. "
            "2. Noisy-neighbor pod without CPU/memory resource limits starving the kubelet.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 'NodeNotReady', 'Evicted', or 'Insufficient cpu/memory'.\n"
            "- Query service_metrics for 'cpu_percent', 'memory_mb', and 'disk_usage_percent'.\n"
            "- Check deployment_history for Pods deployed without resource limits or requests.\n"
            "Remediation: Cordon/drain unhealthy nodes, enforce PodDisruptionBudgets and resource limits, and scale node group.\n"
            "Verification: Confirm all nodes report Ready and zero pods remain Pending."
        ),
        "doc_metadata": {"author": "Infrastructure SRE", "tags": ["kubernetes", "node", "eviction", "autoscaler", "pending", "cluster"]},
    },
    {
        "title": "Async Task Queue (Celery / RabbitMQ) Worker Exhaustion Runbook",
        "category": "RUNBOOK",
        "service_name": "async-tasks",
        "content": (
            "Symptoms: Background reports, PDF exports, and emails stuck in 'PENDING', RabbitMQ queue depth climbing steadily.\n"
            "Root Causes: 1. Worker processes deadlocked on synchronous network I/O without timeouts. "
            "2. Unacknowledged messages accumulating because `prefetch_count` is too high.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for worker heartbeat timeouts or stalled task IDs.\n"
            "- Query service_metrics for queue backlog/lag and 'cpu_percent'/'memory_mb'.\n"
            "- Check deployment_history for new background tasks or Celery worker config changes.\n"
            "Remediation: Set task soft/hard time limits, lower `prefetch_count`, restart hung workers, and scale worker replicas.\n"
            "Verification: Confirm queued tasks drain and worker heartbeats remain healthy."
        ),
        "doc_metadata": {"author": "Backend SRE", "tags": ["celery", "rabbitmq", "queue", "worker", "background", "pending"]},
    },
    {
        "title": "CORS Misconfiguration & Browser Preflight Failure Runbook",
        "category": "RUNBOOK",
        "service_name": "web-bff",
        "content": (
            "Symptoms: Web app users see network errors on API calls while curl/Postman works; browser console shows "
            "'Access to XMLHttpRequest blocked by CORS policy' or HTTP 403/405 on OPTIONS preflight.\n"
            "Root Causes: 1. Allowed origins list overwritten during environment config update. "
            "2. Proxy stripping `Access-Control-Allow-Origin` or blocking `OPTIONS` method.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 'OPTIONS', '405 Method Not Allowed', or origin rejection warnings.\n"
            "- Check deployment_history for FastAPI/Nginx CORS middleware or gateway config changes.\n"
            "Remediation: Restore valid `allow_origins` and `allow_methods` in CORSMiddleware / reverse proxy and allow unauthenticated `OPTIONS` preflight.\n"
            "Verification: Confirm `OPTIONS` preflight returns 200/204 with proper `Access-Control-Allow-Origin` header."
        ),
        "doc_metadata": {"author": "Web Platform SRE", "tags": ["cors", "browser", "preflight", "options", "405", "frontend", "api"]},
    },
    {
        "title": "Database Schema Migration Lock & Failed Rollout Runbook",
        "category": "RUNBOOK",
        "service_name": "migration-runner",
        "content": (
            "Symptoms: All reads/writes on a core table hang during deployment, 'ERR_ALTER_TABLE_LOCK', and Alembic/Flyway migration hangs.\n"
            "Root Causes: 1. Running `ALTER TABLE ADD COLUMN ... DEFAULT` or `CREATE INDEX` without `CONCURRENTLY` on a large active table, acquiring ACCESS EXCLUSIVE lock.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for lock timeout errors or blocked Alembic migration steps.\n"
            "- Query service_metrics for 'active_db_connections' and 'latency_ms'.\n"
            "- Check deployment_history for recent schema migration files.\n"
            "Remediation: Cancel the blocked migration query immediately, use `lock_timeout` + `CREATE INDEX CONCURRENTLY`, and deploy backward-compatible expand/contract migrations.\n"
            "Verification: Confirm blocked queries clear and DB connections drop back to normal."
        ),
        "doc_metadata": {"author": "Database SRE", "tags": ["migration", "alembic", "schema", "lock", "postgres", "table"]},
    },
    {
        "title": "Secrets Manager / Vault Token Expiry & Config Reload Failure Runbook",
        "category": "RUNBOOK",
        "service_name": "secrets-agent",
        "content": (
            "Symptoms: Services fail to connect to databases or external APIs with 'ERR_VAULT_TOKEN_EXPIRED', '403 permission denied', "
            "or 'Invalid API Key' after credential lease expiration.\n"
            "Root Causes: 1. Sidecar secrets agent failed to renew dynamic DB/API lease before TTL expired. "
            "2. App cached startup credentials in memory and did not reload rotated `.env`/mounted secrets.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 'token expired', 'lease', 'invalid credentials', or 'authentication failed'.\n"
            "- Query service_metrics for sudden '5xx_error_rate' spike.\n"
            "- Check deployment_history for Vault policy or credential rotation changes.\n"
            "Remediation: Renew Vault/Secret Manager lease, trigger rolling pod restart to load fresh secrets, and fix automated rotation hooks.\n"
            "Verification: Confirm downstream DB/API authentication succeeds with zero 401/403 errors."
        ),
        "doc_metadata": {"author": "Security SRE", "tags": ["vault", "secrets", "token", "apikey", "credentials", "rotation", "expired"]},
    },
    {
        "title": "Microservices Circuit Breaker, Retry & Cascading Failure Architecture",
        "category": "ARCHITECTURE",
        "service_name": None,
        "content": (
            "Concept: Cascading failure happens when one slow downstream dependency causes callers to wait, exhaust threads/connections, and fail upstream.\n"
            "Key Patterns: 1. Timeouts on every network/DB call. 2. Exponential backoff with jitter (never blind immediate retries). "
            "3. Circuit Breakers (CLOSED -> OPEN -> HALF-OPEN) to fail fast when error rate spikes. "
            "4. Bulkheads to isolate connection pools per dependency.\n"
            "Remediation: Shed non-critical load, trip circuit breakers to fallback responses, and reduce retry counts."
        ),
        "doc_metadata": {"author": "Architecture Team", "tags": ["microservices", "circuit", "breaker", "cascade", "timeout", "resilience", "architecture"]},
    },
    {
        "title": "Distributed Tracing & Correlation ID Debugging Guide",
        "category": "ARCHITECTURE",
        "service_name": None,
        "content": (
            "Concept: In distributed microservices, a single user click hits multiple services (gateway -> auth -> payment -> DB).\n"
            "How to Debug: 1. Propagate `X-Request-ID` or W3C `traceparent` headers across HTTP/Kafka calls. "
            "2. Correlate logs, latency spans, and error codes using the trace ID. "
            "3. Compare timestamps across deployment_history, metrics, and error logs to isolate which hop failed first."
        ),
        "doc_metadata": {"author": "Observability Team", "tags": ["tracing", "opentelemetry", "microservices", "debug", "latency", "logs"]},
    },
    {
        "title": "Blue-Green & Canary Deployment Rollback Strategy",
        "category": "ARCHITECTURE",
        "service_name": None,
        "content": (
            "Concept: Safe production releases shift traffic gradually (e.g., 5% -> 25% -> 100%) while monitoring 5xx_error_rate and p99 latency.\n"
            "When to Roll Back: Immediately revert if 5xx error rate, latency, memory_mb, or active_db_connections diverge right after a new deployment version.\n"
            "Best Practice: Keep database migrations backward-compatible so application code can roll back cleanly without breaking schemas."
        ),
        "doc_metadata": {"author": "Release Engineering", "tags": ["canary", "bluegreen", "rollback", "deployment", "cicd", "release"]},
    },
    {
        "title": "NoSQL / MongoDB Slow Aggregation & Missing Index Runbook",
        "category": "RUNBOOK",
        "service_name": "nosql-service",
        "content": (
            "Symptoms: High database CPU, collection scan warnings ('COLLSCAN'), 'ERR_MONGO_TIMEOUT', and elevated API latency.\n"
            "Root Causes: 1. Aggregation pipeline or `$regex` query running full collection scans without compound indexes. "
            "2. Unbounded `$lookup` or large document growth exceeding 16MB BSON limit.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 'COLLSCAN', 'exceeded time limit', or slow query logs.\n"
            "- Query service_metrics for 'latency_ms' and 'cpu_percent'.\n"
            "- Check deployment_history for recent query or schema changes.\n"
            "Remediation: Create background compound indexes following ESR (Equality, Sort, Range) order and limit projection fields."
        ),
        "doc_metadata": {"author": "Database SRE", "tags": ["mongodb", "nosql", "index", "collscan", "slow", "database"]},
    },
    {
        "title": "Elasticsearch Cluster Red Status & Shard Allocation Failure Runbook",
        "category": "RUNBOOK",
        "service_name": "search-cluster",
        "content": (
            "Symptoms: Search queries return HTTP 503, cluster health turns RED/YELLOW, 'UNASSIGNED_SHARDS', or 'disk watermark exceeded'.\n"
            "Root Causes: 1. Node disk usage crossed 85%/90% flood-stage watermark blocking writes and shard allocation. "
            "2. JVM heap pressure causing GC pauses and node disconnects.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 'watermark', 'UNASSIGNED', or 'ClusterBlockException'.\n"
            "- Query service_metrics for 'disk_usage_percent' and 'memory_mb'.\n"
            "Remediation: Delete old index snapshots, expand storage, adjust watermark/index lifecycle policies (ILM), and reroute shards."
        ),
        "doc_metadata": {"author": "Search SRE", "tags": ["elasticsearch", "shards", "red", "disk", "search", "cluster"]},
    },
    {
        "title": "PostgreSQL Autovacuum Bloat & Transaction ID Wraparound Runbook",
        "category": "RUNBOOK",
        "service_name": "db-maintenance",
        "content": (
            "Symptoms: Query planner picks slow plans despite indexes, table size balloons, or 'WARNING: database must be vacuumed within N transactions'.\n"
            "Root Causes: 1. High-churn UPDATE/DELETE workload outpacing autovacuum workers. "
            "2. Long-running idle-in-transaction session blocking dead tuple cleanup.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 'vacuum', 'idle in transaction', or 'wraparound'.\n"
            "- Query service_metrics for 'latency_ms' and 'disk_usage_percent'.\n"
            "Remediation: Terminate stale `idle in transaction` connections, tune `autovacuum_vacuum_cost_limit`, and run `VACUUM ANALYZE`."
        ),
        "doc_metadata": {"author": "Database SRE", "tags": ["postgres", "vacuum", "bloat", "database", "wraparound", "performance"]},
    },
    {
        "title": "TCP Ephemeral Port Exhaustion & TIME_WAIT Starvation Runbook",
        "category": "RUNBOOK",
        "service_name": "network-proxy",
        "content": (
            "Symptoms: Outbound HTTP/DB calls fail randomly with 'EADDRNOTAVAIL', 'Cannot assign requested address', or socket bind errors.\n"
            "Root Causes: Creating a brand-new HTTP/TCP connection per request instead of reusing a persistent HTTP keep-alive connection pool, leaving thousands of sockets in TIME_WAIT.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 'EADDRNOTAVAIL' or 'Cannot assign requested address'.\n"
            "- Check deployment_history for new HTTP clients created inside request handlers instead of shared singletons.\n"
            "Remediation: Reuse a shared `httpx.AsyncClient` / HTTP keep-alive connection pool across requests and widen ephemeral port range."
        ),
        "doc_metadata": {"author": "Networking SRE", "tags": ["tcp", "ports", "socket", "time_wait", "eaddrnotavail", "http", "network"]},
    },
    {
        "title": "Cloud VPC Firewall / Security Group Connection Refused Runbook",
        "category": "RUNBOOK",
        "service_name": "cloud-network",
        "content": (
            "Symptoms: Service-to-service calls fail immediately with 'ECONNREFUSED' or hang silently until timeout ('ETIMEDOUT') after infra deploy.\n"
            "Root Causes: 1. Security group / NetworkPolicy ingress rule missing source CIDR or pod selector. "
            "2. Target service listening on `127.0.0.1` instead of `0.0.0.0` inside container.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 'ECONNREFUSED' or 'ETIMEDOUT'.\n"
            "- Check deployment_history for Terraform security group, NetworkPolicy, or container bind host changes.\n"
            "Remediation: Restore missing ingress rules, bind server to `0.0.0.0`, and verify port health probes."
        ),
        "doc_metadata": {"author": "Cloud Infra SRE", "tags": ["firewall", "vpc", "network", "econnrefused", "etimedout", "security", "terraform"]},
    },
    {
        "title": "Multi-Region Failover & Split-Brain Recovery Runbook",
        "category": "RUNBOOK",
        "service_name": "global-traffic",
        "content": (
            "Symptoms: Regional outage affecting one availability zone/region, elevated '5xx_error_rate', DNS health checks failing.\n"
            "Root Causes: Regional cloud provider degradation, fiber cut, or unhealthy primary database zone.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for regional endpoint failures and quorum loss.\n"
            "- Query service_metrics for regional '5xx_error_rate' and 'latency_ms'.\n"
            "Remediation: Shift global DNS/load-balancer weights to healthy region, promote standby replica safely (fencing old primary to avoid split-brain), and verify replication."
        ),
        "doc_metadata": {"author": "Reliability SRE", "tags": ["region", "failover", "dr", "availability", "quorum", "outage"]},
    },
    {
        "title": "React / SPA Browser Freeze, Infinite Re-Render & Frontend Crash Runbook",
        "category": "RUNBOOK",
        "service_name": "web-frontend",
        "content": (
            "Symptoms: Browser tab freezes, high client CPU, 'Maximum update depth exceeded', or blank white screen ErrorBoundary crash.\n"
            "Root Causes: 1. `useEffect` updating state that is in its own dependency array causing an infinite render loop. "
            "2. Uncleaned `EventSource` / `setInterval` timers leaking memory across page navigation.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs / browser telemetry for 'Maximum update depth exceeded' or unhandled TypeError.\n"
            "- Check deployment_history for recent React hook or state management changes.\n"
            "Remediation: Fix `useEffect` dependency arrays, clean up listeners/SSE streams on unmount, and roll back broken frontend release."
        ),
        "doc_metadata": {"author": "Frontend SRE", "tags": ["react", "frontend", "ui", "freeze", "rerender", "browser", "javascript"]},
    },
    {
        "title": "WebSocket & SSE Streaming Connection Drop / Proxy Timeout Runbook",
        "category": "RUNBOOK",
        "service_name": "realtime-stream",
        "content": (
            "Symptoms: Live updates stop after 60 seconds, EventSource reconnect loops, or 'ERR_INCOMPLETE_CHUNKED_ENCODING'.\n"
            "Root Causes: 1. Reverse proxy (Nginx/ALB/Cloudflare) closing idle SSE/WebSocket connections at default 60s timeout without heartbeat pings. "
            "2. Proxy response buffering delaying real-time chunks.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for premature client disconnects or 'response already started'.\n"
            "- Check deployment_history for proxy timeout or ASGI streaming changes.\n"
            "Remediation: Disable proxy buffering (`X-Accel-Buffering: no`), send periodic SSE keep-alive pings every 15s, and raise proxy read timeouts."
        ),
        "doc_metadata": {"author": "Platform SRE", "tags": ["sse", "websocket", "streaming", "timeout", "nginx", "proxy", "realtime"]},
    },
    {
        "title": "Payment Idempotency Failure & Duplicate Charge Prevention Runbook",
        "category": "RUNBOOK",
        "service_name": "checkout-idempotency",
        "content": (
            "Symptoms: Customers charged twice after network timeout/retry, 'ERR_DUPLICATE_TRANSACTION', or missing idempotency key errors.\n"
            "Root Causes: 1. Client/gateway retried a timed-out POST charge request without a unique `Idempotency-Key` header. "
            "2. Idempotency cache TTL expired too early or unique DB constraint dropped.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for duplicate order IDs or missing `Idempotency-Key`.\n"
            "- Check deployment_history for checkout retry or payment client changes.\n"
            "Remediation: Enforce unique `Idempotency-Key` per checkout attempt, add DB unique constraint on `(order_id, attempt_key)`, and refund duplicate charges."
        ),
        "doc_metadata": {"author": "FinTech SRE", "tags": ["payment", "idempotency", "duplicate", "retry", "checkout", "billing"]},
    },
    {
        "title": "LLM API Rate Limiting (429), Quota Exhaustion & Model Fallback Runbook",
        "category": "RUNBOOK",
        "service_name": "ai-gateway",
        "content": (
            "Symptoms: AI features fail with HTTP 429 'RESOURCE_EXHAUSTED', HTTP 402 'billing_no_api_budget_configured', or HTTP 503 'UNAVAILABLE'.\n"
            "Root Causes: 1. Requests per minute (RPM) or daily free-tier token quota exceeded. "
            "2. Missing API subscription/budget on provider account (e.g., Mistral 402 or Gemini 429).\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 402, 429, 503 status codes and `retry_delay` headers.\n"
            "- Query service_metrics for '5xx_error_rate' and 'latency_ms'.\n"
            "Remediation: Implement exponential backoff with `retry_delay`, fail fast on daily quota/billing errors, and route traffic to a secondary fallback LLM provider."
        ),
        "doc_metadata": {"author": "AI Platform SRE", "tags": ["llm", "ai", "gemini", "mistral", "429", "402", "quota", "rate-limit", "fallback"]},
    },
    {
        "title": "Vector Database & RAG Retrieval Quality Degradation Runbook",
        "category": "RUNBOOK",
        "service_name": "rag-engine",
        "content": (
            "Symptoms: AI chatbot gives off-topic or generic answers, cites wrong documents, or Hybrid RAG returns 0 results.\n"
            "Root Causes: 1. Embedding model mismatch between ingestion and query time (e.g., 768-dim vs 1536-dim). "
            "2. Overly strict `service_filter` hiding general knowledge documents, or missing keyword fallback on SQLite.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for retrieval scores, empty search results, or dimension mismatch errors.\n"
            "- Check deployment_history for changes to chunking, `EMBEDDING_MODEL`, or retriever filters.\n"
            "Remediation: Re-embed documents with matching model dimensions, combine filtered + unfiltered RRF search, and tune title/tag weighting."
        ),
        "doc_metadata": {"author": "AI Platform SRE", "tags": ["rag", "vector", "embeddings", "pgvector", "search", "chatbot", "retrieval"]},
    },
    {
        "title": "Observability Log Pipeline Backpressure & Dropped Telemetry Runbook",
        "category": "RUNBOOK",
        "service_name": "observability-agent",
        "content": (
            "Symptoms: Missing recent logs or metrics during an incident, log shipper buffer full ('ERR_BUFFER_OVERFLOW'), or high agent memory usage.\n"
            "Root Causes: 1. Debug logging storm flooded FluentBit/OpenTelemetry collector beyond ingestion rate limit. "
            "2. Downstream log storage throttling collector writes.\n"
            "Diagnostic Actions:\n"
            "- Inspect service_logs for 'buffer full', 'dropped spans', or collector backpressure warnings.\n"
            "- Query service_metrics for 'memory_mb' and 'disk_usage_percent' on collector pods.\n"
            "Remediation: Reduce noisy INFO/DEBUG log verbosity, enable sampling/rate-limiting on logs, and scale collector buffer queues."
        ),
        "doc_metadata": {"author": "Observability SRE", "tags": ["logging", "metrics", "opentelemetry", "telemetry", "backpressure", "dropped"]},
    },
]


async def seed():
    async with AsyncSessionLocal() as session:
        result = await session.execute(select(Runbook.title))
        existing_titles = set(result.scalars().all())

        to_insert = [doc for doc in SAMPLE_RUNBOOKS if doc["title"] not in existing_titles]
        if not to_insert:
            logger.info(f"All {len(SAMPLE_RUNBOOKS)} runbooks already exist in DB. Nothing to add.")
            return

        logger.info(f"Seeding {len(to_insert)} new runbook(s)...")
        for doc in to_insert:
            runbook = await hybrid_retriever.add_document(
                db=session,
                title=doc["title"],
                content=doc["content"],
                category=doc["category"],
                service_name=doc["service_name"],
                doc_metadata=doc["doc_metadata"],
            )
            logger.info(f"Seeded: '{runbook.title}' (ID: {runbook.id})")

        logger.info("Runbook seeding complete!")


if __name__ == "__main__":
    asyncio.run(seed())
