# Deployment (M0 — Finalized decisions; implementation/config in M7)

> **Status:** No deployment performed yet (M0). Decisions below are finalized for planning and **must be verified during M1–M7 implementation** because free-tier limits, product availability, and quotas can change. The application **must be deployable without requiring a paid subscription**. `DEPLOYMENT.md` will be updated with actual commands, env vars (names only), URLs, and observed limitations when deployed.

## 1. Final recommendation

### Primary deployment architecture (recommended)
**Render Web Service (free) — Python/FastAPI backend serving built React/Vite SPA (same-origin) + Neon Postgres Free — persistent relational database**

| Layer | Choice | Role |
|---|---|---|
| Frontend | React/Vite built to static assets served by FastAPI | Same-origin UI (customer/support/admin) |
| Backend | FastAPI on Render Web Service (free) | API, auth/session, single-agent orchestration, tools, retrieval, ingestion triggers |
| Relational DB | Neon Postgres Free | Durable app state, users/orders/conversations/tickets/escalations/audit, knowledge metadata/chunks (and embeddings payloads where feasible) |
| Vector index | ChromaDB (persistent local mode) | Semantic search index; **rebuildable artifact** on deploy (rebuilt from DB/seed on startup if missing) |
| Keyword index | BM25 (local serialized index) | Keyword retrieval; **rebuildable artifact** |
| Embeddings | `sentence-transformers/all-MiniLM-L6-v2` (local CPU) | No embedding API dependency/quota |
| LLM | Groq Free primary (`openai/gpt-oss-120b` default, configurable) + Google Gemini Free fallback (`gemini-3.8-flash` configurable) | Provider abstraction, quota/error fallback |

**Why selected:** single public origin simplifies cookie auth/CORS; Render supports Python/FastAPI on a genuinely free web service tier; Neon provides verified persistent storage without paid subscription (unlike host ephemeral disk and unlike Render Free Postgres 30-day expiry); all core components runnable with $0 mandatory services.

### Alternative deployment architecture
**Cloudflare Pages (free) — React/Vite static frontend + Render Web Service (free) — FastAPI API + Neon Postgres Free**

- Same backend/data/model/index choices as primary.
- Frontend served via Cloudflare Pages CDN; API on Render.
- Requires explicit CORS allowlist, `credentials: include`, and cookie config `HttpOnly; Secure; SameSite=None` for cross-site requests over HTTPS (plus CSRF protection). Better static delivery/separation at cost of slightly more auth/config complexity.

## 2. Platform comparison (evaluated for this project)

> Snapshot based on official docs/research reviewed **2026-11-14**; limits and plan eligibility can change. "Verified" here means supported by current documented behavior at time of review, not a guarantee.

| Criteria | **Render Free Web Service** | **Vercel Hobby** | **Hugging Face Spaces (free)** | **Cloudflare Pages + Workers/D1** | **Koyeb Free** |
|---|---|---|---|---|---|
| **FastAPI compatibility** | **Good (native Python web service)** | Good for serverless Python functions/ASGI patterns, but function model constraints | **Poor fit now:** Docker/compute Spaces require paid plan to create (current model); 2 free Gradio ZeroGPU Spaces not suitable for FastAPI+Chroma+DB app | **Poor for this stack:** Python Workers run on Pyodide with stdlib/runtime limits, 128MB memory, 10ms CPU on free, limited packages — incompatible with FastAPI + sentence-transformers/Chroma/numpy-heavy stack | Python supported, but resources very constrained |
| **React frontend hosting** | Can serve built SPA from FastAPI (primary) or host separately | **Excellent** for static/Vite frontend | Static Spaces free, but backend hosting constrained as above | **Excellent** (Pages for frontend) | Possible but not primary strength |
| **Runtime & memory limits** | Free instance resources limited; suitable for small demo if deps lazy/light (must measure). 750 instance hours/workspace/month | Hobby functions: 2 GB/1 vCPU, 300s max duration | Free CPU basic 2 vCPU/16GB concept exists but compute Spaces gated by paid plan; ZeroGPU path not applicable | Workers Free: 100k req/day, **10ms CPU/invocation**, 128MB memory; Pages static generous | **0.1 vCPU, 512MB RAM**, 2GB disk (very tight) |
| **Filesystem persistence** | **Ephemeral** (changes lost on redeploy/restart/spin-down); no persistent disk on free | **Ephemeral/read-only with `/tmp` up to 500MB** (not durable) | Ephemeral by default; persistent storage/buckets are paid features | Workers have no durable local disk (KV/R2/D1 are separate services) | No persistent volume on free instance |
| **Database compatibility** | External DB connections allowed; **Render Free Postgres expires in 30 days** (not durable) — therefore pair with **Neon Postgres Free** | No built-in durable DB; external DB possible; SQLite on disk not durable | External DB possible if network allowed, but hosting path unsuitable | **D1 is durable/free SQLite-compatible** (strong) but backend runtime mismatch blocks full stack | Free Postgres: 1 DB, **5 active hours/month**, 1GB, sleeps — not suitable for app DB |
| **Cold starts & timeouts** | Spins down after ~15 min idle; ~1 min spin-up; may restart anytime | Fast edge/static; function 300s max on Hobby, cold starts possible | Compute Spaces sleep when idle; startup/build limits apply | Workers fast cold starts; strict CPU-time limit on free | Scales to zero after ~1 hour idle; cold starts; limited always-on practicality |
| **Environment variables** | Supported in dashboard/config | Supported; 64KB total env size limit per deployment context | Supported via Space secrets/settings | Supported (Workers/Pages env vars/secrets) | Supported |
| **Free-tier restrictions** | 750 hrs/month, single instance behavior, no shell/persistent disk/always-on guarantee, outbound SMTP ports blocked, possible suspension on abnormal outbound traffic | Personal/non-commercial Hobby terms to respect; monthly usage quotas; no durable storage | **Paid plan required for Gradio/Docker compute Spaces** (except limited free Gradio ZeroGPU eligibility); not a general free FastAPI host | Excellent free primitives but Python app-stack portability is the blocker; D1/usage quotas apply | 1 free web service/org, region-limited, very low resources, DB active-time cap |

**Conclusion:** no evaluated free platform provides both ideal Python-ML runtime and durable local disk in one place; the viable free design is **stateless-ish compute on Render + durable relational state on Neon + rebuildable local retrieval indexes**.

## 3. Persistence strategy (verified before depending on SQLite in production hosting)

- **Local/dev:** SQLite file (approved). Simple, testable, seeded.
- **Production/demo hosting:** **Neon Postgres Free** selected as verified persistent store (no 30-day expiry like Render Free Postgres; durable managed storage on free plan within quotas).
  - Persist: users/roles/sessions (or session records), customers, products/orders/items, conversations/messages, tickets, escalations, tool executions, audit events, knowledge documents/ingestion jobs, chunk text+metadata+hashes (+ embedding vectors where feasible), evaluation runs/results, idempotency records.
  - DB abstraction (SQLAlchemy/repository layer) supports SQLite (dev) and Postgres (deploy) with dialect-safe migrations.
- **Chroma vector index & BM25 index in deployment:** not trusted as durable on Render ephemeral disk. They are **rebuilt automatically** from persisted DB/seed knowledge when absent or version-incompatible. Startup health/readiness should reflect rebuild status if rebuild blocks retrieval.
- **User direction incorporated:** **Chroma is used as the vector DB/index layer** for semantic retrieval (local persistent in dev; rebuildable in deploy).
- **Limitations (must state publicly):** Neon Free quotas (e.g. 1GB storage/project, 100 CU-hours/project/month, 5GB egress/project/month, scale-to-zero after inactivity) and Render free sleep/restarts mean demo availability/performance are constrained but data persistence for relational state is provided by Neon within those quotas.

## 4. Reranking decision

- **Optional and OFF by default.**
- **Baseline first:** Chroma semantic retrieval + BM25 + RRF, measured with retrieval metrics/eval dataset.
- **Enable only if:** a lightweight cross-encoder fits Render free memory/latency and demonstrates **measurable improvement** (e.g. hit/precision/recall/nDCG or task-level gains) without unacceptable p95 impact.
- Candidate (if tested): small CPU cross-encoder with bounded rerank depth (e.g. top 20–50). No reranker required for M1–M3 baseline.

## 5. LLM and embedding providers (finalized)

### LLM (separate from embeddings)
| Role | Provider / Model (config default) | Why | Key constraints (2026-11-14 snapshot) |
|---|---|---|---|
| **Primary** | **Groq Free** — `openai/gpt-oss-120b` | Fast inference, free-tier access, tool-use/structured-output support on supported models, good for interactive agent | Org-level limits; ~30 RPM, 1K RPD, 8K TPM, 200K TPD for model on free tier (subject to change). Tight context/token budgeting required; handle 429/quota gracefully |
| **Fallback** | **Google Gemini API Free** — `gemini-3.8-flash` (or current free Flash) | Independent vendor/quota, capable fallback model | Free-tier RPD/RPM/TPM limits project-specific and can be very restrictive; check AI Studio rate-limit page at implementation; terms/data-use differ on free tier |
| **Optional tertiary** | **OpenRouter free** (`openrouter/free` or pinned `:free`) | Additional fallback path | Request caps (e.g. ~20 RPM, 50–1000 RPD by tier), model churn/availability risk; best-effort only |

- **Modular integration:** common `LLMClient` interface, env-configured provider/model/timeouts/max tokens, structured response parsing/validation, bounded retries, and fallback chain.
- **No unlimited usage assumed:** all calls budgeted; on exhaustion degrade gracefully (shorter context, ask to retry later, or escalate) and log/trace cause.

### Embeddings (independent)
| Role | Model | Why |
|---|---|---|
| **Primary** | `sentence-transformers/all-MiniLM-L6-v2` (384d, local) | Small/fast/free, low memory, no API quota, stable for demo baseline |
| **Fallback/config option** | `BAAI/bge-small-en-v1.5` (384d, local) | Better retrieval tuning if resources allow; configurable swap |

- Embeddings run locally on CPU; model files cached in build/runtime environment as feasible. No paid embedding API.

## 6. Authentication & deployment fit

- **Strategy:** server-side **session-cookie authentication** backed by DB session records.
  - Cookies: `HttpOnly`, `Secure` (HTTPS), `SameSite=Lax` for primary same-origin Render deploy; `SameSite=None; Secure` for Pages+Render alternative with explicit CORS origin allowlist and credentials.
  - CSRF protection on state-changing requests; rate limiting on auth endpoints where feasible.
- **Authorization:** RBAC (`customer`, `support_agent`, `admin`) + **server-side customer-level isolation** on every order/conversation/ticket/action; identity derived from session only (never from LLM/client-claimed identity).
- **Secrets/config:** `SESSION_SECRET`, DB URL, LLM API keys, provider selection, CORS origins, feature flags (reranker on/off) via environment variables.

## 7. Planned environment variables (names; values set per environment)
- `APP_ENV`, `LOG_LEVEL`, `BASE_URL`, `FRONTEND_ORIGIN` (alt deploy)
- `DATABASE_URL` (SQLite path locally / Neon Postgres URL in deploy), `DB_POOL_*` as needed
- `SESSION_SECRET`, `SESSION_COOKIE_*`, `CORS_ALLOW_ORIGINS`
- `LLM_PRIMARY_PROVIDER`, `LLM_FALLBACK_PROVIDER`, `GROQ_API_KEY`, `GROQ_MODEL`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `OPENROUTER_API_KEY` (optional)
- `EMBEDDING_MODEL`, `CHROMA_PERSIST_DIR`, `BM25_INDEX_PATH`, `RETRIEVAL_TOP_K`, `RRF_K`
- `RERANKER_ENABLED` (default false), `RERANKER_MODEL`, `RERANKER_TOP_N`
- `AGENT_MAX_STEPS`, `TOOL_TIMEOUT_MS`, `LLM_TIMEOUT_MS`, token/budget limits

(Exact list finalized in M1 `.env.example`; **no secrets in source**.)

## 8. Local development (planned, M1+)
1. Create Python venv and install backend deps (FastAPI, SQLAlchemy/Alembic or equivalent, ChromaDB, sentence-transformers, rank-bm25, pydantic, pytest, etc.).
2. Copy `.env.example` to `.env`, set local SQLite path and API keys if LLM calls exercised.
3. Initialize DB, run migrations, seed mock data and sample knowledge docs.
4. Build/rebuild Chroma + BM25 indexes from seed docs.
5. Run backend (`uvicorn`) and frontend (`npm install && npm run dev` / `npm run build`).
6. Docker compose optional for reproducibility (no paid services).

## 9. Production/demo deployment steps (to execute & document in M7)
1. **Provision Neon Postgres Free:** create project/DB, obtain connection string, verify connectivity and migrations.
2. **Prepare app:** ensure index-rebuild-on-start path works, seed/demo data loadable, frontend build produced, health endpoint ready.
3. **Deploy to Render (primary):** create free Web Service from repo, set build/start commands, configure env vars/secrets, deploy, confirm cold start and `/health`.
4. **(Alt) Deploy frontend to Cloudflare Pages:** configure build, set API base URL/env, configure CORS/origins/cookies.
5. **Post-deploy verification:** auth flows, customer isolation, retrieval/grounded answers, tools (lookup/eligibility/ticket/escalation), persistence across restart (Neon), index rebuild behavior, tracing/log visibility, graceful quota-exhaustion handling.
6. Record actual URLs, exact config, and observed constraints.

## 10. Known limitations & risks (accepted/documented)
- **Render free:** cold starts after idle, 750 instance-hour budget, ephemeral disk, possible restarts, single-instance behavior, no durable local files — mitigated by Neon persistence and rebuildable indexes.
- **Neon free:** compute/storage/egress/CU-hour quotas, scale-to-zero resume latency; monitor usage to avoid suspension during demo.
- **LLM quotas:** Groq 8K TPM / daily caps and Gemini free-tier request limits can throttle or block; fallback chain and user-facing graceful errors required.
- **Retrieval/index rebuild:** startup latency if indexes must rebuild; keep seeded corpus small and persist embeddings to minimize recompute.
- **Reranker:** disabled until proven beneficial within resource budget.
- **Not production-grade HA/scale:** single-region, single-instance, no autoscaling/DR/multi-region/managed queues (future scope per `IMPLEMENTATION_VS_FUTURE_SCOPE.md`).

## 11. Verification checklist (gate for M7 "deployed")
- [ ] Runs on free tiers only (no paid subscription required).
- [ ] Relational data persists across app restarts/redeploys via Neon.
- [ ] Chroma/BM25 rebuild successfully from persisted/seed data when missing.
- [ ] Auth/RBAC/customer isolation enforced in deployed environment.
- [ ] LLM primary/fallback and quota-exhaustion behavior validated.
- [ ] Actual deployment config, URLs, and limitations recorded in this document.