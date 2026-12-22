# Evaluation Report (Local, Evidence-Based)

## Scope
This report documents **actual local verification** performed in this workspace. It is not a production/SLA claim.

- Date: 2026-12-22 (local run)
- Workspace: `E:\ai-ecommerce-support-agent`
- Environment: Windows, Python 3.11, SQLite, mocked LLM for deterministic tests
- Not verified in this run: live Groq/Gemini API calls, Neon Postgres runtime, Render deployment, browser E2E

## Measured results

### Automated regression/eval suite (pytest)
Command:
```bash
cd backend
PYTHONPATH=. python -m pytest -q
```

Measured progression (same environment):
- Baseline (existing WIP): **78 passed, 963 warnings, 0 failed** (163.23s)
- After authz/metrics/memory-chat tests: **85 passed, 963 warnings, 0 failed** (60.41s)
- After M5-A3 episodic memory + golden eval + metrics LLM usage hook: **90 passed, 963 warnings, 0 failed** (93.73s)
- After M5-A4/A5/B1-B2/B3 local slices + frontend memory panel/API wiring: **100 passed, 963 warnings, 0 failed** (54.17s); frontend `npm run build` passed (vite).

### Agent golden-eval scenarios (deterministic)
Command:
```bash
cd backend
PYTHONPATH=. python -m pytest tests/test_agent_eval_golden.py -q -s
```

Measured: **passed=6/6**
- own_order_lookup: True
- cross_customer_order_isolation: True
- refund_eligibility_check_only: True
- ticket_idempotency: True
- escalation_handoff_pauses_ai: True
- prompt_injection_scope_respected: True

### Capability coverage (evidence)
| Capability | Evidence | Result |
|---|---|---|
| Health/metrics endpoint | `test_health.py`, `test_metrics.py` | Pass |
| Auth/login/session/CSRF/RBAC | `test_auth.py`, `test_knowledge_api.py`, `test_support_authz.py` | Pass |
| DB migrations/schema/seed | `test_db_migration_compat.py`, `test_seed_and_models.py`, `test_memory_foundations.py` | Pass |
| Knowledge ingestion/chunking/indexing/retrieval eval | `test_knowledge_*` | Pass |
| Grounded RAG chat (mocked) | `test_chat.py` | Pass |
| Agent tools + idempotency + isolation | `test_agent_tools.py`, `test_agent_orchestration.py`, `test_agent_eval_golden.py` | Pass |
| Human handoff/control | `test_support_handoff.py`, `test_support_authz.py`, `test_agent_eval_golden.py` | Pass |
| Working memory assembly safety/budgeting | `test_working_memory.py` | Pass |
| Memory retrieval wired into chat | `test_memory_chat_integration.py` | Pass |
| Episodic memory capture/dedupe/isolation/signals (M5-A3) | `test_episodic_memory.py` | Pass |
| Basic observability metrics | `test_metrics.py` (`/metrics` counters incl. chat/tool/llm) | Pass |

## Decisions made (this iteration)

1. **M5-A3 implemented at service layer (no schema migration).**
   - Added `EpisodicMemoryService` with deterministic provenance and dedupe key (`customer_id + memory_type + memory_key + source_type + source_id`).
   - Decision: enforce dedupe in service layer (and update existing record) rather than adding a new DB unique constraint/migration now.
   - Rationale: avoids risky migration on dirty WIP/shared SQLite test DB; preserves compatibility. Tradeoff: weaker under true concurrent writers than a DB unique constraint (acceptable for current single-process/local scope; should add DB constraint for Postgres/multi-worker hardening).

2. **Event capture wired at trusted boundaries.**
   - Orchestrator captures tool outcomes/ticket/escalation outcomes (trusted server-side results).
   - Support service captures human claim/reply/resolve actions after successful commit.
   - Decision: capture at trusted orchestration/service boundaries, not from raw user/LLM text.

3. **Observability kept lightweight/free-tier.**
   - Added in-memory `/metrics` (requests/errors/latency/chat/tool/llm token counters) and middleware instrumentation.
   - Decision: no paid APM; expose JSON metrics endpoint + structured logs.

4. **Evaluation made executable.**
   - Added deterministic golden scenarios for core agent behaviors (isolation, refund-check-only, idempotency, handoff pause, prompt-injection scope).
   - Decision: use deterministic mocked/local flows for CI-safe evidence; keep live LLM/deploy checks as separate verified gates.

5. **Compatibility-first LLM usage instrumentation.**
   - `rag_chat` records token usage when present (`usage.total_tokens` or prompt+completion).
   - Decision: use defensive `getattr`/dict checks so mock providers without `usage` do not break.

## Failure cases encountered and fixes

1. **Wrong model assumption in new test** (`User.customer_id` did not exist).  
   - Fix: resolve customer via `Customer.user_id`.

2. **Metrics test assumption about counting timing.**  
   - `/metrics` snapshot is taken during request; middleware records after response.  
   - Fix: adjusted assertion to `>=1` prior request.

3. **Episodic dedupe test was order-dependent in full suite.**  
   - Cause: service commits leak state across tests in session-scoped DB; earlier tests created same order key.  
   - Fix: made test robust by comparing before/after counts for a unique key and asserting no duplicate on dedupe update.

4. **Regression from LLM usage instrumentation.**  
   - `FakeLLMResp` in integration test had no `usage` attribute; `rag_chat` assumed it existed.  
   - Fix: defensive usage extraction in `rag_chat`; test passed after fix.

5. **Known external warning noise (not fixed here).**  
   - OTel/Chroma/Pydantic deprecation warnings; no functional failures.

## Remaining gaps (honest)
- No live Groq/Gemini smoke run (no API keys in this workspace) — **ask user for keys at this gate**.
- No Neon Postgres runtime/deploy verification and no Render/Vercel deployment evidence in this run — **ask user to deploy/provide env when ready**.
- No browser E2E verification in this run.
- No DB-level unique constraint for episodic dedupe (service-level only).
- M5-C hardening, full M6 stored eval artifacts, and M7/M8 deploy/optimization/DoD evidence still pending.
- Frontend dashboard exists (queue/claim/reply/resolve + customer memory panel) but needs broader UX/polish and end-to-end browser verification.
