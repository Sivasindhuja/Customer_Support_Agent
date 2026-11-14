# Testing & Evaluation Strategy

> Living document. Tests and evaluation artifacts are implemented per milestone. **No results are fabricated.** Anything only inspected/reasoned (not executed) is recorded as untested/not verified.

## 1. Principles
- **Tests alongside implementation:** each milestone adds/updates tests for its scope.
- **Verification before claims:** run tests after meaningful changes; report actual commands and outcomes.
- **Deterministic where possible:** unit/integration tests should not depend on live external paid services; use mocks/fakes, local fixtures, seeded DB, and recorded/stubbed model outputs for repeatability.
- **Separate offline evaluation from app tests:** evaluation framework measures quality/performance on versioned datasets; regression thresholds defined from observed baselines, not assumed.
- **Cross-DB practicality:** M1+ tests are `DATABASE_URL`-configurable (SQLite default); run against PostgreSQL/Neon where practical and record when not executed.

## 2. Executed M1 verification (actual)

**Environment:** Windows, Python 3.11, local SQLite, working directory `E:\ai-ecommerce-support-agent` (2026-11-14/2026-11-15).

| Check | Command | Result |
|---|---|---|
| M1 test suite (SQLite) | `cd backend && PYTHONPATH=. python -m pytest -q` | **PASS — 10 passed in 5.89s** |
| Alembic upgrade (SQLite) | `cd backend && PYTHONPATH=. DATABASE_URL=sqlite:///../data/app_migrate.db python -m alembic upgrade head` | **PASS — upgrade to `e360b7495200` (initial_schema)** |
| Mock seed/bootstrap (SQLite) | `cd . && PYTHONPATH=backend DATABASE_URL=sqlite:///./data/app_seed2.db python -c "from app.db.init_db import init_db; from app.db.seed import seed_mock_data; init_db(); seed_mock_data(); print('seed_ok_clean')"` | **PASS — `seed_ok_clean`** |
| Alembic downgrade→upgrade cycle (disposable SQLite) | `cd backend && PYTHONPATH=. DATABASE_URL=sqlite:///../data/verify_cycle.db python -m alembic downgrade base` then `... upgrade head` | **PASS** |
| Schema integrity inspection (post-cycle) | SQLite `PRAGMA` inspection on `data/verify_cycle.db` (tables/indexes/FKs) | **PASS — 17 app tables + `alembic_version`; expected PK/unique/non-unique indexes and FK relationships preserved** |
| Post-fix regression (after login rate-limit tightening) | `cd backend && PYTHONPATH=. python -m pytest -q` | **PASS — 10 passed in 5.88s** |
| Clean-start app init sanity | `cd backend && PYTHONPATH=. DATABASE_URL=sqlite:///../data/clean_start.db python -c "from app.main import app; print('app_ok', app.title)"` | **PASS — `app_ok ai-ecommerce-support-agent`** |

**M1 automated coverage (current tests):** `GET /health`, auth login success/fail, `/auth/me`, logout CSRF enforcement and session revocation, unauthenticated access, seeded RBAC roles, core schema/table registration, basic model relationships/constraints smoke, Alembic artifact/config presence.

## 3. Known gaps / untested (M1)
- **PostgreSQL/Neon runtime:** **NOT executed** (no provisioned live instance in-session). Pending: `alembic upgrade/downgrade` on Postgres, full pytest with PostgreSQL `DATABASE_URL` (+ `psycopg`), timezone/Numeric/defaults/constraints/transaction/pooling/cold-resume behavior.
- **Deployment:** Render/Neon (or alt) not verified (persistence across restarts, hosted cookies/CORS/CSRF, index rebuild behavior).
- **Not implemented in M1:** conversation/message APIs, retrieval (Chroma/BM25/RRF), embeddings, LLM integrations, agent tools/orchestration, dashboards, evaluation dataset/metrics pipeline.
- **Security tests pending:** full authz matrix for future resources, customer-isolation API scenarios (orders/conversations/tools), prompt/tool-injection workflow tests, distributed/rich rate-limit and lockout behavior.

## 4. Planned test layers (M2–M7, from strategy)

### 4.1 Unit tests (pytest)
- Chunking/parsing, retrieval components (BM25/vector/RRF/rerank interfaces), deterministic refund eligibility rules (no refund side effects), tool validation/idempotency guards, authz helpers, redaction/config/prompt helpers.

### 4.2 Integration tests (API + DB)
- Auth flows/role enforcement, customer isolation (own vs cross-customer), conversation persistence/continuity, tool flows with controlled fakes, idempotent ticket/escalation creation, knowledge admin/ingestion status. Run on SQLite by default; on PostgreSQL where practical.

### 4.3 Retrieval & RAG evaluation tests (M2/M6)
- Semantic and exact-match (SKU) fixtures; hit/recall@k/precision@k assertions and regressions.

### 4.4 Agent workflow tests (M4–M6)
- Scenario-driven orchestrator tests (grounded answer, clarification, escalation, unsupported, tool failure/bounded retry, limits, prompt-injection resistance, no duplicate escalation/ticket).

### 4.5 End-to-end (M7, feasible subset)
- API-level E2E prioritized; UI E2E optional/lightweight if feasible on free environments.

### 4.6 Security-focused tests
- Authz matrix, input validation, prompt/tool-injection cases, audit logging with redaction checks.

## 5. Evaluation framework (M6, planned)
- **Dataset:** versioned scenarios (FAQ/semantic/exact/multi-turn/order/refund/ticket/escalation/ambiguous/unsupported/injection/failures/duplicates).
- **Metrics:** retrieval (Context Precision/Recall, Hit Rate), answer (Faithfulness, Relevance, Groundedness), tools (Selection/Argument Accuracy, Success, Duplicate Action Rate), agent (Resolution, Correct/Missed Escalation, Completion), ops (Avg/P95 latency, tokens, est. cost, cost/success).
- **Methods:** programmatic/objective + LLM-as-judge with explicit rubrics (conditions recorded), offline runs/regression, online metrics from events. **Never fabricate results.**

## 6. Milestone mapping
- M1: unit + DB/auth/API integration tests (**completed locally on SQLite; Postgres runtime pending**).
- M2: chunking/index/retrieval tests + exact/semantic fixtures + rebuild-from-DB checks.
- M3: conversation/RAG response tests.
- M4: tool/orchestrator/authz/idempotency/injection workflow tests.
- M5: memory and escalation dashboard flow tests.
- M6: evaluation dataset, metrics, offline/regression runs, observability checks.
- M7: hardening and E2E/DoD scenario verification.

## 7. Known testing constraints (free-tier)
- LLM-dependent evaluations may be nondeterministic/rate-limited; use stubs for functional tests and controlled judge runs for quality eval.
- Performance numbers are environment-specific; report with provider/hardware context.
- Deployment E2E subject to host availability/ephemeral behavior; document actual conditions.