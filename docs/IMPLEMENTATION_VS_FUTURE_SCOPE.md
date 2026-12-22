# Implementation vs Future Scope

This document distinguishes what will be **IMPLEMENTED** (built and tested), **SIMULATED/LIMITED** (mock/local/constrained demonstration), and **FUTURE SCOPE** (architecturally considered but not deployed as production-grade infrastructure under current free-tier constraints). Status labels will be kept accurate as milestones progress.

## Current classification (updated through M4 implemented, M5 planned)

| Area | Classification | Notes |
|---|---|---|
| Single-agent e-commerce support (chat, retrieval, 4 tools, escalation) | **IMPLEMENTED (M0–M4, local verified)** | Grounded RAG chat, order lookup, deterministic non-refunding refund eligibility, ticket creation, human escalation with server-side authz/isolation, idempotency and audit. |
| SQLite local persistence + seeded mock e-commerce data | **IMPLEMENTED (local)** | SQLite-first for dev/tests; seeded demo users/orders/knowledge. |
| Deployed relational persistence via Neon Postgres Free | **PLANNED/target (not yet runtime-verified)** | Selected for durable free-tier deploy; SQLite/Postgres compatibility to be validated (carryover). |
| LLM providers (Groq primary, Gemini fallback) | **IMPLEMENTED abstraction / SIMULATED in tests; live APIs NOT TESTED** | Config-driven provider/fallback with mockable tests; live Groq/Gemini behavior/quotas unverified. |
| Local embeddings (`all-MiniLM-L6-v2`) + Chroma vector index + BM25 + RRF + ingestion/lifecycle | **IMPLEMENTED (M2, local verified baseline)** | TXT/MD/PDF ingestion, deterministic chunking, durable DB source-of-truth (binary embeddings), rebuildable Chroma/BM25, admin-only management, approved-only retrieval, measured eval. Reranker OFF by default. Deploy/Neon runtime pending. |
| **Customer memory (working/episodic/semantic) and privacy/lifecycle controls** | **PLANNED (M5, not implemented)** | Design/planning only as of 2026-11-15. Existing `customer_memory` table is a placeholder (not integrated). Implementation requires approved schema/migration, deterministic/event-driven capture, validated extraction, scoped retrieval, retention/expiry and customer controls. No autonomous learning/self-modifying procedures. |
| **Human support dashboard, ticket/escalation management UI, human takeover/conversation control** | **PLANNED (M5, not implemented)** | Escalation/ticket records and escalation tool exist (M4), but no support dashboard, claim/reply/resolve/reopen UI/APIs, or enforced AI-human conversation control state machine yet. |
| Real payment/shipping/order management integrations | **SIMULATED/LIMITED** | Mock/seeded data only; no real external side effects. `check_refund_eligibility` is non-refunding. |
| Dedicated managed vector DB, Redis, distributed queues, load balancing/replicas/autoscaling/HA/DR/multi-region, advanced distributed tracing, external approval/real integrations | **FUTURE SCOPE** | See details below (no Redis/queue planned for M5 by default). |

## Future-scope infrastructure and capabilities

### 1. Qdrant or another dedicated vector database
- **Problem solved:** Scalable, managed/high-performance vector storage and search (filtering, persistence, replication, large collections) beyond local index limits.
- **Value:** Better recall/latency at scale, operational durability, easier multi-service access, advanced indexing features.
- **Why deferred:** Spec forbids mandatory hosted Qdrant/paid infra; free-tier-only constraint favors lightweight local index.
- **Current limitation:** Local index bounded by single-node memory/disk and simple ops; rebuild/update strategies simpler; not horizontally scalable.
- **Future introduction path:** Keep `VectorIndex` interface; add adapter for Qdrant/Milvus/pgvector; migrate embeddings with backfill job; dual-write/compare during cutover.

### 2. Redis distributed caching
- **Problem solved:** Shared, low-latency cache across processes/instances (sessions, hot retrieval results, rate-limit counters).
- **Value:** Reduced latency and model/retrieval load, consistent state in multi-instance deployments.
- **Why deferred:** No mandatory Redis Cloud/external cache; single-instance demo acceptable.
- **Current limitation:** In-process cache only (cold starts lose cache, no cross-instance sharing); rate limiting may be best-effort/local.
- **Future introduction path:** Introduce cache interface + Redis implementation; move rate-limit/token buckets and cache keys to Redis; configure TTL/invalidation.

### 3. PostgreSQL production database
- **Problem solved:** Robust concurrent writes, richer indexing, extensions, backups, and operational maturity for production workloads.
- **Value:** Reliability, scalability, observability, and ecosystem tooling (e.g. pgvector, managed backups).
- **Why deferred:** Hosted PostgreSQL avoided as mandatory dependency under free-tier constraint; SQLite chosen for simplicity/local dev.
- **Current limitation:** SQLite concurrency/write constraints and deployment persistence/ops concerns on some hosts.
- **Future introduction path:** Repository/ORM abstraction enables migration; run schema migrations (Alembic), data backfill, and connection pooling; update deployment config.

### 4. Distributed background queues
- **Problem solved:** Durable, scalable asynchronous processing (ingestion, reindexing, evaluation jobs, notifications) decoupled from request latency.
- **Value:** Reliability, retries/DLQ, throughput control, better UX for long tasks.
- **Why deferred:** No mandatory external queue services on free tier.
- **Current limitation:** Lightweight/synchronous or in-process background tasks only; long jobs may hit host timeouts; limited durability on restart.
- **Future introduction path:** Add job queue interface (Celery/RQ/Cloud Tasks/SQS etc.), idempotent workers, persistent job state, and admin visibility.

### 5. Load balancing
- **Problem solved:** Distribute traffic across multiple backend instances for throughput and resilience.
- **Value:** Higher availability and capacity under load.
- **Why deferred:** Single-instance free-tier demo; no managed multi-instance infra assumed.
- **Current limitation:** Single process/instance; no traffic distribution.
- **Future introduction path:** Stateless handlers + externalized state/cache/DB already aligned; place behind LB/ingress when deploying multiple replicas.

### 6. Multiple backend replicas
- **Problem solved:** Horizontal scaling and fault tolerance.
- **Value:** Handle more concurrent users and survive instance failure.
- **Why deferred:** Requires shared persistence/cache and hosting support beyond current free-tier scope.
- **Current limitation:** One instance; restarts affect availability and any in-memory state.
- **Future introduction path:** Externalize DB/vector index/cache, ensure idempotent operations, configure replica count and health-based routing.

### 7. Autoscaling
- **Problem solved:** Automatic capacity adjustment to demand/cost.
- **Value:** Efficiency and resilience to spikes.
- **Why deferred:** Not available/appropriate on targeted free tiers.
- **Current limitation:** Fixed capacity.
- **Future introduction path:** Containerized deployment + metrics-driven scaling policies on capable platform.

### 8. High availability
- **Problem solved:** Minimize downtime via redundancy and failover.
- **Value:** Production reliability and SLA adherence.
- **Why deferred:** Needs replicated components and managed infrastructure.
- **Current limitation:** Single points of failure (app, DB/file storage on host).
- **Future introduction path:** Multi-replica app, managed HA database, redundant storage, health checks and automated failover.

### 9. Disaster recovery
- **Problem solved:** Recover from data loss/catastrophic failures.
- **Value:** Business continuity, defined RPO/RTO.
- **Why deferred:** Requires backup/restore infrastructure and operational processes beyond demo.
- **Current limitation:** Limited/host-dependent backups; ephemeral deploy storage risk if misconfigured.
- **Future introduction path:** Automated backups, point-in-time recovery, restore drills, documented runbooks.

### 10. Multi-region deployment
- **Problem solved:** Global latency reduction and regional fault tolerance.
- **Value:** Better UX and resilience for distributed users.
- **Why deferred:** Complexity and cost/infrastructure not in free-tier scope.
- **Current limitation:** Single-region/single-deployment footprint.
- **Future introduction path:** Geo-routing, replicated data stores with conflict strategy, region-aware config.

### 11. Advanced distributed tracing
- **Problem solved:** End-to-end request tracing across services with rich spans/visualization.
- **Value:** Faster diagnosis of latency/errors in complex systems.
- **Why deferred:** Paid/managed APM platforms avoided; system is initially monolithic.
- **Current limitation:** Structured logs and correlation IDs provide basic tracing but not full distributed trace UI/analytics.
- **Future introduction path:** OpenTelemetry instrumentation + exporter to compatible backend (self-hosted/free where viable) as architecture grows.

### 12. Real payment and shipping integrations
- **Problem solved:** Execute and reflect real financial/logistics operations.
- **Value:** True end-to-end customer support actions.
- **Why deferred:** Requires paid/contracted third-party services, compliance, and security controls outside free-tier demo; spec mandates mock/seeded data and prohibits refund issuance.
- **Current limitation:** Orders/payments/shipping are seeded/mocked and read-only in effect; refund tool is eligibility-only.
- **Future introduction path:** Integrate provider APIs behind tool/service interfaces with strong authz, approvals, idempotency, auditing, and sandbox testing.

### 13. Human approval integration with external business systems
- **Problem solved:** Route sensitive actions (refunds, account changes) through governed approval workflows in external systems (CRM/ERP/ITSM).
- **Value:** Compliance, separation of duties, operational control.
- **Why deferred:** External enterprise systems and workflows unavailable in free demo scope.
- **Current limitation:** Escalation/ticketing handled within app; no external approval side effects.
- **Future introduction path:** Add approval connectors/webhooks, state synchronization, and auditable handoff contracts.

## Accuracy commitment
No future-scope or simulated capability will be represented as fully operational production functionality. Deployment docs will state the actual runtime, persistence, and provider choices used.
