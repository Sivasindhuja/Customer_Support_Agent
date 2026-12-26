# ShopAssist — AI E-Commerce Customer Support Agent

A single-agent, tool-using customer support web app for e-commerce workflows. It answers policy questions using approved knowledge (RAG), performs controlled account/order actions, and escalates to a human agent when needed.

**Live demo:** https://customer-support-agent-mauve.vercel.app

**Case study:** https://sivasindhuja.github.io/Customer_Support_Agent

**Backend API:** https://customer-support-agent-1-amei.onrender.com  
**Health:** https://customer-support-agent-1-amei.onrender.com/health

> Demo/prototype built under free-tier constraints. Mock e-commerce data is used (no real store/payment integrations).

## Problem
Customer support teams repeatedly handle the same requests: order status, return/refund policy questions, refund eligibility checks, and cases that need human review. Basic FAQ chatbots fail when the answer depends on account/order data or requires safe actions.

## Users
- **Customer:** asks support questions, checks own order status, checks refund eligibility, requests human help.
- **Support agent / admin:** reviews escalated conversations, claims/replies/resolves cases, manages approved knowledge.

## What the system does (input → output)
**Input**
- Authenticated chat message from a user.
- Admin-uploaded knowledge documents (policy/help content).
- Structured order/customer records (seeded mock data).

**Output**
- Grounded answer with source citations (when knowledge is used).
- Tool-backed results (order lookup, refund-eligibility check).
- Escalation/handoff state for human support.
- Conversation history and limited saved memory (inspectable/deletable).

## Implemented capabilities
- **Single-agent orchestration (KARC-style):** knowledge retrieval + controlled tool use + memory + human handoff.
- **RAG (hybrid):** BM25 + vector retrieval, citation-bearing responses.
- **Vector search:** Chroma local vector index with Gemini embeddings API (no local sentence-transformers model required at runtime).
- **Tools (controlled):**
  - `lookup_order` (customer-scoped)
  - `check_refund_eligibility` (**check only**, does not issue refunds)
  - `create_support_ticket`
  - `escalate_to_human`
- **Auth/security basics:** session auth, CSRF protection for unsafe requests, RBAC, server-side customer isolation.
- **Memory (M5 slice):** deterministic episodic capture + rule-based semantic memory; memory inspect/delete in UI/API.
- **Observability (lightweight):** structured logs + `/metrics` and persisted trace/counter records in DB (survives restart).
- **Deployment:** Vercel frontend + Render backend + Neon Postgres.

## What is simulated / limited
- E-commerce/orders are **mock seeded data** (not real integrations).
- Refunds are **not executed**; only eligibility is checked.
- Memory extraction is **rule-based/deterministic** (no LLM memory extraction, no vector memory).
- `/metrics`/traces are persisted to DB (survives restart), but still not a full observability stack (no external APM/alerts/distributed tracing).
- Free-tier tradeoffs apply (cold starts, ephemeral disk, API quotas).

## Architecture (high level)
```text
React/Vite (Vercel)
  -> FastAPI (Render)
     -> Auth/RBAC + Agent Orchestrator
        -> RAG retrieval (BM25 + Chroma vector)
        -> Tools (order / refund eligibility / ticket / escalation)
        -> Memory (episodic + semantic)
        -> LLM provider (Gemini primary, mock fallback)
     -> Neon Postgres (durable data)
     -> Gemini Embeddings API (vector embeddings)
```

## Evidence (measured / observed)
- **Local tests (recorded):** 105 passed, 0 failed (pytest; see `docs/EVALUATION_REPORT.md`).
- **Golden agent eval (deterministic):** 6/6 passed (order isolation, refund check-only, ticket idempotency, handoff pause, prompt-injection scope, order lookup).
- **Frontend build:** passes (`npm run build`).
- **Deployed smoke checks (observed):** `/health` OK, login OK, order lookup OK, KB ingest OK, RAG answer with citations OK, vector search active (semantic+BM25 sources).

### Hardening improvement (measured, same local deterministic harness)
Mock LLM + SQLite + FastAPI TestClient; before/after same 10-scenario suite (`backend/scripts/eval_baseline.py`).

| Metric | Before | After | Change | Why |
|---|---:|---:|---:|---|
| Eval pass rate | 7/10 (70.0%) | 10/10 (100.0%) | +30.0 pp (+42.9% relative) | Added code-level injection guard, intent-routing fix, observability p95/traces |
| Prompt-injection cases | 1/3 (33.3%) | 3/3 (100.0%) | +66.7 pp (+200% relative) | Blocked unsafe prompts before tool/RAG execution; safe refusal + trace + metric |
| Failed cases | 3 | 0 | -3 | Prompt exfil/data-exfil blocked; ticket idempotency routing fixed |
| Avg latency (local mock) | 527.81 ms | 497.97 ms | -5.7% | Relative local comparison only (not production SLA) |
| P95 latency (local mock) | 874.84 ms | 802.36 ms | -8.3% | Relative local comparison only (not production SLA) |

Detailed evidence: `docs/EVALUATION_REPORT.md`, `docs/eval_hardening_after.local.json`, `docs/PROJECT_JOURNEY_AND_DECISIONS.md`.  
Case-study page (GitHub Pages HTML): `docs/index.html`.

## Known limitations
- No real payment/refund execution or real store integrations.
- No automated browser E2E test suite yet (manual smoke + API/pytest evidence).
- DB-persisted metrics/traces (lightweight), but no full monitoring/alerting/distributed tracing stack.
- Episodic memory dedupe is service-level (DB unique constraint not added yet).
- Free-tier cold starts/ephemeral filesystem can affect latency and require index rebuild.
- LLM quality/availability depends on Gemini API quota/model availability.

## Future scope
- “List my orders” tool for natural order-history queries.
- Automated browser E2E tests and stored eval dashboard.
- Stronger concurrency hardening (DB constraints) and background indexing jobs.
- Better citation UX (snippet/source preview) and admin analytics.
- PII/redaction controls and production-grade observability.

## Quick demo
1. Open the live app and sign in as a demo customer.
2. Ask: `What is the return window for delivered orders?`
3. Ask: `Can you check order ORD-10001 status?`
4. Ask: `Am I eligible for a refund for ORD-10001?`
5. Sign in as support agent/admin to view escalated conversations.

### Demo credentials (mock)
- Customer: `customer@example.com` / `CustomerPass123!`
- Support agent: `agent@example.com` / `AgentPass123!`
- Admin: `admin@example.com` / `AdminPass123!`

## Local setup (dev)

### Prereqs
- Python 3.11+
- Node.js 18+

### Backend
```bash
cd backend
python -m venv .venv
# activate venv
pip install -r requirements.txt
cp ../.env.example ../.env   # Windows: copy ..\.env.example ..\.env
```

Set env vars as needed (SQLite default works locally). For Gemini:
```env
LLM_PRIMARY_PROVIDER=gemini
LLM_FALLBACK_PROVIDER=mock
GEMINI_API_KEY=...
GEMINI_MODEL=gemini-flash-lite-latest
EMBEDDING_PROVIDER=gemini
GEMINI_EMBEDDING_MODEL=gemini-embedding-001
VECTOR_BACKEND=chroma
```

Run migrations/seed/start:
```bash
cd backend
# Windows PowerShell example:
$env:PYTHONPATH='.'; $env:DATABASE_URL='sqlite:///../data/app.db'; python -m alembic upgrade head
$env:PYTHONPATH='.'; $env:DATABASE_URL='sqlite:///../data/app.db'; python -c "from app.db.seed import seed_mock_data; seed_mock_data()"
$env:PYTHONPATH='.'; $env:DATABASE_URL='sqlite:///../data/app.db'; python -m uvicorn app.main:app --reload --port 8000
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```
Vite dev server proxies API routes to `http://localhost:8000` (see `vite.config.js`).

## Tests
```bash
cd backend
PYTHONPATH=. python -m pytest -q
```
(Windows PowerShell: `$env:PYTHONPATH='.'; python -m pytest -q`)

## Key docs
- `docs/PROJECT_JOURNEY_AND_DECISIONS.md` (journey, decisions, tradeoffs, failure cases)
- `docs/EVALUATION_REPORT.md` (measured local evidence)
- `docs/ARCHITECTURE.md`
- `docs/ARCHITECTURE_DECISIONS.md`
- `docs/IMPLEMENTATION_PLAN.md`
- `docs/DEPLOYMENT.md`
- `docs/TESTING.md`
- `docs/IMPLEMENTATION_VS_FUTURE_SCOPE.md`

## License
No license file added yet.
