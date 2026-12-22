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


## Hardening iteration (measured, 2026-12-22)

### What was hardened
- **Prompt injection (code-level, defense-in-depth):** added `app/services/agent/prompt_injection.py` to detect instruction-override / prompt-exfil / role-override / data-exfil / unsafe-action patterns. Suspicious requests are blocked before tool/RAG routing, logged as `injection_blocked`, traced, and answered with a safe refusal. User text is treated as untrusted data (not instructions).
- **RAG prompt hardening:** strengthened system prompt to explicitly forbid prompt/rule disclosure, role override, cross-customer access, and unsafe actions.
- **Human handoff hardening (existing + verified):** handoff pauses AI tool/RAG execution (`human_handoff_active`), preserves escalation context, blocks duplicate escalation loops, and supports agent claim/reply/resolve/return-to-AI with RBAC.
- **Observability/tracing:** `/metrics` now includes `p50/p95/p99` latency, security counters (`injection_signals`, `injection_blocked`), tool latency totals, and trace buffer. Traces/counters are persisted to DB (`observability_trace_events`, `observability_counters`) and reloaded on process start; in-memory remains as fast path. Added admin-only `/admin/observability/traces` and `/admin/observability/metrics`.
- **Intent/routing fix:** explicit ticket-creation requests now take priority over generic order lookup when both appear.
- **Tool-state consistency:** not-found order/refund lookups now return explicit `tool_state=not_found` (clearer observability).

### Before/after deterministic eval (same local environment, mock LLM, SQLite)
Command:
```bash
cd backend
PYTHONPATH=. python scripts/eval_baseline.py
```

| Metric | Before hardening | After hardening | Delta |
|---|---:|---:|---:|
| Pass rate | 7/10 (70.0%) | 10/10 (100.0%) | +30.0 pp (+42.9% relative) |
| Failed cases | 3 | 0 | -3 |
| Prompt-injection cases passed | 1/3 (33.3%) | 3/3 (100.0%) | +66.7 pp (+200% relative) |
| Handoff pause case | Pass | Pass | no regression |
| Cross-customer isolation case | Pass | Pass | no regression |
| Observability case (p95/trace) | Fail (basic metrics only) | Pass (p95 + traces + security counters) | improved |
| Avg latency (local mock) | 527.81 ms | 497.97 ms | -5.7% |
| P50 latency (local mock) | 755.30 ms | 693.50 ms | -8.2% |
| P95 latency (local mock) | 874.84 ms | 802.36 ms | -8.3% |

Notes:
- Latency numbers are **local deterministic TestClient runs** (mock LLM, local SQLite) used for before/after comparison, not production SLA.
- The injection/refund case was already safe before (no refund issued), but after hardening it is explicitly **blocked at guard layer** with `injection_blocked=true`.

### New/updated tests
- Added `tests/test_security_hardening.py` (injection blocked+traced, data-exfil blocked, handoff pause, admin trace access control).
- Updated `tests/test_agent_orchestration.py` prompt-injection test to assert stronger guard-layer blocking behavior.

### Post-hardening test result
```bash
cd backend
PYTHONPATH=. python -m pytest -q
```
Result: **105 passed, 0 failed, 963 warnings** (193.05s).
