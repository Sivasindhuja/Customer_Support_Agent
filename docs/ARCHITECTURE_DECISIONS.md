# Architecture Decisions (ADR Log) — M0 (Finalized for M1 start)

> Status: **resolved/open decisions finalized (pending your approval to begin M1).** Decisions are based on spec constraints and publicly available free-tier information reviewed on 2026-11-14; providers/platforms may change terms/limits/availability, so each choice includes verification gates and fallbacks. No application code implemented.

## ADR-001: Single agent with explicit orchestration (not multi-agent)
- **Decision:** Implement one controlled agent workflow/state machine for initial version.
- **Context:** Spec requires single agent; free-tier latency/cost/complexity budgets are tight.
- **Options considered:** (A) Multi-agent specialist roles, (B) Single ReAct-style free loop, (C) Single explicit orchestrator with bounded steps.
- **Rationale:** (C) gives predictability, easier authorization/tool gating, testability, and lower token/latency overhead. (A) adds coordination cost and non-required complexity; (B) risks unbounded behavior and weaker safety.
- **Consequences:** Clear control flow and limits; some flexibility traded for determinism. Multi-agent deferred (see future scope).

## ADR-002: FastAPI (Python) backend
- **Decision:** Python + FastAPI for API, orchestration, retrieval, and evaluation tooling.
- **Rationale:** Strong ecosystem for RAG/evaluation (embeddings, BM25, numpy/FAISS, Pydantic, pytest), rapid typed API development, easy local tooling. Aligns with spec preference.
- **Trade-offs:** Python runtime/memory can be heavy on constrained free hosts; async/background behavior must fit host limits. Mitigation: lightweight deps, lazy loading, measure footprint early.
- **Alternatives:** Node/TS backend (good for edge/Vercel) but weaker local ML/retrieval ecosystem; rejected for M1 unless deployment proof forces reconsideration.

## ADR-003: React + Vite frontend (TypeScript preferred)
- **Decision:** React/Vite SPA, TypeScript where appropriate.
- **Rationale:** Spec preference, fast dev/build, component model suits chat + dashboards, easy static hosting on free tiers.
- **Trade-offs:** Separate deployable artifact if backend hosted elsewhere (CORS/auth config). Keep UI simple and dependency-light.

## ADR-004: Persistence — SQLite local, verified persistent relational store for deployment (no ephemeral-only prod data)
- **Decision:** 
  - **Local/dev:** SQLite as the default relational database (approved "SQLite-first").
  - **Deployment (production/demo hosting):** use a **verified, genuinely free persistent relational database** instead of relying on host filesystem storage. **Selected: Neon Postgres Free** (serverless Postgres, $0 plan) accessed via the same SQLAlchemy/repository abstraction used for SQLite.
  - **Relational source of truth in deployment:** customers/users, orders/products/items, conversations/messages, tickets/escalations, tool executions, audit events, knowledge document metadata/ingestion jobs, chunk records (text/metadata/source refs/version hashes and, where feasible, embedding payloads), evaluation runs/results, and idempotency keys.
  - **Ephemeral host disk policy:** anything stored only on the web host filesystem (e.g. transient caches) is treated as non-durable. Retrieval indexes (Chroma persistence directory, BM25 serialized index) are **rebuildable artifacts** regenerated from persisted DB/source records and bundled seed knowledge on startup or via admin re-ingest when missing/stale.
- **Why:** Render/Vercel/Koyeb free compute tiers provide ephemeral filesystems or limited/non-durable storage for our use; Render free Postgres expires after 30 days (unsuitable). Neon Free provides durable storage with no stated 30-day expiry, scale-to-zero, and standard Postgres connectivity compatible with Python/FastAPI.
- **Neon Free constraints (verified 2026-11-14, subject to change):** 100 projects, 1 GB Postgres storage/project (20 GB total), 100 CU-hours/project/month, autoscaling up to 2 CU, scale-to-zero after 5 min inactivity (resumes on query), 10 branches/project, 5 GB egress/project/month, no credit card required for free plan per docs. Exceeding CU-hours/transfer suspends compute until next period/upgrade; exceeding storage fails writes that increase storage. Data is not deleted by limit hits.
- **Trade-offs:** Neon compute cold resume (few hundred ms typical) + Render web cold start can stack on idle; 1 GB storage and 100 CU-hours sufficient for demo but bounded. Using Postgres in deploy vs SQLite locally requires dialect-safe SQL/migrations and connection pooling awareness (use pooled connection string if needed). Spec lists "Hosted PostgreSQL" among avoided mandatory dependencies; **Neon is selected as a verified free, optional-for-local persistence target (not paid/mandatory)** and is documented transparently as SIMULATED-infra-choice-for-demo-persistence rather than enterprise HA Postgres.
- **Alternatives considered:** SQLite on Render disk (rejected: ephemeral/lost on restart/spin-down), Render Free Postgres (rejected: 30-day expiry + single DB/workspace), Cloudflare D1 (rejected for primary: excellent persistence but backend runtime mismatch for FastAPI + Python retrieval/ML libs on Workers Pyodide/CPU limits), Supabase/Turso/other (kept as fallback investigation if Neon limits prove blocking).

## ADR-005: Vector store — Chroma (persistent local) as KNOW-layer index (user-selected), rebuildable in deployment
- **Decision:** Use **ChromaDB in persistent local/client mode** as the vector/document-chunk retrieval index (semantic search) per user direction. BM25 remains a separate keyword index; RRF fuses results.
  - **Local:** Chroma persisted under project data directory (gitignored) with SQLite-backed metadata as per Chroma local behavior.
  - **Deployment:** Chroma index directory is treated as an **ephemeral, rebuildable cache/artifact** on free hosts; authoritative chunk text/metadata/source/version and embedding records are persisted in the relational DB (Neon). On startup (or admin action) the app detects missing/incompatible index and rebuilds from DB/seed corpus.
- **Rationale:** Satisfies "use chroma as db" request and "lightweight local vector index" constraint (no hosted Qdrant/Chroma Cloud). Strong local-dev ergonomics and fits existing retrieval patterns.
- **Trade-offs:** Chroma adds dependency footprint and in-process memory/startup cost on constrained hosts (Render free). Rebuild-on-start increases cold-start time if index absent (mitigated by keeping demo corpus small/seeded and persisting embeddings in DB to avoid re-embedding when possible). Not horizontally scalable.
- **Interfaces:** keep `VectorIndex` abstraction so Chroma can be replaced later (FAISS/pgvector/Qdrant) without changing agent/retrieval logic.
- **Alternatives:** FAISS-cpu (lighter/faster query, more manual persistence), numpy+DB (minimal deps), pgvector on Neon (durable vectors but tighter coupling/query tuning). Chosen now by explicit request with rebuild strategy to satisfy deployment persistence verification. (Supersedes earlier tentative preference; final selection recorded 2026-11-14.)

## ADR-006: LLM providers — modular primary/fallback (free-tier, verified 2026-11-14)
- **Decision:** Provider-agnostic `LLMClient` interface with config-based selection, timeout/rate-limit handling, retries (bounded), and automatic fallback. **No assumption of unlimited free usage.**
  - **Primary (chat/generation/tool-orchestration): Groq API (Free tier)** using `openai/gpt-oss-120b` (production-listed on Groq) as default model.
  - **Fallback: Google AI Studio Gemini Developer API (Free tier)** using `gemini-3.8-flash` (or current stable Flash free-tier model) via Gemini API.
  - **Tertiary/dev fallback (configurable):** OpenRouter free router/models (`openrouter/free` or pinned `:free` models) when Groq/Gemini unavailable — treated as best-effort due to lineup/routing volatility.
- **Why Groq primary:** low-latency inference; documented free-tier access without paid plan for supported models; supports tool use and structured outputs modes (model-dependent, e.g. `strict` on supported gpt-oss models) useful for controlled agent/tool JSON; simple OpenAI-compatible style integration. Fits interactive chat latency goals.
- **Groq Free limits (checked 2026-11-14):** org-level, per-model; for `openai/gpt-oss-120b`/`openai/gpt-oss-20b` documented as ~30 RPM, 1K RPD, 8K TPM, 200K TPD on free plan (subject to change; some docs show additional ITPM/OTPM or header-specific reporting). Limits can be hit by requests, tokens/day, or tokens/minute first; cached tokens may not count per Groq docs. **Implication:** strict prompt/context budgeting, short system/context windows, and graceful degradation/escalation on 429/quota exhaustion are mandatory.
- **Why Gemini fallback:** separate vendor/quota domain; generous token pricing free tier for Flash-class models but **severely constrained request quotas** on free tier and project-level limits that vary/can change (AI Studio rate-limit page authoritative per project). Good fallback for overflow or Groq outage, not a high-throughput replacement.
- **Gemini constraints (checked 2026-11-14):** free-tier access excludes frontier paid-only models; Flash/Flash-Lite free usage subject to RPM/TPM/RPD limits visible in AI Studio and subject to change (recent public reports show very low RPD on some current Flash models). Data-use terms differ by free vs paid tier; avoid sending unnecessary sensitive data. Tool/function-calling and JSON modes supported on capable models but must be validated per chosen model/version.
- **OpenRouter notes (fallback only):** free variants (`:free`) have request caps (e.g. ~20 RPM and 50 RPD below credit threshold / higher daily tier after credits per docs, subject to change) and model availability can churn; not relied on as primary. Useful for experimentation.
- **Trade-offs:** 8K TPM on Groq free for gpt-oss constrains context (retrieved chunks + history + tool traces must be tightly budgeted/summarized). Structured tool-calling reliability varies by model/provider; implement schema validation, JSON repair/retry with bounded attempts, and deterministic fallbacks (clarify/escalate) on parse/validation failure.
- **Implementation rule:** all model calls go through adapter interface; provider/model/temperature/token limits configurable via env; capture model id/config in traces/eval metadata. No paid API keys required.

## ADR-006b: Embedding & reranking models — local, lightweight, optional rerank (separate from LLM)
- **Decision:** Evaluate/select embeddings independently from LLM providers.
  - **Primary embeddings (default): `sentence-transformers/all-MiniLM-L6-v2`** (384-dim, ~23M params, Apache-2.0) run locally via `sentence-transformers`/CPU.
  - **Embedding fallback (configurable): `BAAI/bge-small-en-v1.5`** (384-dim, ~33M, MIT/Apache per distribution, retrieval-tuned) if measurable retrieval-quality gain justifies slightly higher compute/memory.
  - **Reranking: OPTIONAL and disabled by default.** Establish hybrid baseline first: **Chroma semantic search + BM25 + RRF** with measured metrics. Introduce a lightweight reranker only behind config flag after evidence of measurable improvement and confirmation it fits free hosting memory/latency budgets.
  - **Candidate reranker (if enabled later):** small cross-encoder such as `cross-encoder/ms-marco-MiniLM-L-6-v2` or similarly lightweight model, CPU-only, bounded top-k; must be benchmarked in M2/M6 before default-on.
- **Why all-MiniLM-L6-v2 primary:** very small footprint (~80–100MB model, fast CPU inference, low RAM), widely supported, 384-dim keeps Chroma/index small, good enough for demo baseline and free-host constraints. 256-token effective input limit handled by chunking strategy.
- **Why not API embeddings:** avoids external quota/cost/availability coupling for core retrieval; keeps system deployable with only LLM API dependency (and even that swappable). Local embeddings work offline for dev/tests.
- **Trade-offs:** lower semantic quality than larger/newer embedding models (e.g. bge-m3, e5-large, nomic-v2, Qwen3-Embedding) but far lower resource use; English-focused demo acceptable for seeded corpus (can swap via config). Reranker adds latency/memory and model download; therefore opt-in and evidence-gated.
- **Verification gates:** record embedding model id/dimension in index metadata; block index/query if dimension mismatch; benchmark retrieval hit/precision/recall and latency before changing defaults.

## ADR-007: Multi-signal escalation & confidence (no LLM self-report only)
- **Decision:** Escalation/gating based on combined signals: retrieval relevance & evidence coverage, reranker scores (if enabled), groundedness/support checks, tool outcomes, deterministic rules, and explicit user intent; thresholds configurable and evaluated.
- **Rationale:** LLM confidence is unreliable; spec mandates first-class, safe escalation and no repeated escalations/tickets.
- **Trade-offs:** More logic to tune; requires labeled eval scenarios and threshold calibration.

## ADR-008: Deterministic refund eligibility tool (no refund execution)
- **Decision:** `check_refund_eligibility` implemented as deterministic business-rule evaluation over order/policy data; separate from any refund action (none provided).
- **Rationale:** Safety, auditability, and explicit spec prohibition on issuing refunds.
- **Trade-offs:** Rules must be maintained/versioned; edge cases escalate rather than guessed.

## ADR-009: In-process caching and lightweight background work (no external Redis/queue)
- **Decision:** Use in-process caching (bounded) and lightweight background tasks/synchronous ingestion paths as host permits; no mandatory Redis or distributed queue.
- **Rationale:** Free-tier constraint and simplicity.
- **Trade-offs:** Cache not shared across processes/instances; background durability limited. Acceptable for single-instance demo; documented as limitation.

## ADR-010: Structured logging + request tracing as primary observability
- **Decision:** JSON structured logs, correlation/request/conversation IDs, persisted audit/tool/retrieval events, and simple metrics endpoints/views; free/local tools only.
- **Rationale:** Spec requires implemented observability without paid platforms.
- **Trade-offs:** Less powerful than managed APM/distributed tracing; sufficient for demo, debugging, and evaluation capture.

## ADR-011: Evaluation-first quality loop (offline regression + event-based online metrics)
- **Decision:** Versioned scenario dataset, programmatic metrics for objective signals, LLM-as-judge with explicit rubrics for subjective ones (using available free/local judge or clearly labeled method), and regression tests; collect online metrics from real events where possible. No fabricated results.
- **Rationale:** Spec demands measurable behavior across retrieval/answer/tools/agent/ops.
- **Trade-offs:** Judge quality/cost/availability on free tiers may vary; must record evaluation conditions and limitations.

## ADR-012: Idempotency and deduplication for state-changing operations
- **Decision:** Idempotency keys/guards for ticket creation and escalation (and any retryable record creation), plus checks against prior actions in episodic memory.
- **Rationale:** Retries, repeated user messages, and tool failures must not create duplicates (DoD scenarios 8,9,13).
- **Trade-offs:** Additional schema/state logic; essential for correctness.

## ADR-013: Deployment architecture (primary + alternative), free-tier only
- **Decision:** 
  - **Primary (recommended): Render Web Service (Python/FastAPI backend, serves built React/Vite SPA for same-origin simplicity) + Neon Postgres Free (persistent relational DB).** LLM via Groq primary/Gemini fallback; embeddings local (`all-MiniLM-L6-v2`); Chroma/BM25 as rebuildable indexes.
  - **Alternative: Cloudflare Pages (React/Vite static frontend) + Render Web Service (FastAPI API backend) + Neon Postgres Free.** CORS/credentials configured explicitly; same backend/data/model choices.
- **Why primary:** single public URL/app surface reduces CORS/auth complexity for demo; Render natively supports Python web services and Git deploys on free tier; Neon provides verified durable persistence without paid subscription; stack remains deployable with $0 mandatory cost.
- **Why alternative:** better static asset delivery/CDN and frontend/backend separation if SPA hosting needs differ; still fully free-tier.
- **Rejected/not selected now:** Hugging Face Spaces Docker/Gradio compute for this app (Docker/compute Spaces require paid plan for creation in current model; ZeroGPU free path is Gradio/PyTorch-specific, not a fit for FastAPI+Chroma+DB app), Vercel Hobby as stateful backend host (ephemeral `/tmp`, serverless limits ill-suited for persistent SQLite/Chroma/BM25 and rebuild workflows), Render Free Postgres (30-day expiry), Koyeb Free (0.1 vCPU / 512MB / aggressive scale-to-zero, very limited for retrieval+embedding workloads), Cloudflare Workers Python as full backend (Pyodide/stdlib/memory/CPU-time constraints incompatible with FastAPI+sentence-transformers/Chroma/numpy stack).

## ADR-014: Authentication strategy (final for M1)
- **Decision:** **Session-cookie based authentication with server-side session records** (HttpOnly, Secure in HTTPS deploy, SameSite configured for deployment topology).
  - **Flow:** `POST /auth/login` validates credentials (seeded demo users with hashed passwords), creates server-side session tied to user/customer identity and role, sets session cookie; `GET /auth/me` returns identity/role; `POST /auth/logout` invalidates session.
  - **RBAC + isolation:** role claims (`customer`, `support_agent`, `admin`) resolved from server-side user record only. Every customer-scoped query/tool call derives `customer_id` from authenticated session, never from LLM output or request-body identity fields. Support/admin endpoints require corresponding role.
  - **Deployment fit:** same-origin primary architecture allows strict SameSite=Lax cookies; alternative (Pages+Render) uses `SameSite=None; Secure` with explicit CORS allowed origin and credentialed requests over HTTPS.
  - **CSRF:** apply CSRF protection for state-changing cookie-authenticated requests (token/header validation) appropriate to SPA flow.
- **Why over JWT-only for demo:** easy server-side revocation/logout, simpler session invalidation, no token-in-localStorage exposure; aligns with stateless app processes + DB-backed session state.
- **Trade-offs:** requires session store lookup per request (lightweight DB read/cacheable) and careful cross-origin cookie config in alternative deployment. JWT can be revisited if architecture becomes fully decoupled, but not needed now.
- **Security notes:** rate-limit login attempts where feasible, uniform error messages, password hashing (bcrypt/argon2 via maintained lib), secrets via env vars, audit login/logout/failed attempts.

## ADR-015: M2 embedding persistence & index consistency (implemented 2026-11-15)
- **Decision:** store embeddings in durable relational DB as portable binary (`LargeBinary`, float32 numpy bytes) with metadata (model name/version, dim, serialization format, config hash); keep Chroma/BM25 as rebuildable artifacts with `index_states` generation/status tracking, stale marking on mutations/partial failures, and idempotent rebuilds from non-deleted DB chunks (approved-only enforced at retrieval).
- **Rationale:** satisfies "Chroma/BM25 not source of truth", rebuild without model re-run/manual intervention, avoids large JSON vector overhead, and provides recovery path when DB and indexes diverge.
- **Trade-offs:** binary blobs increase DB size vs not storing (but enable rebuild); rebuild-on-change favors consistency over incremental complexity; approved-only filtering at query time means indexes may contain non-approved chunks (admin visibility) but never return them to approved-only queries.
- **Measured evidence (local):** 384-dim MiniLM embeddings, real-model index/query verified, hybrid eval Recall@K/MRR/Precision@K recorded (see `TESTING.md`).

## ADR-016: CSRF enforcement for cookie-authenticated unsafe requests (M2.1, 2026-11-15)
- **Decision:** enforce CSRF at application level via `CSRFMiddleware` for **all unsafe (non-GET/HEAD/OPTIONS) requests carrying a session cookie**. Middleware validates `X-CSRF-Token` against the active DB-backed session; missing/invalid token → 403, invalid/expired cookie session → 401. Requests without a session cookie are not blocked by this middleware (to preserve compatibility with potential future non-cookie authentication schemes).
- **Rationale:** consistent protection for cookie-authenticated state changes (including admin knowledge-management endpoints) without relying on per-route decorators; complements existing session-based auth and server-side RBAC.
- **Trade-offs:** middleware performs DB session lookup for unsafe cookie requests (acceptable for admin/mutating flows); explicit per-route `enforce_csrf` dependency remains compatible/redundant where present. HTTP-level integration tests added to verify behavior and prevent regressions.

## ADR-017 (APPROVED design, M5 — implementation NOT authorized): Memory model, extraction, and retrieval
- **Status:** **approved as architectural design/planning on 2026-11-15; implementation NOT authorized. No code/migrations created.**
- **Approved decisions:**
  1. **Memory extraction: deterministic.** Episodic memory is event-driven/deterministic from trusted existing records (tool executions, tickets/escalations, conversation outcomes, human actions). Semantic memory extraction is deterministic/rule-based with strict allowlists/validation/provenance. **LLM-assisted extraction is not approved for M5.**
  2. **Memory retrieval: database-based; no mandatory vector search.** Working memory assembled per request from DB-backed conversation/tool/memory records; episodic/semantic retrieval uses DB filtering + recency/keyword/importance/type/status criteria. No embeddings/vector index for memory in M5.
  3. **Customer memory self-service: inspect and delete eligible memories.** Server-enforced, customer-scoped APIs/UI behavior (as staged) to view and delete eligible semantic/customer memories with provenance-aware handling, audit, and CSRF/authz on unsafe operations.
- **Design details (approved direction):**
  - Evolve placeholder `customer_memory` into typed, customer-scoped memory records (episodic/semantic at minimum) with provenance, timestamps, status/confidence (where applicable), retention/expiry, and source refs (additive migration planned in implementation, per-stage approval required).
  - **Working memory:** deterministic per-request assembly (recent messages/state/tool results + bounded retrieved memories), no persistent working-memory fact table required.
  - **Privacy/safety:** data minimization, default exclusion of sensitive/high-risk data, retention/expiry, server-side isolation, auditable mutations, and prompt-injection-resistant handling (memories treated as untrusted data, never instructions).
  - **Procedural memory:** remains explicit and controlled (code/config/prompts), never agent-learned/self-modified.
- **Rationale:** auditable/testable behavior, low operational risk, and compatibility with existing free-tier stack (FastAPI/SQLAlchemy/SQLite-Neon/React) without paid dependencies.
- **Implementation constraints:** no app code or migrations until explicit per-stage implementation authorization; each stage requires its own approval gate and verification against safety invariants.

## ADR-018 (APPROVED design, M5 — implementation NOT authorized): Human takeover, conversation control, and concurrency
- **Status:** **approved as architectural design/planning on 2026-11-15; implementation NOT authorized. No code/migrations created.**
- **Approved decisions:**
  1. **Conversation control: explicit server-enforced state machine.** Conversation control/takeover is governed by deterministic, server-side transitions with actor attribution and audit events (not UI-only). Canonical states/transitions to be finalized at implementation stage spec but must enforce single-controller semantics and AI restriction during human control.
  2. **Concurrency: optimistic locking/version checks.** Claim/takeover/reply/resolve/reopen and other conflicting mutations use optimistic concurrency/version checks (and idempotent operations where applicable) to prevent double-claim, stale updates, and AI/human reply races.
  3. **Support dashboard: functional React dashboard.** Minimal functional support-agent dashboard in the existing React/Vite frontend, consuming role-gated backend APIs; server remains the authorization and state source of truth.
- **Design details (approved direction):**
  - **AI behavior:** when escalated/human-active (or equivalent restricted states), AI auto-response generation is paused or server-restricted; human replies stored as `human_agent` messages with preserved history.
  - **Integration with M4:** reuse/extend existing `SupportTicket`, `Escalation`, `ToolExecution`, and `AuditEvent` records and idempotency patterns; prevent duplicate tickets/escalations for the same unresolved conversation/issue via lookup/link-and-reuse rules.
  - **APIs/UI:** RBAC-gated support endpoints and dashboard views for queue/detail/claim/reply/resolve/reopen/takeover with clear control-state indication; CSRF on unsafe cookie-auth actions.
  - **No Redis/external queue required** for M5 by default.
- **Rationale:** safe, auditable AI-human collaboration without conflicting replies, aligned with existing session/RBAC/CSRF/idempotency patterns and free-tier constraints.
- **Implementation constraints:** no implementation without explicit per-stage authorization; all transitions/conflict handling must be server-enforced and tested. 


## Open decisions (to validate during M3+ / deployment)
- **Postgres/Neon runtime (carryover):** run M2 migration and full pytest on PostgreSQL/Neon; validate binary/`LargeBinary`, pooling, cold-resume.
- **Render Free fit:** measure true RSS/install/startup on target image (M2 recorded indicative local timings/sizes only).
- **Groq/Gemini (M3):** confirm live model IDs, tool-calling/JSON behavior, quotas; keep config-driven fallbacks.
- **Reranker:** remains OFF; enable only with measured gain and acceptable resource cost.
- **Retrieval gating:** M2 returns top-k without relevance-threshold gating; M3+ agent must apply evidence/groundedness/escalation signals for no-answer cases.
- **M5 planning (approval required before implementation):** ADR-017/ADR-018 choices above (memory schema/extraction/retrieval/privacy scope, conversation control states, concurrency model, AI handback, customer memory self-service, support dashboard scope).
- **M5-A2 (no new ADR required; implemented & verified locally, integration G-A3+ pending):** working-memory assembly implemented as deterministic, request-time, DB/read-only context with budgets, isolation, prompt-safe untrusted-data formatting, trusted-instruction separation for historical `system` messages, trusted/persisted-only tool results, deterministic oversized-current handling, and strict final serialized budget enforcement (within ADR-017). No chat/orchestrator integration, no extraction/permanent memory retrieval/writes authorized. 

