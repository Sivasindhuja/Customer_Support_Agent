# Project Brief — AI-Powered E-Commerce Customer Support Agent

## Status
- **Phase:** M1 implemented, local SQLite verification passed, and M1 verification pass completed (2026-11-15); **awaiting approval before M2**
- **Application code:** M1 backend foundation implemented in `E:\ai-ecommerce-support-agent` (no M2+ features)
- **Working directory:** `E:\ai-ecommerce-support-agent` (confirmed). **Note:** this directory is not currently a Git repository (`git rev-parse --show-toplevel` reports none); `C:\Users\sindh\RAG` remains untouched.
- **M1 recorded status:** Implemented; local SQLite verification passed; migration downgrade/upgrade cycle passed; **10 automated tests passed**; **PostgreSQL/Neon runtime verification pending**; **deployment verification pending** (not marked fully verified).

## Objective
Build a functional, intelligent, AI-powered customer support system for an e-commerce company that behaves as a **single, autonomous support agent**. The system must understand requests, retrieve help-center knowledge, access customer-specific order information, perform permitted support operations, maintain conversation context, and escalate unresolved/uncertain situations to human support agents.

This is explicitly **not** a basic RAG chatbot. It must demonstrate practical AI engineering, backend engineering, retrieval systems, controlled tool orchestration, evaluation, observability, security, and deployment — within **free-tier-only** constraints.

## Repository inspection (pre-implementation)
- Inspected existing workspace: `C:\Users\sindh\RAG` (git repo). It contains an unrelated SatCom regulatory RAG project (LangChain/Chroma/Cohere/Gemini experiments, FastAPI stub, React/Vite frontend scaffold, experiment docs/results). No e-commerce support entities, agent tools, or role-based dashboards exist there.
- Decision: **do not modify or restructure the existing `RAG` repo** for this project. The new system will be developed independently under `E:\ai-ecommerce-support-agent` to avoid contaminating unrelated work and to keep boundaries clear.

## Non-negotiable constraints
- **Free-tier only:** no mandatory paid infrastructure/APIs/GPU/observability/queues/cloud DB. Support provider switching and graceful quota exhaustion.
- **Implementation categories:** IMPLEMENTED / SIMULATED-LIMITED / FUTURE SCOPE must be labeled honestly. No simulated or future feature may be claimed as fully operational production capability.
- **Single agent only** in initial version (explicit orchestration, controlled tool execution). No multi-agent architecture.
- **4 core tools only (initial):** `lookup_order`, `create_support_ticket`, `check_refund_eligibility`, `escalate_to_human`. Tool safety, server-side authz, idempotency, audit required. `check_refund_eligibility` must **never** issue refunds.
- **Human escalation is first-class:** do not answer everything; use multi-signal decisions (not LLM self-confidence alone); no repeated escalations/tickets for same unresolved issue.
- **KARC framework:** KNOW / ACT / REMEMBER / COORDINATE layers.
- **Lightweight persistence:** SQLite locally; evaluate verified free hosted persistent option for deployment (e.g. Cloudflare D1) only if architecture-compatible; keep persistence abstracted.
- **Seeded mock e-commerce data**; clearly not real external integrations.

## User roles & scope (summary)
- **Customer:** chat, policy/product Q&A, own-order lookup, refund eligibility, ticket creation, request human assistance, continue conversations.
- **Human Support Agent:** view escalations with reason/history/order/tool context, take ownership, respond, resolve.
- **Administrator:** manage help-center docs + ingestion status, view tickets, monitor performance/evaluations, inspect audit records.

## Definition of Done (target scenarios)
17 end-to-end scenarios defined in the master spec (grounded policy answers, semantic + exact SKU retrieval, own-order access & isolation, refund eligibility without issuing refunds, persisted tickets, escalation with full context, clarification/escalation for ambiguity, safe tool failure handling, idempotent retries, prompt-injection-resistant authz, conversation continuity, real evaluation of behaviour, tracing, free-tier deployability, accurate implemented-vs-deferred documentation).

## M0 resolved decisions (2026-11-14, pending approval)
- **Deployment:** Primary = Render Web Service (FastAPI, serves built React SPA) + Neon Postgres Free; Alternative = Cloudflare Pages (frontend) + Render (API) + Neon. HF Spaces Docker/compute not viable as free host for this app shape; Vercel Hobby unsuitable as stateful backend; Render Free Postgres rejected (30-day expiry). All choices $0 mandatory.
- **Persistence:** SQLite local/dev; **Neon Postgres** for deployed durable relational state. **Chroma** (user-selected) used as vector index; Chroma/BM25 on host are rebuildable artifacts from DB/seed.
- **Reranking:** optional, OFF by default; establish Chroma+BM25+RRF baseline first, add lightweight reranker only with measurable gain and acceptable resource cost.
- **LLM:** Groq Free primary (`openai/gpt-oss-120b` default) + Gemini Free fallback (`gemini-3.8-flash` default), modular abstraction, strict quota/context handling (no unlimited usage).
- **Embeddings:** local `all-MiniLM-L6-v2` primary, `bge-small-en-v1.5` fallback (separate from LLM).
- **Auth:** server-side session cookies + DB sessions, RBAC, CSRF protections, server-side customer isolation (session-derived identity only).

## Key risks / blockers (to validate during implementation)
1. **Free-host resource fit:** `sentence-transformers` + Chroma + FastAPI memory/startup on Render free must be measured; lazy loading/tuning may be required.
2. **Quota/availability volatility:** Groq/Gemini/OpenRouter limits and model availability can change; config-driven fallback and graceful degradation mandatory.
3. **Cold starts/latency stacking:** Render idle spin-down + Neon compute resume + potential index rebuild can impact first-request latency; document and mitigate (warmth not guaranteed on free).
4. **Cross-origin auth (alt deploy):** cookie/CORS/CSRF configuration must be tested carefully if Pages+Render chosen.
5. **Streaming/background tasks:** host/timeouts may limit streaming and long ingestion; provide polling/synchronous fallbacks.

## Milestone approach
Incremental M0→M8 as specified. **M0 complete when:** repo inspected, spec analyzed, constraints/blockers identified, architecture/tech/DB/API/agent/security/failure/testing-eval designed, docs created, and design/trade-offs/plan presented for review. **No M1 code until review approval.**

## Related documents
- `docs/ARCHITECTURE.md`
- `docs/ARCHITECTURE_DECISIONS.md`
- `docs/IMPLEMENTATION_VS_FUTURE_SCOPE.md`
- `docs/IMPLEMENTATION_PLAN.md`
- `docs/DEPLOYMENT.md`
- `docs/TESTING.md`
