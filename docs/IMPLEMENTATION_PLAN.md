# Implementation Plan — Milestones M0–M8

## Guiding rules
- Build incrementally, one milestone at a time; break into small independently testable tasks.
- Write tests alongside implementation; run tests after meaningful changes; never claim unverified behavior.
- No paid dependencies; no future-scope infra added for appearance. Keep secrets out of source. Mock integrations labeled explicitly.
- Update docs (`PROJECT_BRIEF`, `ARCHITECTURE`, `ARCHITECTURE_DECISIONS`, `IMPLEMENTATION_VS_FUTURE_SCOPE`, `DEPLOYMENT`, `TESTING`) as implementation evolves.

## M0 — Architecture and Planning
**Status:** completed and approved (2026-11-14).
**Goal:** complete design and documentation before any application code.
- [x] Inspect existing repository (`C:\Users\sindh\RAG`) and record findings.
- [x] Analyze full specification and constraints.
- [x] Identify technical constraints and deployment blockers.
- [x] Propose architecture (KARC, single agent, modules, components).
- [x] Compare free-tier-compatible technology choices and record ADRs.
- [x] Design database entities/relationships and API contracts (proposal level).
- [x] Design controlled agent workflow and bounds.
- [x] Identify security and failure scenarios.
- [x] Define testing and evaluation strategy.
- [x] Resolve open decisions: deployment (primary/alternative), reranking policy, LLM & embedding providers, auth strategy, persistence verification approach.
- [x] Create/update engineering documentation (`PROJECT_BRIEF`, `ARCHITECTURE`, `ARCHITECTURE_DECISIONS`, `IMPLEMENTATION_VS_FUTURE_SCOPE`, `DEPLOYMENT`, `TESTING`, `IMPLEMENTATION_PLAN`, `DEVELOPMENT_LOG`).
- [x] Present final decisions/trade-offs/plan and obtain review approval. **Gate passed:** M1 approved.

**Exit criteria met:** all M0 docs complete and reviewed; deployment/persistence/provider/auth/reranking decisions finalized with limitations and verification gates documented. No application code in M0.

## M1 — Backend and Database Foundation
**Status:** implemented and verification pass completed locally (2026-11-14/2026-11-15). Not deployed; Neon Postgres runtime verification deferred to deployment/hardening gates.
**Goal:** runnable backend skeleton with persistence, auth, and seed data.
- [x] Repo structure (`backend/`, `frontend/`, `docs/`, `tests/`, configs), dependency manifests, env templates.
- [x] Configuration system (env-driven), secrets handling, structured JSON logging baseline, correlation/request IDs.
- [x] DB schema/models/migrations with abstraction: **SQLite local**, dialect-safe for **Neon Postgres** target (Alembic `render_as_batch` for SQLite, compare types); indexes/constraints/idempotency keys.
- [x] Seeded mock e-commerce data (customers, products, orders/items) clearly labeled mock.
- [x] **Authentication & RBAC:** server-side session-cookie auth, hashed credentials, session persistence/expiration checks, `/auth/login|logout|me`, `/health`; roles `customer/support_agent/admin` resolved server-side.
- [x] API foundation (routers, error handling, CSRF strategy for cookie auth, basic in-memory rate limiting hook with stricter login limit).
- [x] Tests: model/constraint tests, auth/authz API tests, session/cookie/CSRF behavior, seed/load smoke tests, migration/config checks.

**Verification pass (pre-M2):**
- Alembic **downgrade base → upgrade head** executed successfully on disposable SQLite DB (`data/verify_cycle.db`); schema inspection confirmed expected tables, PK/unique indexes, non-unique indexes, and foreign keys preserved (17 app tables + `alembic_version`).
- Security review: session expiration/revocation enforced server-side; cookies set `HttpOnly` with configurable `Secure`/`SameSite`; CSRF enforced via `X-CSRF-Token` vs server session token on unsafe cookie-auth requests; login endpoint given stricter rate-limit hook (10 req/min/client+path+method, in-memory best-effort) while keeping baseline hook for auth/mutating traffic.
- Identity/roles confirmed server-side only (session → DB user/role/customer linkage; no client/LLM identity trust in M1 paths).
- `.gitignore` confirmed to exclude env/secrets, DB files, caches, logs, and generated artifacts.
- Clean-start sanity: app imports/initializes successfully; `README.md` updated with documented local setup/migrate/seed/run/test steps.
- PostgreSQL compatibility: migration/config prepared, but **live PostgreSQL/Neon runtime not yet verified** (see risks below).

**Exit criteria met (local):** API foundation starts on SQLite, auth/RBAC works, seeded data queryable, tests passing, migration cycle verified. **GATE: M2 not started; awaiting approval.**

## M2 — Knowledge and Retrieval
**Goal:** complete ingestion and hybrid retrieval pipeline.
- [ ] Document loaders (supported formats) + extraction/cleaning + metadata/source preservation.
- [ ] Chunking strategy with versioning/content hashes.
- [ ] Embedding generation via configurable local embeddings (**default `all-MiniLM-L6-v2`**, fallback `bge-small-en-v1.5`) + **Chroma** vector index build/update/delete.
- [ ] BM25 index build/update/delete.
- [ ] Hybrid retrieval (**Chroma semantic + BM25**) with RRF fusion — **baseline established and measured first**.
- [ ] Reranking kept **optional/off by default**; only add behind flag if lightweight model fits free-host constraints and shows measurable improvement.
- [ ] Persist chunk/document/embedding source-of-truth in relational DB; support **index rebuild** of Chroma/BM25 from DB/seed corpus (deployment readiness).
- [ ] Ingestion jobs/status tracking and freshness handling (detect changes, reprocess, remove stale).
- [ ] Retrieval interfaces modular/swappable; document CRUD/admin endpoints (backend).
- [ ] Tests: chunking/index correctness, hybrid+RRF behavior, exact-match (SKU) vs semantic cases, update/delete propagation, rebuild-from-DB behavior.

**Exit criteria:** documents ingest and retrieve with sources/scores via Chroma+BM25+RRF; semantic and exact queries demonstrably supported in tests; rebuild path verified. Reranker not enabled unless evidence-gated.

## M3 — Basic AI Support Agent
**Goal:** grounded conversational support (no full tool suite yet beyond basics if needed).
- [ ] LLM provider abstraction with switching and quota/error handling.
- [ ] Prompt/system instructions for grounded, cited answers; insufficient-info behavior.
- [ ] Conversation persistence (create/list/get, messages), context loading/windowing.
- [ ] RAG answer generation with source references; clarifying questions when required.
- [ ] Basic customer chat frontend (send/receive, history, loading/streaming if feasible, citations, errors).
- [ ] Tests: grounded response behavior (mocked LLM/retrieval), conversation continuity, citation presence.

**Exit criteria:** customer can ask policy questions and receive grounded/cited or appropriately cautious responses; conversations persist.

## M4 — Tools and Agent Orchestration
**Goal:** controlled single-agent workflow with 4 core tools and safety.
- [ ] Tool schemas/registry: `lookup_order`, `check_refund_eligibility`, `create_support_ticket`, `escalate_to_human`.
- [ ] Server-side authorization, **customer isolation derived from session (never LLM/client identity)**, input validation, timeouts, bounded retries, structured errors, audit records.
- [ ] Idempotency/deduplication for ticket/escalation creation; `check_refund_eligibility` deterministic and non-refunding.
- [ ] Orchestrator: intent/capability routing, evidence gating, multi-signal escalation decisions, step/tool/token limits.
- [ ] Integrate tools into chat flow with validated results and user-facing states (order/ticket/escalation refs).
- [ ] Tests: each tool correctness/authz, isolation (cross-customer denied), idempotent retries, escalation triggers, prompt-injection-resistant tool args.

**Exit criteria:** end-to-end tool scenarios (lookup, eligibility, ticket, escalation) work safely and are auditable.

## M5 — Memory and Support Dashboard
**Goal:** episodic/customer context and human-in-the-loop workflows.
- [ ] Working/episodic/semantic memory storage and retrieval; prevent repeated escalations/tickets for same unresolved issue.
- [ ] Support dashboard: escalation queue/detail, reason/summary/history/order/tool actions, claim/reply/resolve.
- [ ] Ticket management views/state; human response path integrated with conversation.
- [ ] Admin basics for viewing tickets/audit (expanded in M6).
- [ ] Tests: memory continuity, escalation context completeness, dashboard API flows, ownership/resolve transitions.

**Exit criteria:** human agent can take over escalations with full context and resolve; prior actions visible.

## M6 — Evaluation and Observability
**Goal:** measurable system behavior and traceability.
- [ ] Structured logging, correlation/request/conversation IDs, component latency, token/cost estimates, redaction.
- [ ] Persist/inspect retrieval scores, rerank results, tool executions, escalation decisions, resolution status.
- [ ] Admin views: metrics, audit inspection, evaluation summaries.
- [ ] Versioned evaluation dataset (FAQ/semantic/exact/multi-turn/tools/escalation/ambiguous/unsupported/injection/failures/duplicates).
- [ ] Implement metrics: retrieval (precision/recall/hit rate), answer (faithfulness/relevance/groundedness), tools (selection/args/success/duplicates), agent (resolution/correct & missed escalation/completion), ops (latency, p95, tokens, est. cost, cost/success).
- [ ] Programmatic eval + LLM-as-judge with explicit rubrics (where used); offline runs and regression tests; collect online metrics from events.
- [ ] Tests: metric computation sanity, regression harness runs on fixtures.

**Exit criteria:** evaluation runs produce real, stored results; important events traceable; no fabricated metrics.

## M7 — Production Hardening
**Goal:** reliability, security, freshness, and deployable demo.
- [ ] Security review: authz coverage, input validation, prompt-injection defenses, CSRF/cookie/session hardening, secret/config hygiene, log redaction.
- [ ] Timeouts, bounded retries/backoff, rate limiting (feasible), graceful degradation paths (LLM quota/provider down, retrieval/tool failures), health/readiness checks.
- [ ] Knowledge freshness ops: change detection, reprocessing, stale removal, ingestion failure visibility.
- [ ] **Deployment (primary):** Render Web Service + Neon Postgres Free (alt: Cloudflare Pages + Render + Neon). Verify migrations, persistence across restarts, Chroma/BM25 rebuild-on-start, CORS/cookie/auth behavior, and env configuration.
- [ ] End-to-end tests covering DoD scenarios feasible in environment.
- [ ] Update `DEPLOYMENT.md` with real steps/config/limitations/URLs.

**Exit criteria:** app publicly demonstrable on free tier with **no paid subscription required**; persistence and rebuild behavior validated/documented; hardening measures in place. If any blocker remains, document explicitly with evidence and mitigation (no false claims).

## M8 — Optimization and Documentation
**Goal:** improve quality/cost/latency and finalize accurate documentation.
- [ ] Analyze evaluation results; tune retrieval/chunking/reranking/thresholds with evidence.
- [ ] Optimize latency and token/model usage/cost (caching, prompt/context trimming, provider choices).
- [ ] Complete and reconcile all docs: architecture, ADRs, implementation vs future scope, testing, deployment, status.
- [ ] Final verification against Definition of Done; clearly label implemented vs simulated/limited.

**Exit criteria:** documented, evaluated, and optimized system meeting demonstrable DoD scenarios within stated constraints.

## Cross-cutting task breakdown pattern (applied each milestone)
1. Define/confirm interfaces & schemas.
2. Implement smallest vertical slice.
3. Add/adjust tests (unit + integration as relevant).
4. Run verification; fix issues.
5. Update docs and implementation status notes.
6. Review against security/idempotency/free-tier constraints.
