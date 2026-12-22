# Project Journey, Decisions, and Evidence

## 1) Problem statement (grounded)
E-commerce support teams repeatedly handle the same questions: order status, return/refund policy, eligibility checks, and escalation to a human when a case is sensitive or unclear. A basic FAQ chatbot is not enough because it cannot safely use account/order data or take controlled support actions.

**Goal:** build a single AI-powered customer support agent (web app) that can:
- answer policy/product questions using approved knowledge (RAG),
- look up a customer’s order and check refund eligibility (read-only/tool-based),
- create/track support actions with auditability,
- escalate to a human agent with context,
- remember limited useful context across conversation turns/sessions.

**Users**
- **Customer:** asks support questions, checks own order/refund eligibility, requests human help.
- **Support agent/admin:** reviews escalated conversations, claims/replies/resolves, manages knowledge.

**Input**
- Authenticated chat messages (web UI / API).
- Admin-uploaded knowledge documents (policy/help content).
- Structured mock e-commerce data (customers/orders) in DB.

**Output**
- Grounded chat responses with citations when knowledge is used.
- Tool results (order status, refund-eligibility check result).
- Escalation/ticket/handoff state visible to support.
- Stored conversation history and limited memory (inspectable/deletable).

**Non-goals / constraints (by design)**
- Not a multi-agent system.
- No real payment/refund execution (eligibility check only).
- No autonomous destructive actions.
- Free-tier-first deployment constraints.

## 2) What was implemented (current state)

### Implemented (working)
- **Backend (FastAPI + SQLAlchemy + Alembic):** auth/session/CSRF/RBAC, conversations/messages APIs, support queue/claim/reply/resolve, knowledge ingestion/search, metrics endpoint.
- **RAG:** document ingestion, chunking, embeddings, hybrid retrieval (BM25 + vector), citation-bearing responses.
- **Agent/tool flows:** `lookup_order`, `create_support_ticket`, `check_refund_eligibility` (check-only), `escalate_to_human`.
- **Memory (M5 slice):** episodic memory capture/retrieval (deterministic), semantic memory extraction/validation (rule-based), memory inspect/delete API + UI panel.
- **Observability (lightweight):** structured request logs + in-memory `/metrics` (requests/errors/latency/chat/tool/LLM counters).
- **Frontend (React/Vite):** customer chat UI, support dashboard, memory panel, demo login flow.
- **Deployment:** Render backend + Vercel frontend + Neon Postgres. Gemini used for LLM responses and Gemini embeddings API used for vector search.

### Simulated / limited by design
- E-commerce data is seeded mock data (not real Shopify/ERP integration).
- Refund tool is eligibility **check only**; no refund is issued.
- Memory extraction is deterministic/rule-based (no LLM extraction, no vector memory).
- `/metrics` is in-process (resets on restart; not a full observability stack).

### Not fully completed / pending
- Full Neon/Postgres production-hardening beyond basic runtime verification.
- Browser E2E automated tests (Playwright/Cypress) not added.
- Broader admin analytics/eval dashboard (M6 stored views) not fully built.
- Load/perf tuning for free-tier cold starts and larger corpora.
- DB-level uniqueness constraint for episodic dedupe under true concurrency (service-level dedupe exists).

## 3) Architecture (high level)

```text
Vercel (React/Vite)
  -> HTTPS API calls (session cookie + CSRF)
Render (FastAPI)
  -> Auth/RBAC/Session middleware
  -> Agent orchestrator
     -> Retrieval service (BM25 + Chroma vector)
     -> Tool service (order lookup / ticket / refund eligibility / escalate)
     -> Memory service (episodic + semantic)
     -> LLM provider (Gemini primary, mock fallback)
  -> Neon Postgres (durable data)
  -> Chroma local index (rebuildable) + BM25 index
  -> Gemini Embeddings API (for vector embeddings when enabled)
```

**Data stored durably (DB):** users/customers/orders, conversations/messages, tickets/escalations, knowledge docs/chunks, memory records, ingestion/index state.

**Rebuildable artifacts:** BM25/vector indexes (can be rebuilt from stored chunks/embeddings).

## 4) Implementation journey (what happened, in order)

### Phase A — Foundation and core support flows
- Built backend foundation (FastAPI, DB models/migrations, auth/session/CSRF, RBAC).
- Added mock commerce data and core tools: order lookup, refund eligibility check, ticket creation, escalation/human handoff.
- Added chat orchestration that can answer from knowledge + use tools + escalate safely.

### Phase B — Knowledge/RAG and quality
- Implemented ingestion/chunking/retrieval pipeline and citation-bearing responses.
- Added evaluation/tests for retrieval/agent behavior (deterministic local tests).
- Fixed practical issues discovered during integration (authz boundaries, memory integration, metrics).

### Phase C — Deployment and real integration
- Pushed repo to GitHub and deployed backend to Render, frontend to Vercel, DB to Neon.
- Fixed deployment blockers:
  - Render build failed on Python 3.14 because dependency build (`tokenizers`/Rust path) was incompatible in that environment.
  - Fixed by pinning Python to 3.11 (`runtime.txt` / `.python-version`) and redeploying.
  - Added `psycopg` driver and DB URL normalization for Neon (`postgresql://` / `postgres://`).
  - Added startup migration/seed command for Render.
- Verified live backend `/health`, auth/login, order lookup, Gemini chat, KB ingestion, and RAG answer with citations.

### Phase D — Vector search reality check (important)
- Attempted Weaviate vector backend (to avoid local model load / support vector search).
- Deployment failed to create a new Weaviate collection due to free-tier limit: **1 collection per cluster** (the existing cluster was already used by another project).
- Decision: switched to **Chroma vector backend + Gemini embeddings API**.
  - This kept vector search active.
  - Avoided local `sentence-transformers` model OOM risk on Render.
  - Did **not** touch the existing Weaviate cluster/collection used by the RAG project.

### Phase E — UI polish
- Redesigned frontend for clearer UX (modern layout, demo account quick-fill, suggestion chips, better chat bubbles/citations, clearer support queue/actions, responsive styling).
- Built locally and redeployed via Vercel.

## 5) Key decisions and tradeoffs

### D1 — Single-agent, tool-based design (not multi-agent)
- **Decision:** one orchestrator with explicit tools.
- **Why:** easier to debug, test, and explain; lower complexity/cost.
- **Tradeoff:** less flexible than multi-agent planners for complex workflows.

### D2 — Refund eligibility is check-only
- **Decision:** `check_refund_eligibility` never issues refunds.
- **Why:** safety and trust boundary; prevents irreversible actions.
- **Tradeoff:** cannot complete refunds end-to-end (human/process follow-up required).

### D3 — Deterministic/rule-based memory (M5 slice)
- **Decision:** rule-based semantic extraction + episodic event capture at trusted service boundaries; no LLM memory extraction, no vector memory.
- **Why:** predictable, testable, low cost, fewer hallucinated memories.
- **Tradeoff:** misses nuanced preferences/facts that an LLM extractor might capture.

### D4 — Service-level episodic dedupe (no new DB unique migration during WIP)
- **Decision:** dedupe by key in service logic (`customer_id + memory_type + memory_key + source_type + source_id`), update existing record.
- **Why:** avoid risky migration on WIP DB; keep local tests stable.
- **Tradeoff:** weaker than DB unique constraint under concurrent writers.

### D5 — Lightweight observability (`/metrics` + logs)
- **Decision:** in-process JSON metrics and structured logs; no paid APM.
- **Why:** free-tier compatible and sufficient for demo/debug.
- **Tradeoff:** metrics reset on restart; no dashboards/alerts/tracing backend.

### D6 — Gemini as deployed LLM/embedding provider
- **Decision:** use Gemini for chat and embeddings in deployment.
- **Why:** available key; avoids local embedding model memory load on Render.
- **Tradeoff:** external API dependency/quota/rate limits; network latency.

### D7 — Chroma + BM25 (instead of Weaviate) for this deployment
- **Decision:** use Chroma (vector) + BM25 hybrid; embeddings from Gemini API.
- **Why:** Weaviate free-tier collection limit blocked new collection; local sentence-transformers caused OOM risk.
- **Tradeoff:** Chroma local index is ephemeral on free hosts; rebuild needed after restart (mitigated by rebuilding from DB/stored embeddings).

### D8 — Fail-soft retrieval
- **Decision:** if vector search errors, fall back to BM25 instead of failing the whole request.
- **Why:** availability over perfect retrieval; support responses still work.
- **Tradeoff:** degraded retrieval quality when vector path is broken (must be visible in status/logs).

### D9 — Deployment shape
- **Decision:** Vercel (frontend) + Render (backend) + Neon (Postgres).
- **Why:** simple, common free-tier-friendly split for SPA + API + managed Postgres.
- **Tradeoff:** cold starts, ephemeral filesystem on backend, cross-site cookie/CORS configuration complexity.

## 6) Failure cases encountered (and fixes)

1. **Render build failed (Python 3.14 + dependency build)**
   - Symptom: `tokenizers` build failed via maturin/cargo during `pip install`.
   - Cause: Render selected Python 3.14.x; dependency/build environment mismatch.
   - Fix: pinned Python to 3.11 (`runtime.txt`, `.python-version`) and redeployed.

2. **Neon connection/runtime readiness**
   - Symptom: login failed (`Internal server error`) on deployed backend after first DB connect.
   - Cause: DB tables/seed not initialized in deployed env.
   - Fix: added startup `alembic upgrade head` + idempotent seed command; configured `DATABASE_URL`.

3. **Weaviate collection limit (free tier)**
   - Symptom: vector rebuild failed with `USAGE_LIMIT_EXCEEDED ... collections count limit of 1 reached`.
   - Cause: existing Weaviate cluster already used by another project.
   - Fix: switched to `VECTOR_BACKEND=chroma` with `EMBEDDING_PROVIDER=gemini` (no Weaviate collection creation).

4. **Render memory risk for local embeddings**
   - Symptom/risk: local embedding model path caused OOM earlier (sentence-transformers load).
   - Fix: use Gemini embedding API; keep vector search but avoid local model load.

5. **Vector search failure causing degraded UX**
   - Symptom: search endpoint error/degraded vector status during config mismatch.
   - Fix: fail-soft to BM25; log rebuild errors; expose rebuild status.

6. **Secret handling issue during push**
   - Symptom: GitHub push protection blocked push due to leaked API key in `.env.example`.
   - Fix: removed secret from file, amended commit, force-pushed cleaned history.

## 7) Evidence (measured / observed)

### Local automated evidence (from repo evaluation log)
- Pytest progression recorded in `docs/EVALUATION_REPORT.md`:
  - 78 passed (baseline)
  - 85 passed
  - 90 passed
  - 100 passed, 0 failed (latest recorded local run in this workspace)
- Golden eval: 6/6 passed (deterministic scenarios)
- Frontend build: passed (`npm run build`)

### Deployment evidence (observed during this session)
- Backend health: `GET https://customer-support-agent-1-amei.onrender.com/health` returned `ok` (production).
- Auth: customer/admin login succeeded on deployed backend.
- Tool flow: order lookup for `ORD-10001` succeeded.
- RAG: admin KB ingest succeeded; search returned semantic+BM25 sources; chat returned grounded answer with citation.
- Frontend: Vercel deployment ready; production URL serves built app with configured backend URL.

### Evidence artifacts in repo
- `docs/EVALUATION_REPORT.md` (measured local results, decisions, failure cases)
- `docs/eval_results.local.json` (local eval artifact)
- `docs/TESTING.md`, `docs/ARCHITECTURE.md`, `docs/DEPLOYMENT.md`, `docs/IMPLEMENTATION_PLAN.md`

## 8) Known limitations (honest)

- **Free-tier behavior:** Render cold starts/ephemeral disk can affect latency and require index rebuild after restart.
- **In-process metrics:** `/metrics` resets on restart and is not a full monitoring system.
- **No real e-commerce integrations:** orders/products are mock seeded data.
- **No automated browser E2E suite:** UI verified by build and manual smoke checks, not full E2E automation.
- **Memory is intentionally simple:** rule-based extraction may miss nuanced context; no semantic/vector memory retrieval.
- **Concurrency hardening:** episodic dedupe is service-level, not DB-constraint-enforced.
- **LLM dependency:** quality/availability depend on Gemini API quota/model availability.
- **Security/ops hardening still basic:** suitable for demo/portfolio; production would need stronger secrets management, rate limiting, audit review workflows, and monitoring.

## 9) Future scope (practical next steps)

### Product / UX
- Add "list my orders" tool (scoped to logged-in customer) for natural queries like "show my orders".
- Better conversation titles, status filters, and admin/support analytics views.
- Richer citation UI (snippet preview, source link/document metadata).

### RAG / quality
- Add evaluation dashboard for stored runs (pass/fail trends, regression comparison).
- Improve chunking/metadata and retrieval tuning with measured before/after results.
- Add browser E2E smoke tests for core flows.

### Reliability / engineering
- DB unique constraint for episodic memory dedupe (Postgres-safe migration).
- Move metrics to persistent/aggregated backend (or lightweight hosted alternative) if needed.
- Background ingestion/index rebuild jobs and explicit index health endpoint.
- Rate limiting and tighter abuse protections.

### Security / compliance posture
- Audit log viewer for admins.
- PII minimization/redaction controls in logs and memory.
- Stronger policy tests for prompt-injection/tool misuse cases.

## 10) How to run / demo (quick)

### Demo URLs (current deployment)
- Frontend: https://customer-support-agent-mauve.vercel.app
- Backend: https://customer-support-agent-1-amei.onrender.com
- Health: https://customer-support-agent-1-amei.onrender.com/health

### Demo credentials (seeded mock users)
- Customer: `customer@example.com` / `CustomerPass123!`
- Support agent: `agent@example.com` / `AgentPass123!`
- Admin: `admin@example.com` / `AdminPass123!`

### Suggested demo flow
1. Login as customer.
2. Ask: "What is the return window for delivered orders?" (grounded answer + citation).
3. Ask: "Can you check order ORD-10001 status?" (tool lookup).
4. Ask: "Am I eligible for a refund for ORD-10001?" (check-only eligibility).
5. Login as support/admin to view escalations and handle a handoff case.

## 11) Scope honesty note
This project is a **working demo/prototype** built under free-tier constraints. The core flows are implemented and deployed, but some production concerns (SLA, full observability, automated browser E2E, concurrency hardening, and deep eval dashboards) are intentionally deferred or only partially implemented. Claims in this document are based on observed runs and recorded local evidence, not fabricated benchmarks.
