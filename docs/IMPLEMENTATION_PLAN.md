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
**Status:** implemented and verified locally (2026-11-15). **Stop after M2; no M3 without explicit approval.**

## M2.1 — Security & Compatibility Hardening
**Status:** implemented and verified locally (2026-11-15). Focused hardening only; no new product features, **no M3 started**.

**Implemented:**
- [x] **CSRF (consistent app-level policy):** added `CSRFMiddleware` enforcing valid active session + `X-CSRF-Token` for **unsafe cookie-authenticated requests** (session cookie present). Missing/invalid CSRF → 403; invalid/expired cookie session on unsafe request → 401. Safe GET/HEAD/OPTIONS unaffected. If no session cookie is present, middleware does not block (to avoid breaking potential future non-cookie auth). Admin knowledge routes remain server-side admin-only (`require_roles("admin")`).
- [x] **HTTP API integration tests:** `backend/tests/test_knowledge_api.py` (8 passed) covering admin upload/delete/approve/re-ingest/rebuild valid+invalid/missing CSRF, customer/support-agent and unauthenticated rejection, safe GETs, and verification that rejected requests do not modify data/state.
- [x] **Migration safety review:** `bcc5b3de57a6` upgrade/downgrade/upgrade cycle passed on disposable empty SQLite (head restored). Identified edge case: non-nullable `is_approved`/`index_generation` added without server defaults could be unsafe for pre-existing populated `knowledge_documents`; expected M1→M2 path had no knowledge population. No corrective migration added (committed history preserved). Postgres/Neon runtime behavior remains unverified.
- [x] **Dependency warning investigation:** installed `chromadb==0.5.23`, `pydantic==2.12.5` produce `PydanticDeprecatedSince211` (instance `model_fields` access in chromadb) — all pytest warnings are this external category. No safe in-range adjustment identified in-session; versions retained and limitation documented (prefer compatible adjustment when clean target env/dependency graph allows; suppression avoided as primary fix).

**Verification (M2.1):** knowledge API tests **8 passed**; real-model integration **1 passed** (re-run, 384-dim/cached relevance verified); migration cycle **PASS** (SQLite disposable DB); full regression **35 passed, 961 warnings** (all external chromadb/pydantic deprecation). **GATE: stop after M2.1; await explicit approval before M3.**
**Goal:** functional knowledge ingestion and hybrid retrieval subsystem (documents → extraction → chunking → embeddings → Chroma semantic + BM25 keyword → RRF hybrid retriever with source attribution). AI agent/LLM/chat/tools/memory/dashboards remain out of scope (M3+).

**Adjustments satisfied (evidence recorded):**
- **A. Embedding storage:** embeddings persisted in durable DB as **portable binary** (`LargeBinary` float32 numpy bytes, `EMBEDDING_FORMAT=float32-npy-bytes-v1`) with metadata (`embedding_model`, `embedding_dim=384`, format, `embedding_config_hash`); avoids large JSON vectors. *Trade-off:* compact/portable and fast decode vs JSON readability; numpy dependency required (accepted, also used by retrieval stack). JSON storage evaluated as larger and less efficient for float arrays.
- **B. Index consistency/reliability:** `index_states` generation/version/status tracking; indexes marked stale before mutations and on partial failures; rebuild from durable DB (non-deleted chunks indexed, approved-only enforced at retrieval) is **idempotent/safe to repeat**; deleted/superseded chunks excluded by DB state + rebuild (verified). No atomic DB+Chroma+BM25 transaction assumed.
- **C. Real-model verification (executed):** `tests/test_knowledge_real_model.py` passed — `sentence-transformers/all-MiniLM-L6-v2` loaded (cached), embeddings **384-dim**, actual doc indexed, relevant query returned results, backend cached (no reload). Metrics recorded (load+first embed ~24.86s, ingest ~2.59s, query ~0.11s, tracemalloc peak ~169.33MB Python allocs).
- **D. Render Free measurements (recorded, indicative):** HF model cache ~175MB, Chroma onnx cache ~167MB (env), model load ~24.9s CPU, ingest/query timings as above, Chroma init ~1.34s/~10.47MB tracemalloc peak. **Full install image size and true RSS on Render Free not yet measured** (M7 deploy packaging).
- **E. Storage & security:** original/extracted content stored durably in DB; upload type/size validation; knowledge management endpoints admin-only (`require_roles("admin")`, server-side); retrieval supports `approved_only` filtering (customer-facing path must use approved-only; admin can inspect broader set); uploaded content treated as untrusted data (no instruction execution).

**Implemented tasks:**
- [x] **A1 Config/deps/interfaces:** deps added (`chromadb`, `sentence-transformers`, `pypdf`, `rank-bm25`, `numpy`); config/env for chunking/embedding/index/retrieval/upload limits; modular services (`extraction`, `chunking`, `embeddings`, `vector_index`, `bm25_index`, `hybrid`, `ingestion`, `index_manager`, `repository`).
- [x] **A2 Ingestion/extraction:** TXT/MD/PDF extraction, durable original/extracted storage + metadata, validation (type/size/empty/corrupted/unsupported), ingestion jobs/status/errors, admin endpoints.
- [x] **A3 Chunking:** deterministic configurable chunking with overlap, char positions/metadata/content hashes, stale chunk replacement.
- [x] **A4 Embeddings:** local `all-MiniLM-L6-v2` via lazy/cached provider, resource-bounded batching, durable binary embedding storage + metadata/config hash.
- [x] **A5 Chroma vector index:** local persistent/client index, rebuildable from DB, reset/rebuild handling, metadata for attribution/filtering.
- [x] **A6 BM25 keyword index:** rebuildable tokenized index (SKU/keyword-friendly), lexical tie-break for small-corpus scoring, disk persistence as artifact.
- [x] **A7 Index consistency & lifecycle:** upload/list/status/delete/re-ingest/approve/rebuild endpoints; version/status tracking; stale detection/marking; rebuild after mutations/partial failures; idempotent rebuild; deleted/superseded excluded.
- [x] **A8 Hybrid retrieval:** semantic + BM25 + RRF fusion, configurable params, dedup/ordering, document+chunk attribution and source scores; approved-only enforcement.
- [x] **A9 Retrieval evaluation:** measured fixture eval (semantic, exact SKU, keyword/policy, payment semantic, no-relevant-doc, dedup/overlap) with Recall@K/MRR/Precision@K recorded (mock and real-model runs).
- [x] **A10 Tests:** extraction/chunking, codec, BM25, RRF, ingest/retrieve/update/delete/rebuild, approved-only filtering, missing-index rebuild, corrupted BM25 recovery, ingestion failure/stale marking, idempotent rebuild/no deleted results, partial-failure recovery, retrieval evaluation, real-model integration test.
- [x] **A11 Measurements & docs:** resource/timing measurements and evaluation results recorded; docs updated.

**Exit criteria met (local):** functional ingestion/retrieval/lifecycle via Chroma+BM25+RRF with source attribution, durable DB as source of truth, rebuildable/consistent indexes, admin-only management, approved-only retrieval filtering, automated tests passing (including executed real-model verification) and measured retrieval evaluation recorded, reranker OFF. **Remaining (deferred/untested):** live Postgres/Neon migration+runtime, Render Free actual RSS/install/startup, HTTP admin endpoint integration coverage, broader PDF corpus, relevance-threshold gating for no-answer cases, concurrency/crash-recovery stress. **GATE: M2 complete/reported, stop before M3.**

## M3 — Basic AI Support Agent
**Status:** implemented and verified locally (backend + tests, 2026-11-15). Frontend source scaffolded (build/runtime not verified in this environment). **Stop after M3; no M4 without explicit approval.**
**Goal:** grounded conversational support (no full tool suite yet beyond basics if needed).
- [x] LLM provider abstraction with switching and quota/error handling (`app/services/llm/*`: Groq/Gemini HTTP providers, mock provider, fallback and safe unavailable response; config-driven).
- [x] Prompt/system instructions for grounded, cited answers; insufficient-info behavior (context-only answering, hedge/clarification when evidence missing).
- [x] Conversation persistence (create/list/get, messages), context loading/windowing, server-side customer scoping/ownership.
- [x] RAG answer generation with source references/citations via M2 retrieval (approved-only) + LLM; clarifying/cautious response when no relevant evidence.
- [x] Basic customer chat frontend scaffold (React/Vite): login, conversation list/history, send/receive, citations, loading/error states (streaming not implemented; request/response flow).
- [x] Tests: grounded response behavior (mocked LLM/retrieval), conversation continuity, citation presence, insufficient-evidence handling, authz/ownership checks.

**Exit criteria met (local/backend):** customer can ask policy questions and receive grounded/cited or appropriately cautious responses; conversations persist. No M4 tools/orchestration. **Remaining:** frontend npm build/runtime verification, live Groq/Gemini provider calls, Postgres/Neon runtime, deployment verification. **GATE: M3 complete/reported, stop before M4.**

## M3.1 — Frontend & Integration Verification
**Status:** completed locally (2026-11-15). **Stop after M3.1; no M4 without explicit approval.**
**Goal:** verify M3 frontend, FastAPI backend, auth, conversation persistence, and live LLM integrations work together.
- [x] **State preserved:** workspace/root `E:\ai-ecommerce-support-agent`, HEAD at start `e40706381d0c8e080fc66f6cb4f6071d23a3f3b7`, clean tree, no remote; no commits rewritten.
- [x] **Frontend install/build/runtime/proxy:** no pre-existing lockfile (`package-lock.json` generated by `npm install`); `npm run build` succeeded (`vite v5.4.21`, 32 modules, `dist/` produced). Dev server started and served app; Vite proxy verified against backend (`/health`, `/auth`, `/conversations`, `/chat`). Port 5173 occupied by unrelated local service during run (dev server used 5175); port 8000 occupied by unrelated service during run (verification used backend on 8001 then reverted proxy config to default `localhost:8000`). `npm audit` reported 2 vulnerabilities (not auto-fixed to avoid unrelated changes). Browser console/network inspection not automated (no browser automation available).
- [x] **Backend/frontend integration:** verified through Vite proxy with deterministic mock LLM and seeded approved knowledge — login/session bootstrap, create conversation, send question, approved-knowledge retrieval + grounded response with citations persisted, conversation list/history reload/persistence, new conversation, logout. (API/proxy-level end-to-end evidence.)
- [x] **Live Groq/Gemini smoke tests:** **NOT TESTED** — no valid API credentials configured (`.env` absent; `GROQ_API_KEY`/`GEMINI_API_KEY` not set). No live-provider success simulated.
- [x] **Security review:** login CSRF exemption limited to exact auth entry paths (`/auth/login`, `/auth/register`) in `CSRFMiddleware`; other unsafe cookie-authenticated endpoints require valid session + CSRF (verified: missing/invalid CSRF → 403). Admin endpoint rejected for customer role (403). Cross-customer conversation access denied (404, server-side ownership). Session cookie attributes remain config-driven (`HttpOnly`, `Secure`/`SameSite` settings) as previously implemented.
- [x] **Defect fix (M3 only):** monotonic message timestamp handling in `conversation_service.add_message` to prevent ordering nondeterminism/flaky continuity behavior.
- [x] **Docs + final verification/commit:** docs updated; full backend regression passed. No M4.

## M4 — Tools and Agent Orchestration
**Status:** implemented and verified locally (2026-11-15). **Stop after M4; no M5 without explicit approval.**
**Goal:** controlled single-agent workflow with 4 core tools and safety.
- [x] Tool schemas/registry: `lookup_order`, `check_refund_eligibility`, `create_support_ticket`, `escalate_to_human` (`backend/app/services/agent/{schemas,tools,executor,orchestrator}.py`).
- [x] Server-side authorization, **customer isolation derived from session (never LLM/client identity)**, input validation (Pydantic schemas), timeouts/bounded retries (executor), structured errors/results, `ToolExecution` and `AuditEvent` records.
- [x] Idempotency/deduplication for ticket/escalation creation (scoped keys + existing-record reuse); `check_refund_eligibility` deterministic and non-refunding (eligibility check only, no state change/refund issuance).
- [x] Orchestrator: deterministic intent/capability routing and arg extraction for supported tool scenarios, RAG fallback for grounded Q&A, clarify-on-missing-slots, escalation decisions/states, step/tool bounds; prompt-injection-resistant execution (validated args, server-side ownership/identity).
- [x] Integrated into chat flow (`/chat` via `AgentOrchestrator`) with validated results and user-facing states/refs (order/ticket/escalation) plus persisted assistant metadata.
- [x] Tests: tool correctness/authz, cross-customer isolation, idempotent retries/dedup, escalation triggers and idempotency, prompt-injection-resistant arg handling, end-to-end chat tool scenarios and audit/tool-execution records.

**Exit criteria met (local):** end-to-end tool scenarios (lookup, eligibility, ticket, escalation) work safely and are auditable in SQLite test/dev environment. **Remaining (deferred/untested):** live LLM-driven tool selection, Postgres/Neon runtime, deployment verification, broader adversarial/prompt-injection evaluation, support dashboard/human-in-the-loop UI (M5). **GATE: M4 complete/reported, stop before M5.** No M5 started.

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
