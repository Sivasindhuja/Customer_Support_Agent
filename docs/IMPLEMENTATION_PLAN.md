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

## M5 — Memory and Human Support Dashboard (**APPROVED DESIGN — implementation NOT authorized**)
**Status:** architecture/planning approved 2026-11-15; **implementation remains NOT authorized**. No application code modified, no migrations created, no dependencies installed, no M5 stage started, no M6 started. **A separate explicit approval gate is required before every stage (M5-A1…M5-C).**
**Goal:** enable AI-human collaboration through safe, customer-scoped memory and a functional support-agent dashboard/takeover workflow, while preserving existing M4 tools, authz, and audit behavior.

### Approved architectural decisions (binding for M5 planning)
1. **Memory extraction:** deterministic (event-driven/deterministic episodic capture; deterministic/rule-based allowlisted semantic extraction/validation). No LLM-assisted extraction in M5.
2. **Memory retrieval:** database-based only; **no mandatory vector search/embedding index** for memory.
3. **Conversation control:** explicit, **server-enforced** state machine.
4. **Concurrency:** **optimistic locking/version checks** (with idempotent operations where applicable).
5. **Customer memory self-service:** customers can **inspect and delete eligible memories** (server-enforced, scoped, audited).
6. **Support dashboard:** **functional React dashboard** in existing frontend, backed by role-gated APIs.

### M5 scope boundaries (approved planning)
- **In scope (staged):** deterministic memory model/services (working/episodic/semantic/procedural handling), DB-based retrieval, privacy/lifecycle and customer inspect/delete of eligible memories, RBAC support APIs, ticket/escalation management, server-enforced takeover/control state machine with optimistic concurrency, functional React support dashboard, integration with existing M4 tools (`create_support_ticket`, `escalate_to_human`) and records (`Conversation/Message/SupportTicket/Escalation/ToolExecution/AuditEvent`), tests/docs.
- **Out of scope:** real external CRM/approval/payment/shipping integrations, Redis/distributed queues/workers, advanced distributed tracing/APM, multi-region/HA/DR/autoscaling, autonomous self-modifying procedures, mandatory vector DB for memory, LLM-assisted memory extraction, M6/M7/M8 implementation.

### Mandatory safety invariants (must hold in every stage)

| Area | Invariant (mandatory) |
|---|---|
| **Memory isolation** | All memory reads/writes/inspect/delete operations are scoped by **server-derived `customer_id`** (and conversation ownership where applicable); no client/LLM-supplied identity is trusted; cross-customer access must be impossible. |
| **Memory deletion** | Customer-requested deletion of eligible memories is effective for future retrieval/use, server-authorized (ownership + CSRF for unsafe requests), audited, and does not leak data across customers; deletion semantics (hard delete/tombstone) must be explicit and tested. |
| **Memory provenance** | Every persisted episodic/semantic memory record stores provenance (source type/IDs such as message/conversation/ticket/escalation/tool event), actor/system origin, and timestamps; unprovenanced or unvalidated semantic facts must not be persisted. |
| **Deterministic extraction & data minimization** | Extraction/creation is deterministic/rule-based and allowlisted; full transcripts are not stored as semantic facts by default; sensitive/high-risk data excluded by default; memories are treated as **untrusted data**, never instructions. |
| **Human takeover** | Conversation control transitions and responder authority are **server-enforced** (not UI-only) with deterministic allowed transitions, actor attribution, and audit events; support actions require RBAC (`support_agent`/`admin` as defined) and CSRF for unsafe ops. |
| **Concurrency** | Conflicting mutations (claim/takeover/reply/resolve/reopen/control changes) use **optimistic locking/version checks** and idempotent handling where applicable; stale updates and double-claim must be rejected safely. |
| **AI response restrictions** | When conversation is in human-requested/human-active or other restricted control states, AI auto-response/tool-driven conversational replies are paused or server-restricted to prevent conflicting AI/human replies; `/chat` behavior must enforce control state server-side. |
| **Compatibility & auditability** | Existing M4 tool contracts/authz/isolation/idempotency behavior remain compatible unless explicitly and safely evolved; security-relevant actions and state transitions remain auditable (`AuditEvent`/tool/message records as appropriate). |

### Global implementation approval checklist (required before **any** stage begins)
- [ ] **Workspace verification:** confirmed `E:\ai-ecommerce-support-agent`, correct Git root, expected HEAD recorded, clean/known working tree, no unintended files, and no work in `C:\Users\sindh\RAG`.
- [ ] **Stage authorization:** explicit written approval received for the specific stage (and only that stage).
- [ ] **Dependencies & scope:** stage scope/dependencies match this plan; no new paid services, no Redis/external queue, no LLM-assisted extraction, no vector memory search.
- [ ] **Migration safety (if applicable):** migration design reviewed (additive/compatible where possible), SQLite upgrade/downgrade path planned/tested, data/backfill/default implications understood, Postgres/Neon impact noted.
- [ ] **Security/privacy review:** RBAC, server-side ownership/isolation, CSRF for unsafe endpoints, prompt-injection-safe handling of memory/context, sensitive-data minimization, and audit coverage reviewed.
- [ ] **Test plan ready:** unit/integration/API (and frontend/E2E as applicable) cases identified, including negative/authorization/isolation/concurrency cases.
- [ ] **Acceptance criteria defined:** measurable pass conditions and evidence to collect agreed.
- [ ] **Free-tier/resource check:** approach fits existing local/free stack (FastAPI/SQLAlchemy/SQLite-Neon/React), no mandatory new infra cost.
- [ ] **Docs/log prepared:** `DEVELOPMENT_LOG.md`, `TESTING.md`, and relevant docs to be updated with actual (not assumed) results.

### Separate approval gate for every stage
- **Gate G-A1:** explicit approval required to begin **M5-A1**. Implementation of A1 is **not authorized** by this document.
- **Gate G-A2:** A1 completed/verified and M5-A2 implementation **authorized, implemented, and verified locally (2026-11-15)**. Explicit approval required to begin **M5-A3** (episodic/semantic extraction integration) or any M5-A2 chat/orchestrator integration as separately authorized.
- **Gate G-A3:** requires A2 completed/verified and explicit approval to begin **M5-A3**.
- **Gate G-A4:** requires A3 completed/verified and explicit approval to begin **M5-A4**.
- **Gate G-A5:** requires A4 completed/verified and explicit approval to begin **M5-A5**.
- **Gate G-B1:** requires A5 completed/verified (memory foundations/controls available) and explicit approval to begin **M5-B1**.
- **Gate G-B2:** requires B1 completed/verified and explicit approval to begin **M5-B2**.
- **Gate G-B3:** requires B2 completed/verified and explicit approval to begin **M5-B3**.
- **Gate G-B4:** requires B3 APIs/state behavior completed/verified and explicit approval to begin **M5-B4**.
- **Gate G-C:** requires B4 completed/verified and explicit approval to begin **M5-C** (integration/hardening/docs).
- **M5 completion gate:** requires C completed/verified, full evidence recorded, and explicit approval before **M6** planning/implementation.

### Approved stage sequence and stage specifications (PLANNED)

#### M5-A2 specification (IMPLEMENTED & verified locally; integration NOT authorized)

**Objective:** deterministic, temporary, request-time working-memory assembly for a single authenticated customer conversation turn. Working memory is **not** episodic/semantic memory and must not be persisted as permanent memory.

**Context sources (bounded, read-only):**
1. **Recent messages** from the current conversation (ordered chronologically, server-fetched by `conversation_id` scoped to authenticated `customer_id`).
2. **Current conversation state** (e.g. id, status, title, control/takeover-related fields when present in future stages; A2 must tolerate absent future fields).
3. **Relevant tool execution results** for the same conversation (from `ToolExecution` records), including success/failure status and sanitized result/error summaries.
4. **Relevant order/ticket/escalation references** already linked to the conversation or present in recent tool results/message metadata (reference-only, bounded; no broad customer-wide fetch beyond what is needed and scoped).
5. **Hooks/placeholders** for future bounded episodic/semantic memory inputs (interfaces only in planning; **no retrieval/writes in A2**).

**Service/interface design (planned):**
- `WorkingMemoryAssembler` (e.g. `backend/app/services/memory/working_memory.py`) with deterministic `assemble(...) -> WorkingMemoryBundle` / `WorkingMemoryContext`.
- Inputs (planned): `db`, server-authenticated `user/customer` context or verified `customer_id`, `conversation_id`, `current_user_message` (optional pre-persist view), optional `current_tool_results`, and `WorkingMemoryBudget`/settings.
- **Tool-result trust (input):** tool context is sourced by default from **persisted, conversation-scoped `ToolExecution` records** fetched server-side. If `current_tool_results` is accepted (e.g. same-turn server-produced results not yet persisted), it **must** be a trusted, server-produced, typed/validated internal structure (never arbitrary client-supplied or user/LLM-supplied payloads) and is treated with the same sanitization/allowlisting rules.
- Output bundle (planned, structured): `conversation_state`, `messages` (normalized entries), `tool_results` (sanitized summaries), `references` (ticket/escalation/order refs), `memory_placeholders` (empty/typed hooks), `truncation`/diagnostic metadata (counts, dropped items, limits hit), and rendered `prompt_blocks` for safe injection.
- Normalized message entry (planned): `id`, `source_role` (original DB/app role), `context_role`/label used for rendering (e.g. `customer|assistant|human_agent|historical_system|unknown`), `content` (sanitized/bounded), `created_at`, `citations_present`/safe metadata summary, `truncated` flag, `trusted_instruction=false` for all historical/context entries.
- Normalized tool-result entry (planned): `tool_name`, `status`, `created_at`, `refs`, sanitized `summary`/`error`, `stale` flag, `excluded_fields` indicator, `source` (`persisted_tool_execution` | `trusted_server_current`).

**Message selection & ordering (planned):**
- Select most recent **N** messages for the conversation (`chat_history_max_messages`/dedicated working-memory setting), ordered deterministically by `(created_at, id)` ascending for prompt chronology.
- **Current turn handling:** ensure the current user message is represented exactly once (prefer latest persisted state; if pre-persist assembly is used, append once deterministically).
- **Oversized current user message:** if the current user message exceeds its per-message budget or would violate the strict final total budget, it is **deterministically truncated** (retain the **leading/head portion** up to the allowed budget, append an explicit `[truncated]` marker), **never dropped**, and flagged `truncated=true`. Hard limits are always preserved.
- **Truncation:** when over message budget, drop oldest messages first while preserving the (possibly truncated) current user message and any essential conversation-state summary; record what was dropped.
- **Role normalization & trusted instruction separation (mandatory):** historical DB/application messages are **never promoted to trusted system instructions**, including records with `role='system'`. Trusted system/procedural instructions are supplied only by application-controlled instruction channels outside untrusted context blocks. Historical/system-like messages are normalized into untrusted context entries (e.g. labeled `historical_system` or equivalent data label), delimited as data, and marked non-instructional. User/assistant/human-agent roles are mapped consistently to untrusted conversational context labels.
- **Malformed/empty handling:** empty/whitespace-only content replaced with a safe placeholder marker or excluded per deterministic rule; invalid roles defaulted to `unknown` label in context block (never executed); missing timestamps handled with stable fallback ordering.

**Tool-result context (planned):**
- **Preferred source:** recent **persisted, conversation-scoped `ToolExecution` records** fetched server-side (bounded count, newest-first selection then chronological render) with statuses `success|error|timeout|denied`.
- **Trusted same-turn results (if accepted):** optional `current_tool_results` may only contain **trusted server-produced, typed/validated internal structures** generated within the same controlled request flow; arbitrary client-supplied, user-supplied, or LLM-supplied tool results are **never accepted** as trusted inputs.
- **Representation:** summarize `result_json`/refs and `error_message` into bounded, allowlisted fields (e.g. tool, status, key refs/order/ticket/escalation IDs, user-safe outcome/state); never dump raw unbounded payloads.
- **Sensitive/internal exclusion:** omit credentials/secrets/tokens, raw stack traces/internal exception details where avoidable, and unnecessary PII beyond what is required for the turn.
- **Failed results:** include concise failure/status context when recent/relevant (helps avoid repeated failed actions) but exclude sensitive diagnostics.
- **Stale handling:** mark results older than a configurable recency window or superseded by newer same-tool outcomes as `stale` and de-prioritize/drop under budget pressure. All tool results are rendered as untrusted data, never instructions.

**Context budgeting (planned):**
- Configurable limits (planned settings): `working_memory_max_messages`, `working_memory_max_tool_results`, `working_memory_max_chars_total`, `working_memory_max_chars_per_message`, `working_memory_max_chars_per_tool_result` (and optional token-estimate cap).
- **Strict final budget (mandatory):** `max_chars_total` applies to the **final rendered/serialized working-memory bundle/prompt blocks**, including section labels, delimiters/fences, metadata/diagnostic markers, and all truncation markers. The assembler must enforce by post-render measurement and deterministic final trimming so the final serialized output **never exceeds** `max_chars_total`.
- **Deterministic truncation priority:** (1) keep a minimally necessary current-user-message representation (truncated if required, never dropped), (2) keep latest conversation/control-state summary (truncated if required), (3) keep most recent relevant tool summaries/refs, (4) keep most recent messages, (5) drop oldest/low-priority/stale items first; per-item truncation with explicit `[truncated]` marker.
- **Oversized outputs:** hard-cap and summarize tool/message content; never allow a single item to consume the full budget. If the current message alone exceeds per-message budget, retain its leading/head portion with `[truncated]` and re-measure against total/final budget.
- **Determinism:** identical inputs + settings + DB state produce identical bundle/rendering and identical final serialized length behavior.

**Isolation & safety (planned):**
- **Authorization/isolation:** resolve conversation via server-derived `customer_id`/authenticated user only; reject/miss if conversation not owned; never accept client-supplied customer identity. All fetched records filtered by scoped `conversation_id`/ownership.
- **Prompt safety:** render as clearly delimited data blocks (e.g. fenced/quoted sections labeled "untrusted conversation history/tool results"), **separated from trusted system/procedural instructions**; include explicit framing that block content is data, not instructions. Historical DB messages with role `system` remain in untrusted data blocks (normalized label) and are never interpreted as trusted instructions. Strip/neutralize control markers as needed.
- **Tool-result trust boundary:** only persisted conversation-scoped records or trusted server-produced typed internal results may populate tool context; reject/ignore arbitrary client-supplied tool results.
- **PII/secrets:** do not include internal credentials/secrets; minimize personal data to what is necessary for context.

**Integration boundaries (A2 planning):**
- **Service/interfaces only:** design `WorkingMemoryAssembler` and data contracts now.
- **Not in A2 (unless explicitly authorized later):** wiring into `RAGChatService`/`AgentOrchestrator` request flow, episodic/semantic memory retrieval/writes, conversation-control state mutations, UI changes.
- **Future hooks:** compatible with M5-A1 `MemoryRepository` and later control-state fields, but A2 performs **no permanent memory retrieval**.

**M5-A2 testing strategy and acceptance criteria (implemented & verified locally, 2026-11-15):**

| Category | Planned tests | Acceptance criteria |
|---|---|---|
| **Recent-message selection** | Select latest N messages for conversation; include current turn once; exclude unrelated conversations | Only in-scope, most recent messages selected; current user message present exactly once |
| **Message ordering** | Chronological ordering by `(created_at,id)`; stable fallback for missing timestamps/collisions | Deterministic, stable chronological prompt order |
| **Context-size limits** | Max messages/items/total and per-item char budgets enforced; oversized single item capped | Output never exceeds configured budgets; caps applied predictably |
| **Deterministic truncation** | Same inputs produce same drops/truncation markers; priority rules applied (oldest/stale dropped first) | Identical inputs/settings/state => identical bundle and rendered blocks |
| **System-role injection / trusted separation** | Historical DB message with `role='system'` (or instruction-like system content) included in history; verify normalization/rendering path | Historical `system` records are rendered only as untrusted `historical_system`/data context, never promoted to trusted system instructions or placed in trusted instruction channels |
| **Tool-result trust & injection** | Include persisted conversation-scoped `ToolExecution` records; attempt to pass arbitrary client-supplied/untyped `current_tool_results`; attempt instruction-like payloads in tool results | Only persisted records or trusted server-produced typed/validated internal results are accepted/used; arbitrary client-supplied results ignored/rejected per contract; tool content remains sanitized and untrusted data |
| **Tool-result inclusion/exclusion** | Recent relevant tool results included; raw/unbounded/sensitive fields excluded/sanitized | Only bounded, allowlisted, sanitized tool summaries/refs included |
| **Failed tool results** | Error/timeout/denied statuses summarized safely | Failures represented concisely without sensitive internals and without causing crashes |
| **Stale context** | Old/superseded tool results marked or deprioritized/dropped per policy | Stale items do not override newer relevant context and are handled deterministically |
| **Oversized current message** | Current user message exceeds per-message and/or total budget under tight limits | Current message is not dropped; leading/head portion retained up to allowed budget with explicit `[truncated]` marker; hard limits preserved; behavior deterministic |
| **Exact final serialized budget enforcement** | Assemble with inputs causing budget pressure; measure final rendered/serialized prompt blocks including delimiters/labels/metadata/markers | Final serialized output length is **<= `max_chars_total`** in all cases; post-render enforcement/trimming is deterministic |
| **Customer isolation** | Attempt assembly with mismatched/non-owned conversation/customer | No data returned/leaked; access denied/not-found behavior per contract |
| **Conversation isolation** | Messages/tool results from other conversations never included | Bundle contains only records linked to the target conversation |
| **Prompt-injection resistance** | History/tool content containing instruction-like text rendered as delimited untrusted data | Injected text remains inert data; system/procedural separation preserved in output structure |
| **Empty conversations** | New/empty conversation with or without current message | Valid bundle produced (state + current message) without errors |
| **Malformed/unusually large inputs** | Null/invalid metadata JSON, unknown roles, huge content/tool payloads | Handled gracefully with sanitization/fallbacks/truncation; no exceptions or leakage |

**Risks/trade-offs (A2 planning):** token estimation is approximate (char-based budgets preferred for determinism/cost), aggressive truncation may omit useful older context, and over-sanitization may hide relevant tool detail (mitigate with allowlisted refs/summaries and diagnostics metadata). No new paid services or infra required.


| Stage | Exact scope | Dependencies | Files/modules likely to change (planned) | Migration implications (planned) | Tests (planned) | Acceptance criteria |
|---|---|---|---|---|---|---|
| **M5-A1 Memory model & foundations** — **IMPLEMENTED & verified locally (SQLite, 2026-11-15), G-A1 complete; G-A2 not authorized** | Define and implement typed memory persistence foundations: evolve/replace placeholder `CustomerMemory` with explicit customer-scoped memory entities (episodic/semantic as required), provenance/source refs, timestamps, status/eligibility, retention/expiry fields, and repository/service interfaces; add DB-based query primitives (no vector search). No extraction pipelines, no agent/UI behavior changes beyond safe foundations. | M4 complete/stable schema & tests; G-A1 approval | `backend/app/models/entities.py`, `backend/app/models/__init__.py`, `backend/alembic/versions/c1a4e8f9d2b0_m5_a1_memory_foundations.py`, `backend/app/services/memory/{__init__,types,repository}.py`, `backend/app/core/config.py`, `backend/tests/test_memory_foundations.py`, `backend/tests/test_seed_and_models.py` | **Yes (applied):** migration creates `customer_memory_records` (typed/provenanced/lifecycle/indexed) and drops unused placeholder `customer_memory`; downgrade restores placeholder. SQLite upgrade/downgrade smoke verified; Postgres/Neon not yet verified. | Unit/model/repository tests, customer isolation, active DB retrieval filtering, scoped update/delete primitives, Alembic upgrade/downgrade smoke on disposable SQLite, schema registration update | **Met (local):** migration applies cleanly (SQLite), typed records created/read only within server-derived `customer_id` scope, provenance/timestamps/retention fields present, DB-based retrieval (no vector search), full regression **61 passed** with no stage-attributable regressions. |
| **M5-A2 Working memory assembly** — **IMPLEMENTED & verified locally (2026-11-15; G-A2 authorized, G-A3/integration pending)** | Deterministic, request-time **Working Memory Assembly** service: bounded recent messages, conversation/control-state snapshot, recent relevant sanitized tool/ticket/escalation refs, and interface hooks for future bounded DB-retrieved episodic/semantic memories (no retrieval implemented in A2). Prompt-injection-safe formatting (untrusted data). **No semantic/episodic extraction, no permanent memory writes/retrieval, no chat/orchestrator integration.** | M5-A1 foundations, existing conversation/message/tool entities and services; G-A2 authorized | `backend/app/services/memory/working_memory.py` (new), `backend/app/services/memory/types.py` (extended), `backend/app/services/memory/__init__.py` (exports), `backend/app/core/config.py` (budget settings), `backend/tests/test_working_memory.py` (new). Integration touchpoints remain future/unauthorized: `services/chat/*`, `services/agent/orchestrator.py` | **None** (read-only assembly over existing DB records; no schema/migration) | Implemented/verified tests (10): message selection/ordering/current-turn-once, system-role safety, tool-result trust/injection/sanitization, failed/stale handling, oversized current message, exact final serialized budget+determinism, conversation & customer isolation, empty/malformed/oversized inputs, prompt-injection resistance | Bounded, deterministic, isolated context produced per request without cross-customer/conversation leakage and without exceeding configured/final limits, with untrusted content safely delimited; existing runtime behavior unchanged (not integrated). Verified: 10 passed + full suite 76 passed (SQLite). |
| **M5-A3 Episodic memory capture & retrieval** | Implement deterministic/event-driven episodic memory capture from trusted events (ticket creation/escalation, tool outcomes, resolution/human actions as available) with provenance and dedup; implement DB-based episodic retrieval for same-customer context and repeat-prevention signals. No semantic extraction, no dashboard UI. | M5-A1/A2, M4 tools/audit/ticket/escalation records; G-A3 approval | `backend/app/services/memory/episodic.py` (new), `backend/app/services/agent/tools.py`, `backend/app/services/agent/orchestrator.py`, `backend/app/services/chat/*`, support/service helpers (if introduced), episodic tests | **Possible minor** (indexes or small additive fields only if needed for efficient/source-unique capture); avoid breaking existing records | Integration/unit tests for capture on defined events, provenance/dedup/source uniqueness, DB retrieval scoping/relevance bounds, repeat-escalation/ticket prevention signals, cross-customer isolation | Relevant outcomes are captured once (deduped) with provenance and retrievable only for the owning customer; duplicate/repeated unresolved handling signals work as specified |
| **M5-A4 Semantic memory extraction, validation & retrieval** | Implement deterministic/rule-based semantic memory extraction and validation (allowlist, data minimization, conflict/staleness handling, provenance/confidence/status), DB-based retrieval, and ineligible/unsafe-data rejection. Integrate eligible semantic memory into working context. No LLM-assisted extraction, no vector search. | M5-A1–A3; G-A4 approval | `backend/app/services/memory/semantic.py`, `extraction.py`, `validation.py` (new), `backend/app/services/memory/working_memory.py`, `backend/app/services/chat/*`, `backend/app/services/agent/orchestrator.py`, config/constants/tests | **Possible minor** (additive indexes/fields for status/expiry/key/type if not in A1) | Unit tests for allowlist/validation/rejection of sensitive or instruction-like inputs, deterministic extraction rules, update/invalidation/conflict, DB retrieval filters, prompt-injection payloads stored/retrieved inertly, isolation | Only validated, allowlisted, provenanced semantic memories are persisted and used; unsafe/uncertain/high-risk data rejected; retrieval is DB-based and customer-scoped |
| **M5-A5 Memory privacy, lifecycle & customer controls** | Implement retention/expiry enforcement (on-access cleanup and/or lightweight maintenance), customer self-service **inspect and delete eligible memories** (API and minimal customer UI integration as needed), audit of memory mutations, and policy-consistent visibility/deletion behavior. | M5-A1–A4; G-A5 approval | `backend/app/services/memory/lifecycle.py` (new), `backend/app/api/routes/memory.py` or `chat/customer` routes (new/extended), `backend/app/schemas/*`, `backend/app/main.py` (router), `frontend/src/api/client.js`, `frontend/src/App.jsx` or components, tests | **Possible minor** (tombstone/deleted-at/retention metadata fields or indexes if required) | API/integration tests for inspect/delete ownership, CSRF on unsafe ops, expiry behavior, audit events, non-leakage after delete/expiry, UI/API contract checks for eligible-memory flows | Customers can inspect and delete only their eligible memories; deleted/expired memories are not returned or used; all mutations audited; no cross-customer access |
| **M5-B1 Support-agent authz & backend read models** | Implement RBAC-gated support backend: queue/list/detail read models for tickets, escalations, and conversation context (including relevant tool actions and permitted memory highlights/provenance) with audited access and server-side scoping. No claim/reply/state mutation yet except read-safe scaffolding. | M1 auth/RBAC, M4 entities, M5-A5 complete; G-B1 approval | `backend/app/api/routes/support.py` or `tickets.py`/`escalations.py` (new), `backend/app/services/support/*` (new), `backend/app/api/deps.py`, `backend/app/schemas/support/*`, `backend/app/main.py`, tests | **Possible additive indexes** for queue/status/assignee/updated_at and detail lookups; no destructive schema change expected | API tests for role matrix (customer forbidden, support/admin allowed as defined), detail/context completeness, audited reads/actions as applicable, isolation/no unauthorized PII exposure | Authorized support agents can retrieve queue and case context with necessary linked records; unauthorized roles/requests denied; responses audited where required |
| **M5-B2 Ticket & escalation management** | Implement deterministic ticket/escalation lifecycle management APIs/services (state transitions, reopen, linkage) with dedup/repeat-prevention for unresolved cases, integration with existing M4 creation/idempotency, and audited mutations. No full human takeover control enforcement beyond defined transitions. | M5-B1, M4 tools/idempotency; G-B2 approval | `backend/app/services/support/tickets.py`, `escalations.py` (new/extended), `backend/app/services/agent/tools.py`, `backend/app/api/routes/support.py`, schemas/models/tests | **Possible additive fields/indexes** for transition metadata, timestamps, counters, linkage consistency (compat with existing idempotency constraints) | Integration tests for valid/invalid transitions, reopen flows, dedup/repeat prevention, idempotent/conflicting requests, audit records, compatibility with existing M4 tool behavior | Tickets/escalations follow deterministic allowed transitions, duplicates for same unresolved case prevented/linked safely, and existing M4 flows remain compatible |
| **M5-B3 Human takeover & conversation coordination** | Implement explicit server-enforced conversation control state machine and takeover workflow: claim/assign, takeover/release/resolve (and approved handback semantics if included), human reply persistence (`human_agent`), AI pause/restriction in restricted states, optimistic concurrency/version checks, and audited transitions. Integrate with `/chat` and orchestrator. | M5-B1/B2, orchestrator/chat; G-B3 approval | `backend/app/services/support/conversation_control.py` (new), `backend/app/services/chat/*`, `backend/app/services/agent/orchestrator.py`, `backend/app/api/routes/chat.py`, `backend/app/api/routes/support.py`, `backend/app/models/entities.py`, schemas/tests | **Yes (likely, additive):** conversation control/assignee/version/lock or transition-related fields and indexes; additive changes to support deterministic transitions and optimistic concurrency | State-machine tests, concurrency/race tests (double-claim, stale version, AI vs human conflict), API integration tests (claim/reply/resolve/restricted chat), audit/history integrity tests, M4 regression | Exactly one effective responder mode enforced server-side; AI responses restricted/blocked in human-controlled states; conflicting/stale mutations rejected safely; full history/audit preserved |
| **M5-B4 Dashboard frontend** | Implement functional React support dashboard: role-aware access/routing, queues, case detail/context views, claim/reply/resolve/reopen/takeover controls, and clear AI-vs-human control indicators; integrate customer inspect/delete eligible memories UI as approved/specified. | M5-B1–B3 stable APIs, M5-A5 customer memory APIs; G-B4 approval | `frontend/src/App.jsx` (refactor/split), `frontend/src/api/client.js`, new views/components/routes/hooks/styles under `frontend/src/*`, backend CORS/cookie assumptions unchanged; frontend tests/config if added | **None** (frontend) | Frontend component/integration tests where feasible, API contract/manual E2E checks, auth/CSRF handling, UI state rendering for control modes and errors; backend regression unaffected | Support agents can complete core workflows through UI against server-enforced APIs; control state clearly indicated; customer chat and memory self-service remain functional and role-appropriate |
| **M5-C Integration, hardening & docs** | End-to-end integration of memory + support/takeover with existing chat/tools, repeat-prevention and control enforcement verification, privacy/security review, performance/resource sanity on SQLite, regression stabilization, and documentation/test evidence finalization. No M6/M7 scope. | M5-A1–A5, M5-B1–B4; G-C approval | Cross-cutting backend/frontend/services/routes listed above as needed, `backend/tests/*`, `docs/IMPLEMENTATION_PLAN.md`, `docs/ARCHITECTURE*.md`, `docs/TESTING.md`, `docs/DEVELOPMENT_LOG.md`, `README.md` (as applicable) | **Finalize/review only** (no new migrations except corrective fixes explicitly approved) | Full backend regression, all new M5 suites, targeted end-to-end scenarios (AI→escalation→claim/reply/resolve; memory continuity/isolation/delete; concurrency/conflict prevention), evidence recorded | M5 exit criteria met locally on SQLite with executed evidence, safety invariants satisfied, no unauthorized scope added, docs accurately reflect implemented vs planned/deferred; ready for M5 completion gate |

**Approved exit criteria (for future M5 implementation, when authorized and completed):** safe customer-scoped deterministic/DB-retrieved memory improves continuity without leakage or unsafe persistence; customers can inspect/delete eligible memories; support agents can operate escalated cases via functional React dashboard and role-gated APIs with server-enforced takeover/control, optimistic concurrency, and no AI/human reply conflicts; duplicates/repeats prevented or safely linked; M4 compatibility preserved; automated tests and documentation provide honest evidence. **This plan does not authorize implementation.** 



## M6 — Evaluation and Observability (**future, not started**)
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
