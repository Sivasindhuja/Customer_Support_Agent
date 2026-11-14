# Development Log

Chronological engineering record. Each milestone documents intended work, implementation decisions/changes, issues/fixes, actual test commands/results, and explicit untested functionality/limitations. No claim is made that something was tested if it was only inspected or reasoned about.

## 2026-11-14 — M0 (Architecture & Planning)

### Intended work
- Inspect existing repository, analyze spec/constraints, resolve open decisions, and produce M0 engineering documentation without application code.

### Significant work completed
- Inspected `C:\Users\sindh\RAG` (unrelated SatCom RAG project) and decided to keep new project independent in `E:\ai-ecommerce-support-agent` (no modifications to existing repo).
- Finalized architecture: modular monolith, single-agent explicit KARC orchestration, hybrid retrieval baseline (Chroma semantic + BM25 + RRF), reranker optional/off by default, deterministic business rules, session-cookie auth, SQLite local + Neon Postgres for durable deploy persistence, Chroma as local/rebuildable vector index (not source of truth), provider-independent Groq/Gemini LLM integration plan.
- Compared deployment options (Render/Vercel/HF Spaces/Cloudflare/Koyeb) and selected primary (Render Web Service + Neon Postgres Free) and alternative (Cloudflare Pages + Render + Neon).

### Documentation produced/updated
- `docs/PROJECT_BRIEF.md`, `docs/ARCHITECTURE.md`, `docs/ARCHITECTURE_DECISIONS.md`, `docs/IMPLEMENTATION_VS_FUTURE_SCOPE.md`, `docs/IMPLEMENTATION_PLAN.md`, `docs/DEPLOYMENT.md`, `docs/TESTING.md`.

### Tests
- None (documentation-only milestone).

### Outstanding issues / untested
- All runtime/provider/platform claims pending implementation-time verification (resource fit, live quotas, Neon behavior, hosted auth/CORS/cookies, reranker value).

## 2026-11-14 — M1 (Backend and Database Foundation) implementation

### Intended work (pre-implementation)
- Implement M1 only: repo structure, env/config/logging/request IDs, DB schema/models/migrations (SQLite local, Postgres-compatible), mock seed data, session-cookie auth/RBAC/CSRF hooks/rate-limit hooks, `/health` and `/auth/*`, and M1 tests. No M2 features.

### Significant implementation decisions/changes
- Created backend foundation under `backend/app` (FastAPI, SQLAlchemy 2.0, Alembic, Pydantic settings, passlib/bcrypt).
- Implemented server-side DB-backed sessions, `HttpOnly` configurable cookies, CSRF validation (`X-CSRF-Token`) for unsafe methods, RBAC role dependency, and request-ID/JSON logging middleware.
- Modeled core entities including users/customers/sessions, catalog/orders, conversations/messages, tickets/escalations, tool/audit records, customer memory, and knowledge/ingestion/chunk tables (schema-ready for later milestones) with indexes/constraints/idempotency keys.
- Seeded clearly mock demo users/customers/products/orders/items; audit events recorded for auth login/logout outcomes.
- Pinned `bcrypt>=4.0.1,<4.1.0` for `passlib 1.7.x` compatibility after observing `__about__` warning with newer bcrypt during initial seed run.

### Problems encountered and fixes
- **Alembic path issue when run from repo root with relative script location:** resolved by running Alembic from `backend/` (or correct config context). Migration generation/upgrade succeeded.
- **`passlib`/`bcrypt` compatibility warning (`module 'bcrypt' has no attribute '__about__'`) during initial seed:** seed still completed, but dependency pinned to `bcrypt<4.1` for reliability; subsequent seed run clean.
- **Test seeding against app default session:** refactored seed to `seed_mock_data_db(db)` for testability and wired session-scoped seeding in `conftest.py`.

### Actual test commands and results
- `cd backend && PYTHONPATH=. python -m pytest -q` → **10 passed in 5.89s** (SQLite, default).
- `cd backend && PYTHONPATH=. DATABASE_URL=sqlite:///../data/app_migrate.db python -m alembic upgrade head` → **PASS** (`Running upgrade -> e360b7495200, initial_schema`).
- `cd . && PYTHONPATH=backend DATABASE_URL=sqlite:///./data/app_seed2.db python -c "from app.db.init_db import init_db; from app.db.seed import seed_mock_data; init_db(); seed_mock_data(); print('seed_ok_clean')"` → **PASS** (`seed_ok_clean`).

## 2026-11-15 — M1 final verification pass (pre-M2)

### Intended work
- Perform requested M1 verification (migration cycle, schema integrity, security review, server-side identity/roles, `.gitignore`, clean-start/docs, PostgreSQL compatibility risks) without implementing M2.

### Additional verification and results
- `cd backend && PYTHONPATH=. DATABASE_URL=sqlite:///../data/verify_cycle.db python -m alembic downgrade base` and `... upgrade head` → **PASS**.
- SQLite schema inspection of `data/verify_cycle.db` (tables/indexes/foreign keys via `PRAGMA`) → **PASS** (17 app tables + `alembic_version`; expected PK/unique/non-unique indexes and FK relationships preserved).
- `cd backend && PYTHONPATH=. python -m pytest -q` (post-fix regression) → **10 passed in 5.88s**.
- `cd backend && PYTHONPATH=. DATABASE_URL=sqlite:///../data/clean_start.db python -c "from app.main import app; print('app_ok', app.title)"` → **PASS** (`app_ok ai-ecommerce-support-agent`).
- Confirmed working directory `E:\ai-ecommerce-support-agent` (bash `pwd`); `git rev-parse --show-toplevel` reported **not a git repository** in this directory (see directory verification note).

### Security review findings and fix
- **Identified:** login rate limiting was generic (120/min per client+path) and not specifically hardened for brute-force attempts.
- **Fixed:** `backend/app/main.py` `SimpleRateLimitMiddleware` updated to **10 req/min per client+path+method** for `POST /auth/login` (baseline hook retained for auth/mutating requests).
- **Reviewed (no defect found):** server-side session expiration/revocation, `HttpOnly` cookie with configurable `Secure`/`SameSite`, CSRF header validation for unsafe cookie-auth requests, server-side resolution of identity/role/customer linkage.
- **Residual:** in-memory single-process rate limiting only; no account lockout/captcha; failed-login audit includes email (internal audit PII, must be protected).

### Documentation updates
- `README.md` rewritten with concrete M1 local setup/migrate/seed/run/test steps and demo credentials.
- `docs/IMPLEMENTATION_PLAN.md` updated with M1 verification-pass results/gates.
- `docs/TESTING.md` updated with executed M1 commands/results and known gaps.
- `docs/DEVELOPMENT_LOG.md` created.

## M1 status (record)
- **Implemented:** yes (backend foundation, M1 scope only).
- **Local SQLite verification:** passed.
- **Migration downgrade/upgrade cycle:** passed (disposable SQLite).
- **Automated tests:** 10 passed (SQLite).
- **PostgreSQL/Neon runtime verification:** **pending** (not fully verified; no live PG/Neon run executed).
- **Deployment verification:** **pending** (not verified).

## Explicit untested / not fully verified (current)
- Live PostgreSQL/Neon migrations, full test suite on Postgres, dialect/runtime behavior (timezone/Numeric/defaults/constraints/transactions/pooling/cold resume).
- Render/Neon (or alternative) deployment, persistence across restarts, hosted cookie/CORS/CSRF behavior, index rebuild in deploy context.
- Chroma/BM25/retrieval, embeddings, LLM providers (Groq/Gemini), agent tools/orchestration, dashboards, evaluation pipeline — **not implemented in M1**.
- Distributed/rich rate limiting, account lockout, and full authz matrix for future endpoints. No M2 work started.

## 2026-11-15 — Git initialization and initial commit (pre-M2)

### Intended work
- Initialize version control in `E:\ai-ecommerce-support-agent` only, verify exclusions, and create initial commit containing current M0/M1 implementation and documentation (no remote, no push).

### Actions and verification
- Confirmed no existing `.git` in `E:\ai-ecommerce-support-agent`; inspected `.gitignore` (excludes `.env`/secrets, DB files, caches, venvs, generated artifacts).
- `git init` → repository created at `E:/ai-ecommerce-support-agent/.git`; local commit identity configured in-repo (`OpenCode <opencode@local>`).
- `git status`/staged review: **no** `.env`, `*.db/*.sqlite*`, `__pycache__`, `.pytest_cache`, or `data/` artifacts staged/tracked; `.env.example` intentionally tracked.
- `git add -A` (45 files) and initial commit created.

### Results
- **Repository root:** `E:/ai-ecommerce-support-agent`
- **Branch:** `master`
- **Initial commit:** `37d9988add778d4253cd2306786fde0398e867e7` — "Initial commit: M0 architecture docs and M1 backend foundation" (45 files)
- **Tracked files:** 45
- **Follow-up doc commit:** `3219de8` — "docs: record Git repository initialization" (development log committed; working tree clean at Phase 0).

### Notes
- No remote added; nothing pushed. `C:\Users\sindh\RAG` not modified. No M2 feature implementation started.

## 2026-11-15 — M2 approved (plan adjusted, implementation pending)

### Intended work
- Implement M2 (knowledge ingestion and hybrid retrieval) in small, tested stages per approved scope, stopping after M2 (no M3).

### Approved adjustments incorporated into plan
- **A. Embedding storage:** durable DB storage for rebuilds; avoid large JSON strings without evaluation; prefer portable binary (`LargeBinary`/serialized bytes) with metadata (model name/version, 384 dims for MiniLM, serialization format, config/version); document trade-offs.
- **B. Index consistency:** no atomic DB+Chroma+BM25 assumption; require generation/version tracking, stale detection, recovery after partial failures, no deleted/superseded chunks in results, idempotent rebuilds.
- **C. Real-model verification:** ≥1 isolated real-model integration test (download/load, 384-dim, index/query relevance, cached loading, resource notes) while keeping full suite free of required downloads/external services.
- **D. Render Free measurements:** measure/document dependency install size, model download size, memory, load/embed/Chroma init times during M2.
- **E. Storage/security:** durable original/extracted content in DB (not only filesystem), upload type/size validation, admin-only knowledge management (server-side), customer-facing retrieval only active/approved docs, uploaded content treated as untrusted.

### Status
- M2 plan updated in `docs/IMPLEMENTATION_PLAN.md`; implementation to proceed in staged workflow (test/document/measure each stage, full regression + real retrieval evaluation before completion). Reranking remains OFF. No M3 work.