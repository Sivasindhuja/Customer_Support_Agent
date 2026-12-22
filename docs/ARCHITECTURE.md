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
- **Implemented (M0–M4, current):**
  - **Working memory (conversation-scoped):** recent messages, retrieved evidence, tool results, and conversation state loaded per request from DB (stateless handlers); bounded history window in RAG flow.
  - **Episodic memory:** **not yet implemented as a dedicated memory subsystem**; prior actions are partially visible via persisted conversations/messages, `ToolExecution`, `SupportTicket`, and `Escalation` records.
  - **Semantic/customer memory:** **placeholder only** (`customer_memory` key-value table exists in schema but no production memory extraction/retrieval/lifecycle integrated into agent responses).
  - **Procedural memory:** behavior instructions and business rules kept in explicit prompts/templates and deterministic code/config — no autonomous self-modifying procedures (implemented principle).
  - **Persistence (implemented):** SQLite local (source of truth in dev/tests), Neon Postgres target planned for deploy verification; Chroma/BM25 rebuildable artifacts; seeded mock e-commerce data.

- **M5 planned (not implemented):** introduce a controlled, customer-scoped memory subsystem and human-support context integration:
  - **Working memory (M5-A2 implemented & verified locally, not integrated):** deterministic, request-time, temporary context assembly (`backend/app/services/memory/working_memory.py`, `WorkingMemoryAssembler`) for the current authenticated conversation turn. Sources: bounded recent messages, current conversation/control state, recent relevant sanitized tool-execution summaries/results (success/failure, refs, staleness) from **persisted conversation-scoped `ToolExecution` records** (or trusted server-produced typed internal same-turn results only), and relevant order/ticket/escalation references. Includes interface hooks/placeholders for future bounded episodic/semantic memory inputs, but **A2 performs no permanent memory retrieval/writes and no episodic/semantic extraction**. Enforces strict budgets and **strict final serialized budget** (including delimiters/markers/metadata), deterministic truncation (including oversized current user message: keep leading portion + `[truncated]`, never dropped), server-derived customer/conversation isolation, and prompt-injection-safe delimiting of untrusted data. **Historical DB `system` messages are never promoted to trusted instructions** (normalized as untrusted `historical_system`/data context); trusted instructions remain separate and application-controlled. Integration into `RAGChatService`/`AgentOrchestrator` remains a later authorized step (G-A3+).
  - **Episodic memory:** event-driven/deterministic capture of meaningful outcomes (ticket/escalation creation, tool results, human resolution summaries, key conversation outcomes) with provenance to source records, deduplication, and bounded retrieval for the same authenticated customer.
  - **Semantic memory:** durable, low-risk, validated preferences/facts only (data minimization, allowlist/rules, provenance/confidence, timestamps, expiry, update/invalidation). **Default plan:** DB/keyword/recency retrieval without mandatory vector search; LLM-assisted extraction only if explicitly approved/configured and schema-validated (never direct write of unvalidated LLM output).
  - **Procedural memory:** remains explicit and controlled (policies/rules/config/code), not agent-learned or self-modified.
  - **Privacy/safety (planned):** customer isolation (server-derived `customer_id`), no storage of full transcripts as semantic facts by default, exclusion/redaction of sensitive data classes, retention/expiration, inspect/delete eligible memories, auditable mutations, and treatment of stored memories as untrusted data (not instructions). 
  - **Existing placeholder:** `customer_memory` table evolved in M5-A1 to typed `customer_memory_records` foundations (implemented/verified); higher-level extraction/lifecycle/controls remain planned. 


### COORDINATE — Single-agent workflow
- **Implemented (M3/M4, current):** controlled, bounded orchestration in application code.
  1. Authenticate & resolve customer/user server-side.
  2. Deterministic intent/capability routing for supported tool scenarios (order lookup, refund eligibility, ticket creation, human escalation) with safe arg extraction/validation and clarify-on-missing-slots.
  3. Execute validated tools server-side (authz/customer isolation, idempotency for ticket/escalation, audit/tool-execution records) or fall back to grounded RAG Q&A over approved knowledge.
  4. Persist messages/results/metadata and return user-facing states/refs. LLM not trusted for identity/ownership; bounded steps.

- **M5 planned (not implemented):** extend coordination for memory and human collaboration:
  1. **Conversation control gate:** before AI generation/tool action, check server-side conversation control state (AI active vs human requested/claimed/resolved). If human-controlled, restrict/pause AI auto-responses and route to human-support path; prevent conflicting simultaneous replies.
  2. **Memory-aware context:** load working/episodic/semantic memory (scoped, bounded, validated) as untrusted context signals.
  3. **Repeat-prevention:** detect existing open/escalated/unresolved ticket/escalation for the same conversation/issue context and avoid duplicate creation (reuse/link and inform user/support).
  4. **Human takeover lifecycle:** AI escalation/request → escalation+ticket visibility → support claim/lock → human reply/takeover (AI paused/restricted) → resolve or return-to-AI (if approved) → preserve full history/audit.
  5. **Deterministic transitions & concurrency:** server-enforced state machine with optimistic/version checks or equivalent locking semantics to avoid double-claim and AI/human race conflicts.

**Bounds (current + planned):** max agent steps/tool calls/retries/timeouts, token/context budgets, bounded memory retrieval/window sizes, and auditable state transitions. 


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

## 7. Frontend architecture
- **Implemented (M3/M3.1, current):** React + Vite SPA (JS) with customer-only chat UI, login/logout/session bootstrap, conversation list/history, message send/receive, citations, loading/error states, dev proxy/API client with cookie + CSRF handling. Non-customer roles are blocked from the customer chat view.
- **M5 planned (not implemented):**
  - **Support dashboard (planned):** role-based routing/views for `support_agent` (and admin as applicable) showing open/pending/escalated/claimed ticket/escalation queues, case detail, conversation history, customer/order/tool-action context, memory highlights where appropriate, and actions: claim/takeover, reply as human agent, resolve, reopen, release/return control (if approved).
  - **Conversation control UI:** clear indicator of current controller (`AI`, `human requested/escalated`, `human active`, `resolved/returned`) and restricted/disabled customer-AI actions according to server state.
  - **Customer UI (planned extension):** compatibility preserved; optional transparency/controls for eligible memories (inspect/delete) subject to approved scope.
  - **State/transport:** continue simple fetch/client + local state (no mandatory heavy dependencies); all authorization enforced server-side. 
  - **Admin:** document management already exists via APIs (M2/M2.1) and admin views remain largely M6+ except minimal support-relevant visibility if required. 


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
- **Observability:** structured JSON logs, correlation IDs, per-component latency, token/cost estimates, tool/retrieval traces, audit log; sensitive data redacted. (M5 planned: audit memory mutations and human takeover actions.)
- **Security:** authn/authz/RBAC, customer isolation, prompt-injection hardening (untrusted user/retrieved content), strict tool schemas/validation, server-side policy enforcement. (M5 planned: memory prompt-injection resistance, PII minimization/retention controls, CSRF/authz on support and memory endpoints, concurrency-safe state transitions.)
- **Reliability:** bounded retries/backoff, graceful degradation (provider/retrieval/tool failures, quota exhaustion), health checks, idempotency and deduplication. (M5 planned: dedup/repeat-escalation prevention, takeover conflict prevention, deterministic lifecycle transitions.) 


## 11. Open verification items
- **Carryover (M1–M4 gates):** measure `sentence-transformers` + Chroma + FastAPI memory/CPU/startup on Render free; validate Neon pooled/direct connection, cold-resume, and migrations on SQLite/Postgres; confirm live Groq/Gemini model IDs/tool behavior/quotas; reranker remains OFF pending measured gain/cost.
- **M5 planning gates (require approval before implementation):** memory extraction default (deterministic/rule-based vs optional validated LLM-assisted), memory retrieval mechanism (DB/keyword/recency default; no mandatory vector search), `CustomerMemory` schema evolution/migration strategy, conversation control state model + AI handback policy, concurrency/locking approach, and customer memory self-service/dashboard scope. No M5 implementation until explicitly approved. 

