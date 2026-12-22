# AI-Powered E-Commerce Customer Support Agent

AI-powered e-commerce customer support system (single-agent, KARC) with grounded RAG, controlled support tools, auditable actions, and human handoff.

- Work directory: `E:i-ecommerce-support-agent`
- Documentation: see `docs/`
- Status (local, SQLite): M1-M4 implemented/verified; M5 memory+support handoff WIP present and passing local tests (**not deployed**; live Groq/Gemini/Neon/Render not verified in this workspace run).
- Evidence: see `docs/EVALUATION_REPORT.md` (local measured test run) and `GET /metrics` for basic runtime counters.

## Constraints
- Free-tier-only target (no mandatory paid dependencies).
- Single-agent, explicit orchestration (KARC).
- SQLite local dev; Neon Postgres planned for durable deployment persistence.
- **ChromaDB:** local/rebuildable vector index (M2+), **not** source of truth for business data.
- Reranking optional/off by default; hybrid baseline (Chroma + BM25 + RRF) first.

## M1–M3 local setup (Windows / PowerShell or bash)

Prereqs: Python 3.11+, pip, Node.js 18+ (for frontend dev). M2+ adds `chromadb`, `sentence-transformers`, `pypdf`, `rank-bm25`, `numpy` (heavier ML stack).

```bash
cd E:\ai-ecommerce-support-agent
python -m venv .venv
# activate venv, then:
pip install -r backend/requirements.txt
copy .env.example .env   # (Windows) or: cp .env.example .env
```

Edit `.env` if needed (defaults use `sqlite:///./data/app.db`). Key M3 config (optional for mocked/test paths): `LLM_PRIMARY_PROVIDER`, `LLM_FALLBACK_PROVIDER`, `GROQ_API_KEY`, `GROQ_MODEL`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `LLM_TIMEOUT_SECONDS`, `LLM_MAX_TOKENS`, `CHAT_HISTORY_MAX_MESSAGES`. Retrieval config from M2 remains applicable.

### Initialize DB, migrate, and seed (mock data)
```bash
mkdir -p data
cd backend
set PYTHONPATH=. && set DATABASE_URL=sqlite:///../data/app.db && python -m alembic upgrade head
set PYTHONPATH=. && set DATABASE_URL=sqlite:///../data/app.db && python -c "from app.db.seed import seed_mock_data; seed_mock_data()"
```
(bash: `PYTHONPATH=. DATABASE_URL=sqlite:///../data/app.db python -m alembic upgrade head` etc.)

### Run backend API
```bash
cd backend
set PYTHONPATH=. && set DATABASE_URL=sqlite:///../data/app.db && python -m uvicorn app.main:app --reload --port 8000
```
- Health/metrics: `GET http://localhost:8000/health`, `GET http://localhost:8000/metrics`
- Auth: `POST /auth/login`, `GET /auth/me`, `POST /auth/logout` (CSRF required for unsafe cookie-auth requests; `/auth/login` exempt as auth entry point)
- M3/M4 chat (customer, session + CSRF for unsafe requests): `POST /conversations`, `GET /conversations`, `GET /conversations/{id}`, `POST /chat` (grounded RAG + controlled tools: order lookup, refund eligibility check [non-refunding], support ticket creation, human escalation; server-side authz/isolation/audit)

### Run frontend (dev)
```bash
cd frontend
npm install
npm run dev
```
Vite dev server (default `http://localhost:5173`) proxies API routes to `http://localhost:8000`. Basic customer chat UI: login, conversation list/history, send/receive, citations, loading/error states. (Frontend source scaffolded; build/runtime not verified in this environment.)

### M2 Knowledge admin endpoints (admin-only, session + CSRF for unsafe methods)
- `POST /admin/knowledge/documents` (multipart: `file`, optional `title`, `approve`)
- `GET /admin/knowledge/documents`, `GET /admin/knowledge/documents/{id}`
- `POST /admin/knowledge/documents/{id}/reingest?approve=...`, `POST /admin/knowledge/documents/{id}/approve?approved=...`
- `DELETE /admin/knowledge/documents/{id}`
- `POST /admin/knowledge/rebuild-indexes`
- `GET /admin/knowledge/search?q=...&top_k=...&approved_only=...` (hybrid Chroma+BM25+RRF with source attribution)

### Demo credentials (mock seed)
- Admin: `admin@example.com` / `AdminPass123!`
- Support agent: `agent@example.com` / `AgentPass123!`
- Customer: `customer@example.com` / `CustomerPass123!`
- Customer: `bob@example.com` / `CustomerPass123!`

### Run tests (SQLite)
```bash
cd backend
set PYTHONPATH=. && python -m pytest -q
```
- Chat tests (mocked LLM/retrieval): `python -m pytest tests/test_chat.py -q`
- Real-model integration test (`all-MiniLM-L6-v2`, 384-dim): `set RUN_REAL_MODEL_TESTS=1 && python -m pytest tests/test_knowledge_real_model.py -q -s`
- PostgreSQL/Neon runtime and deployment remain unverified.

## Key docs
- `docs/PROJECT_BRIEF.md`
- `docs/ARCHITECTURE.md`
- `docs/ARCHITECTURE_DECISIONS.md`
- `docs/IMPLEMENTATION_PLAN.md`
- `docs/DEPLOYMENT.md`
- `docs/TESTING.md`
- `docs/IMPLEMENTATION_VS_FUTURE_SCOPE.md`
