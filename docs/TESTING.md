# Testing & Evaluation Strategy

> Living document. Tests and evaluation artifacts are implemented per milestone. **No results are fabricated.** Anything only inspected/reasoned (not executed) is recorded as untested/not verified.

## 1. Principles
- **Tests alongside implementation:** each milestone adds/updates tests for its scope.
- **Verification before claims:** run tests after meaningful changes; report actual commands and outcomes.
- **Deterministic where possible:** unit/integration tests should not depend on live external paid services; use mocks/fakes, local fixtures, seeded DB, and recorded/stubbed model outputs for repeatability.
- **Separate offline evaluation from app tests:** evaluation framework measures quality/performance on versioned datasets; regression thresholds defined from observed baselines, not assumed.
- **Cross-DB practicality:** tests are `DATABASE_URL`-configurable (SQLite default); run against PostgreSQL/Neon where practical and record when not executed.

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

## 3. Executed M2 verification (actual)

**Environment:** Windows, Python 3.11, local SQLite, temp Chroma/BM25 paths per test, `E:\ai-ecommerce-support-agent` (2026-11-15). Full suite does **not** require model downloads/external services; real-model test executed separately and also included in full regression in this environment (cached model available).

| Check | Command | Result |
|---|---|---|
| M2 extraction & chunking | `cd backend && PYTHONPATH=. python -m pytest tests/test_knowledge_extraction_chunking.py -q` | **PASS — 5 passed** |
| M2 retrieval/indexing/lifecycle (mock embeddings) | `cd backend && PYTHONPATH=. python -m pytest tests/test_knowledge_retrieval.py tests/test_knowledge_indexing_lifecycle.py -q` | **PASS — 10 passed** (after BM25 tie-break/index-visibility fix and test isolation cleanup) |
| Retrieval evaluation (mock embeddings, measured) | `cd backend && PYTHONPATH=. python -m pytest tests/test_knowledge_evaluation.py -q -s` | **PASS — 1 passed**; `EVAL_METRICS {"Recall@K": 0.8, "MRR": 0.7, "Precision@K": 0.2}` (5-case fixture: semantic, exact SKU, keyword/policy, payment semantic, no-relevant-doc; dedup check passed) |
| **Real-model integration test (executed)** | `cd backend && PYTHONPATH=. RUN_REAL_MODEL_TESTS=1 python -m pytest tests/test_knowledge_real_model.py -q -s` | **PASS — 1 passed (29.25s initial / 42.61s M2.1 re-run)**; `REAL_MODEL_METRICS` recorded (384-dim, model load/cache, index/query relevance). M2.1 re-run: `{"model_load_and_first_embed_s":31.8581,"ingest_s":8.6952,"query_s":0.2208,"tracemalloc_peak_mb":169.33,"embedding_dim":384,"chunk_count":1}` (CPU/env variance). |
| **Real-model retrieval evaluation (executed, measured)** | ad-hoc script (temp SQLite/Chroma/BM25, 4 approved docs, 5 queries) | **`{"Recall@K":0.8,"MRR":0.8,"Precision@K":0.2}`**. Relevant queries returned expected top results (returns 30 days, SKU-ABC123 catalog, express 2-3 days, payments methods). No-relevant-doc query (`track my spacecraft launch`) still returned top-k results in small corpus (no relevance threshold/gating in M2 retriever) — honest limitation reflected in metrics. |
| **M2.1 knowledge API integration tests (HTTP authz/CSRF)** | `cd backend && PYTHONPATH=. python -m pytest tests/test_knowledge_api.py -q` | **PASS — 8 passed, 155 warnings in 6.10s** (fake embeddings, temp indexes). Covers: admin upload with/without CSRF, admin delete invalid/valid CSRF, admin approve/re-ingest invalid+valid CSRF, admin rebuild invalid/valid CSRF, customer & support-agent rejected (403) for admin ops, unauthenticated rejected (401), safe GETs; rejected requests verified to not modify data/state. |
| **M2.1 migration safety check (SQLite)** | `cd backend && PYTHONPATH=. DATABASE_URL=sqlite:///../data/m21_cycle.db python -m alembic upgrade head` / `downgrade base` / `upgrade head` / `current` | **PASS — upgrade/downgrade/upgrade cycle completed; head `bcc5b3de57a6`** (disposable SQLite, empty DB). |
| M3 chat tests (mocked LLM/retrieval) | `cd backend && PYTHONPATH=. python -m pytest tests/test_chat.py -q` | **PASS — 4 passed in 3.96s**. Covers grounded response with citations (approved-only retrieval enforced), conversation continuity/history/list/get, insufficient-evidence cautious/clarifying behavior (no citations), customer-only access and cross-customer ownership isolation. |
| M4 agent tools (unit/integration) | `cd backend && PYTHONPATH=. python -m pytest tests/test_agent_tools.py -q` | **PASS — 9 passed**. Covers lookup/eligibility/ticket/escalation correctness, server-side customer isolation, validation, deterministic non-refunding eligibility, idempotent ticket/escalation creation, audit/tool-execution records, prompt-injection-resistant arg validation. |
| M4 orchestration/chat integration | `cd backend && PYTHONPATH=. python -m pytest tests/test_agent_orchestration.py -q` | **PASS — 7 passed**. Covers end-to-end chat scenarios for order lookup, refund eligibility (including clarify), ticket creation (idempotent), escalation (idempotent/status), cross-customer isolation, prompt-injection-resistant routing/args, audit/tool-execution persistence. |
| Full regression (M1+M2+M2.1+M3+M4) | `cd backend && PYTHONPATH=. python -m pytest -q` | **PASS — 55 passed, 961 warnings in 34.29s**. All pytest warnings are the same external `chromadb`/Pydantic deprecation category (`PydanticDeprecatedSince211`, `chromadb==0.5.23` + `pydantic==2.12.5`). |

## 3.1 Executed M3.1 verification (actual)

**Environment:** Windows, Node `v24.18.0`, npm `11.16.0`, Python 3.11, `E:\ai-ecommerce-support-agent` (2026-11-15). No `.env`/provider keys configured. Browser automation unavailable.

| Check | Command / method | Result |
|---|---|---|
| Frontend install | `cd frontend && npm install` | **PASS (with notes)** — completed; **no pre-existing lockfile**, `package-lock.json` generated. `npm audit` reported 2 vulnerabilities (not auto-fixed). |
| Frontend production build | `cd frontend && npm run build` | **PASS** — `vite v5.4.21`, 32 modules, `dist/` produced. |
| Frontend dev server + proxy | Vite dev server + HTTP checks through proxy | **PASS (env caveats)** — app served and proxied `/health`, `/auth/*`, `/conversations*`, `/chat` to backend. Port 5173 occupied by unrelated service (used 5175); port 8000 occupied by unrelated service during verification (used backend on 8001), proxy config reverted to default `localhost:8000`. |
| Backend/frontend integration (deterministic mock LLM) | Proxy/API flow: login → `/auth/me` → create/list/get conversation → `/chat` (approved knowledge) → reload history → new conversation → logout | **PASS** — grounded response with citations, persistence/history reload verified, logout invalidated session. |
| Security review | Code review + API/proxy checks | **PASS (scoped)** — CSRF exemptions limited to `/auth/login`,`/auth/register`; missing/invalid CSRF on unsafe cookie-auth → 403; admin endpoint as customer → 403; cross-customer conversation access → 404. |
| Live Groq/Gemini smoke tests | Config/credential inspection | **NOT TESTED** — `GROQ_API_KEY`/`GEMINI_API_KEY` unset, no `.env`; no live-provider success simulated. |

**M3.1 defect fix (genuine M3):** monotonic/aware message timestamp handling in `conversation_service.add_message` to prevent ordering nondeterminism (fixed regression, full suite passed).

**M2/M2.1/M3 automated coverage (current):** prior M2/M2.1 coverage plus M3 chat tests (grounded/citations/continuity/insufficient-evidence/authz-ownership, mocked LLM/retrieval) and M3.1 proxy/API integration evidence.

### M2 resource measurements (Render Free constraint evidence, measured 2026-11-15)

| Metric | Measurement (this environment) | Notes |
|---|---|---|
| Sentence-transformers model cache (`all-MiniLM-L6-v2`, HF hub) | ~**175 MB** (`~/.cache/huggingface/hub/models--sentence-transformers--all-MiniLM-L6-v2`) | Local cached artifacts; first-time download size similar/order-of-magnitude in deploy if not pre-baked. |
| Chroma ONNX model cache (local) | ~**167 MB** (`~/.cache/chroma/onnx_models/all-MiniLM-L6-v2`) | Chroma local artifacts present in env (separate from sentence-transformers torch path used by M2). |
| Model load + first embed (real test) | **24.8563 s** (CPU) | Includes SentenceTransformer load and first encode (cached local model). Cold start on Render Free likely slower. |
| Embedding/ingest (1 small doc, 1 chunk, includes chunk+embed+DB+index rebuild) | **2.5863 s** | Small demo workload. |
| Query latency (hybrid search, small corpus) | **0.1115 s** | Warm in-process indexes/provider. |
| Tracemalloc peak (real-model test process path) | **169.33 MB** (Python allocations) | **Not total RSS**; actual process memory with PyTorch/native libs typically higher. Must be validated on target host. |
| Chroma init (PersistentClient + get/create collection) | **~1.34 s**, tracemalloc peak **~10.47 MB** | Measured with valid collection name; telemetry warnings observed but functional. |
| Dependency footprint (installed env, indicative) | `torch==2.12.0`, `sentence-transformers==3.0.1`, `chromadb==0.5.23`, `numpy==1.26.4`, `pypdf==6.10.2`, `rank-bm25==0.2.2` present | **Install size not fully measured as a clean artifact in-session** (environment has preexisting packages/conflicts); free-tier image/install size and RSS must be measured during deployment packaging (M7). |

## 4. Known gaps / untested
- **PostgreSQL/Neon runtime:** **NOT executed**. Pending: M2 migration (`bcc5b3de57a6`) and full pytest on Postgres/Neon, binary/`LargeBinary` behavior, pooling/cold-resume.
- **Deployment:** Render/Neon not verified (image/install size, RSS, startup/load/ingest latency on free tier, persistence across restarts, index rebuild on boot in hosted env).
- **Frontend automated/browser E2E:** build/proxy and API-level integration flow verified; browser console/network and full interactive UI behavior **not** verified via browser automation.
- **Live LLM providers:** Groq/Gemini **NOT TESTED** (no credentials). Live auth/model/timeout/error/quota/fallback behavior unverified.
- **Admin knowledge API endpoints:** HTTP-level authz/CSRF integration tests added in M2.1 for key cases, but coverage is not exhaustive (e.g. broader malformed payloads, large-file/edge upload permutations, CSRF behavior for any future non-cookie auth modes).
- **PDF extraction:** covered for empty/unreadable cases; rich text-layout PDFs and broader corrupted-file corpus not exhaustively tested.
- **Retrieval quality:** measured on small fixture corpora (mock and real-model) — **not** a production-scale benchmark; no-relevant-doc gating/thresholding not implemented in M2 (agent escalation/gating planned later). Reranker remains OFF (no evidence gathered/enabled).
- **Concurrency/partial-failure atomicity:** rebuild-after-mutation strategy used; concurrent admin operations and true crash-mid-update recovery not stress-tested.
- **Dependency warnings/vulns:** 961 pytest warnings (all external `chromadb` `PydanticDeprecatedSince211`); frontend `npm audit` reported 2 vulnerabilities (deferred).
- **Migration safety (edge case):** `bcc5b3de57a6` adds non-nullable `knowledge_documents.is_approved`/`index_generation` without server defaults; upgrade/downgrade cycle passes on disposable empty SQLite, but applying to a DB with pre-existing populated `knowledge_documents` rows may be unsafe without defaults. Expected M1→M2 path had no knowledge population; no corrective migration added (committed history preserved). Postgres behavior unverified.

## 5. Planned test layers (M3–M7)

### 5.1 Unit tests
- Policy/rules (deterministic refund eligibility, no refund side effects), tool validation/idempotency guards, authz helpers, redaction/config/prompt helpers.

### 5.2 Integration tests (API + DB)
- Conversation persistence/continuity, tool flows with controlled fakes, idempotent ticket/escalation creation, customer isolation (own vs cross-customer), knowledge admin HTTP endpoints.

### 5.3 Retrieval & RAG evaluation tests (M6 expansion)
- Larger labeled corpus, semantic + exact-match (SKU) fixtures, hit/recall@k/precision@k/MRR regressions.

### 5.4 Agent workflow tests (M4–M6)
- Grounded answer, clarification, escalation, unsupported, tool failure/bounded retry, limits, prompt-injection resistance, no duplicate escalation/ticket.

### 5.5 End-to-end (M7)
- API-level E2E prioritized; UI E2E optional/lightweight if feasible.

### 5.6 Security-focused tests
- Authz matrix, input validation, prompt/tool-injection cases, audit logging with redaction checks.

## 6. Evaluation framework (M6, planned/partial in M2)
- **M2 executed (measured):** small realistic support corpus, Recall@K/MRR/Precision@K, dedup/no-stale checks, real-model retrieval run recorded. Results are fixture-scoped evidence, not production claims.
- **Future:** versioned larger dataset, faithfulness/relevance/groundedness (LLM-as-judge with explicit rubrics where feasible), tool/agent/ops metrics, regression baselines, online metrics from events. **Never fabricate results.**

## 7. Milestone mapping
- M1: unit + DB/auth/API integration tests (**completed locally on SQLite; Postgres runtime pending**).
- M2: chunking/index/retrieval tests + exact/semantic/eval fixtures + rebuild/lifecycle/failure/real-model checks (**completed locally with measured evidence; Postgres/deploy runtime pending**).
- M3: conversation/RAG response tests.
- M4: tool/orchestrator/authz/idempotency/injection workflow tests.
- M5: memory and escalation dashboard flow tests.
- M6: evaluation dataset, metrics, offline/regression runs, observability checks.
- M7: hardening and E2E/DoD scenario verification.

## 8. Known testing constraints (free-tier)
- LLM-dependent evaluations may be nondeterministic/rate-limited; use stubs for functional tests and controlled judge runs for quality eval.
- Heavy ML deps/model load can be slow or memory-intensive on free hosts; keep tests isolated/mocked by default and record real measurements.
- Performance numbers are environment-specific; report with provider/hardware/context. Deployment E2E subject to host availability/ephemeral behavior.