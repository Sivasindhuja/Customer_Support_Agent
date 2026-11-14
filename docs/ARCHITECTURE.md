# Architecture (M0 Proposal)

## 1. Architectural style
- **Monorepo-style application** (single deployable unit preferred for free-tier simplicity): Python FastAPI backend + React/Vite frontend.
- **Single agent, explicit orchestration** (KARC): deterministic workflow/state machine in application code; LLM used for understanding, grounded generation, and constrained tool-selection assistance — never as the sole authority for authorization, policy enforcement, or confidence.
- **Modular boundaries:** retrieval, agent, tools, memory/persistence, auth, observability, and evaluation separated behind interfaces to allow local/free substitutions and future upgrades without rewrites.

## 2. KARC layers

### KNOW — Knowledge & Retrieval (M2 implemented locally)
**Responsibilities:** help-center ingestion, chunking, embeddings, indexing, hybrid retrieval, reranking, source attribution.
- **Ingestion pipeline:** validate (type/size, TXT/MD/PDF) → extract text + metadata → deterministic chunking (configurable size/overlap, char positions/hashes) → local embeddings → persist **durable DB records** (original/extracted content, document/chunk metadata, versions/hashes, embedding payloads) → rebuild/update **Chroma** + **BM25** → record ingestion job/status/errors. Supports upload, list, status, delete, re-ingest/update, approve, and index rebuild.
- **Retrieval baseline (implemented, reranker OFF):** query → parallel **semantic search (Chroma)** + **BM25 keyword retrieval** (SKU/term-friendly tokenization + tie-break) → **Reciprocal Rank Fusion (RRF)** → dedup/sensible ordering → top-k results with **document+chunk attribution** and component scores. **Customer-facing retrieval must be approved-only**; admin retrieval can inspect broader scope as needed.
- **Reranking (optional, off by default):** no cross-encoder enabled; baseline established/measured in M2. Enable only with measured gain and acceptable resource cost.
- **Storage/indexing (as built):**
  - **Relational source of truth:** `knowledge_documents` (durable original/extracted content, status/approval/version/hash, index generation), `knowledge_chunks` (text, positions, hashes, **binary embedding blob** + model/dim/format/config hash), `ingestion_jobs`, `index_states` (generation/status/config hash/stale tracking).
  - **Embedding storage:** portable `float32` numpy bytes in `LargeBinary` (not large JSON vectors) with metadata for rebuild/compatibility.
  - **Vector index:** **ChromaDB persistent local/client** (rebuildable artifact).
  - **Keyword index:** BM25 persisted artifact (rebuildable).
  - **Consistency:** no atomic DB+Chroma+BM25 assumption; mutations mark stale, indexes rebuilt from durable DB (idempotent), deleted/superseded chunks excluded from retrieval.
- **Security:** admin-only knowledge management (server-side RBAC), upload validation, uploaded content treated as untrusted data.
- **Interfaces:** modular services/adapters (`extractor`, `chunker`, `embedding provider` lazy/cached, `vector index`, `bm25 index`, `hybrid retriever`, ingestion/index manager) to allow future swaps.

### ACT — Permitted actions (4 tools)
**Responsibilities:** deterministic, authorized operations exposed to the agent via strict schemas.
1. `lookup_order(order_id, customer_context)` → status/date/items/payment/shipping/ETA; customer-isolated.
2. `check_refund_eligibility(order_ref, customer_context)` → eligible/reason/policy/next steps; **deterministic rules only; NEVER issues refunds**.
3. `create_support_ticket(...)` → ticket_id/status/timestamp; idempotent, duplicate-preventing.
4. `escalate_to_human(...)` → escalation_id/queue/status; packages summary, reason, refs, prior actions.

**Tool framework:** schema validation (Pydantic/JSON-schema), server-side authz & ownership checks, timeouts, bounded retries (safe/idempotent only), structured errors, audit events, idempotency keys for record-creating actions. Tool args from model are untrusted inputs.

### REMEMBER — Memory & persistence
- **Working memory (conversation-scoped):** recent messages, retrieved evidence, tool results, current intent/slots; loaded per request from DB (stateless handlers).
- **Episodic memory:** prior interactions, tickets, escalations, actions already performed for the conversation/customer (queried as needed, bounded).
- **Semantic/customer memory:** limited relevant preferences/context (e.g. preferred contact, recurring issue tags) stored explicitly with consent/scope; optional and minimal initially.
- **Procedural memory:** behavior instructions and business rules kept in explicit prompts/templates and deterministic code/config — no autonomous self-modifying procedures.
- **Persistence (finalized):**
  - **Local/dev:** **SQLite** (approved SQLite-first) via repository/ORM abstraction.
  - **Deployment:** **Neon Postgres Free** (verified free, persistent) as relational store; same abstraction/migrations target dialect-safe behavior. Host filesystem is not relied on for durable app data.
  - **Durability model:** relational DB is source of truth for app state and knowledge metadata/chunks (and embedding payloads where feasible). **Chroma** vector index and BM25 files are rebuildable from DB/seed corpus.
  - Seeded mock e-commerce data; clearly labeled not real external integrations.

### COORDINATE — Single-agent workflow
Controlled, bounded orchestration (not free-running ReAct without limits):

1. Receive message + request/conversation IDs.
2. Authenticate & resolve customer/role (server-side).
3. Load working/episodic context (bounded window/summary refs).
4. Classify intent & required capabilities (policy Q&A / order / refund check / ticket / escalation / ambiguous).
5. **Escalation/clarification pre-checks:** explicit human request, unsupported/unsafe intent, or missing critical slots → clarify or escalate.
6. Retrieve knowledge when needed (hybrid + rerank) and capture evidence/scores.
7. Decide action: respond, ask clarification, call tool(s), or escalate — using multi-signal gating (retrieval relevance/reranker/evidence sufficiency, groundedness checks, tool outcomes, deterministic policy). **LLM self-confidence not sole signal.**
8. If tool needed: validate permission & args server-side → execute with timeout/retry/idempotency → validate/record result.
9. Generate grounded response with citations/source refs where appropriate; acknowledge insufficiency; never hallucinate policy.
10. Determine resolution vs escalation (including repeated-failure/step-limit cases); prevent duplicate ticket/escalation for same unresolved issue.
11. Persist messages, retrieval/tool/audit events, resolution state; emit traces/metrics.
12. Return response (streaming where feasible).

**Bounds:** max agent steps, max tool calls/retries, per-tool and overall timeouts, token/context budgets, max retrieval iterations.

## 3. High-level component diagram (logical)
```text
[React/Vite SPA]
  Customer Chat  |  Support Dashboard  |  Admin Dashboard
        \               |                 /
         \________  HTTPS/JSON (auth, cookie/session) ____/
                          |
                   [FastAPI Backend]
        +-----------------+------------------+
        | AuthN/AuthZ/RBAC | Rate limiting   |
        | Session (server) | CSRF (stateful) |
        +-----------------+------------------+
                          |
                   [Agent Orchestrator]
                 /      |        |        \
           [KNOW]     [ACT]   [REMEMBER]  [OBSERVE]
        Retrieval    Tools   Repos/DB    Logs/Trace
      (Chroma+BM25   (4 core) (SQLite dev Metrics/Audit
       +RRF, opt RR)           Neon deploy)
                          |
                 [LLM Provider Abstraction]
           (Groq primary / Gemini fallback / OpenRouter optional)
                          |
                 [Local Embeddings]
           (all-MiniLM-L6-v2 default, bge-small fallback)
```

## 4. Data flow highlights
- **Policy Q&A:** query → hybrid retrieve → evidence gating → grounded answer + sources or clarify/escalate.
- **Order/refund/ticket:** intent + slots → server-side ownership/validation → tool exec → result-grounded response; refund tool returns eligibility only.
- **Escalation:** trigger → assemble context package (summary, reason, messages, order refs, tool history) → persist escalation (idempotent) → notify dashboard state.

## 5. API surface (proposed, M0 contract level)
- **Auth:** `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` (demo credentials/seed users; secure session/token handling).
- **Customer chat:** `POST /conversations`, `GET /conversations`, `GET /conversations/{id}`, `POST /conversations/{id}/messages` (sync/stream), message history.
- **Support:** `GET /support/escalations`, `GET /support/escalations/{id}`, `POST /support/escalations/{id}/claim`, `POST /support/escalations/{id}/reply`, `POST /support/escalations/{id}/resolve`.
- **Admin:** `POST /admin/documents`, `GET /admin/documents`, `PATCH/DELETE /admin/documents/{id}`, `GET /admin/ingestion`, `GET /admin/tickets`, `GET /admin/metrics`, `GET /admin/evaluations`, `GET /admin/audit`.
- **Health/ops:** `GET /health`, readiness info (no secrets).

All endpoints enforce RBAC and resource-level authorization (customer isolation). Exact schemas finalized in M1 with Pydantic models.

## 6. Database design (proposed entities)
Core entities with PKs, FKs, timestamps (`created_at/updated_at`), soft-delete/status where useful, and indexes on lookup fields:

- **customers:** id, external_ref, name, email (unique), auth/role linkage, profile fields (demo), created_at.
- **users/support_agents/admins:** or unified `users` with role; credentials hash (demo-safe), active flag.
- **products:** id, sku (unique, indexed), name, attributes, policy refs.
- **orders:** id/order_number (indexed), customer_id (FK, indexed), status, order_date, payment_status, shipping, eta, totals.
- **order_items:** id, order_id (FK), product_id/sku, qty, price snapshot.
- **conversations:** id, customer_id (FK), status, channel, last_message_at, resolution/escalation flags.
- **messages:** id, conversation_id (FK, indexed), role (customer/assistant/human_agent/system), content, citations/evidence refs, created_at.
- **support_tickets:** id, conversation_id, customer_id, order_id?, category, description, status, idempotency_key (unique scoped), timestamps.
- **escalations:** id, conversation_id, ticket_id?, reason, summary, queue, status, owner_agent_id?, context payload refs, idempotency_key, timestamps.
- **customer_memory:** id, customer_id, key/type, value, source, confidence/scope, updated_at.
- **tool_executions:** id, conversation_id/message_id, tool_name, validated_args (redacted), result/status, error, retries, latency_ms, idempotency_key, timestamps.
- **knowledge_documents:** id, title, source/path, type, version/hash, status (active/deleted), metadata.
- **ingestion_jobs:** id, document_id, stage, status, error, stats (chunks, tokens), started/finished.
- **chunks (knowledge_chunks):** id, document_id (FK), chunk_index, text, metadata, embedding_ref/vector_id, content_hash.
- **audit_events:** id, actor, action, resource_type/id, outcome, correlation/request/conversation ids, details (redacted), timestamp.
- **evaluation_runs / evaluation_results:** run metadata, dataset/version, metrics, config, timestamps.

Indexes: `orders(customer_id, order_number)`, `messages(conversation_id, created_at)`, `tickets(idempotency_key)`, `escalations(conversation_id,status)`, `chunks(document_id)`, `audit_events(timestamp, resource_type)`.

## 7. Frontend architecture (proposed)
- React + Vite + TypeScript (preferred) SPA; API client module with auth handling and typed DTOs.
- **Customer:** chat UI with conversation list, message stream, loading/stream states, citations, order/ticket/escalation cards, clear errors.
- **Support:** escalation queue/detail, context panel (reason, summary, history, order, tool actions), claim/reply/resolve flows.
- **Admin:** document CRUD/upload, ingestion status, evaluation summaries, operational metrics, audit viewer.
- State kept simple (React Query/fetch + local state) to avoid unnecessary dependencies.

## 8. Deployment & runtime (finalized for M1 planning)
- **Local dev:** FastAPI + **SQLite** + **Chroma (persistent local)** + BM25 + Vite dev server; Docker optional for reproducibility.
- **Primary deployment (free, no paid subscription):** **Render Web Service** (Python/FastAPI; serves built React/Vite SPA same-origin) + **Neon Postgres Free** (durable relational persistence). LLM: **Groq** primary, **Gemini** fallback (configurable). Embeddings: local **all-MiniLM-L6-v2** default. Chroma/BM25 treated as rebuildable artifacts on ephemeral host storage.
- **Alternative deployment:** **Cloudflare Pages** (static frontend) + **Render Web Service** (API) + **Neon Postgres Free**, with explicit CORS/cookie settings.
- **Why not others (current):** HF Spaces Docker/compute requires paid plan for this app shape; Vercel Hobby unsuitable as stateful backend for SQLite/Chroma persistence; Render Free Postgres expires (30 days); Koyeb free too resource-limited; Cloudflare Workers Python runtime incompatible with required Python ML/retrieval stack. Details and comparison in `DEPLOYMENT.md` and ADR-013.

## 9. Authentication & authorization (finalized)
- **AuthN:** session-cookie auth with **server-side session records** (HttpOnly; Secure on HTTPS; SameSite per topology). Login/logout/me endpoints; demo credentials seeded with hashed passwords.
- **AuthZ/RBAC:** roles `customer`, `support_agent`, `admin` resolved server-side. **Customer-level isolation enforced server-side** for all data/tool access using authenticated `customer_id` (never trusted from LLM or client-supplied identity fields).
- **CSRF/rate limiting:** CSRF protection for state-changing cookie-auth requests; login/risky endpoints rate-limited where feasible.
- **Secrets:** env vars only; never committed.

## 10. Cross-cutting concerns
- **Observability:** structured JSON logs, correlation IDs, per-component latency, token/cost estimates, tool/retrieval traces, audit log; sensitive data redacted.
- **Security:** authn/authz/RBAC, customer isolation, prompt-injection hardening (untrusted user/retrieved content), strict tool schemas/validation, server-side policy enforcement.
- **Reliability:** bounded retries/backoff, graceful degradation (provider/retrieval/tool failures, quota exhaustion), health checks, idempotency and deduplication.

## 11. Open verification items (M1–M2 gates)
- Measure `sentence-transformers` + Chroma + FastAPI memory/CPU/startup on Render free; tune lazy loading/batch sizes if needed.
- Validate Neon pooled/direct connection and cold-resume behavior; confirm migrations work on both SQLite (dev) and Postgres (deploy).
- Confirm live Groq/Gemini model IDs, tool-calling/JSON reliability, and free-tier quotas at implementation time; keep config-driven fallbacks.
- Establish hybrid retrieval baseline metrics before any reranker experiment; only enable reranker with measured gain and acceptable latency/memory.
