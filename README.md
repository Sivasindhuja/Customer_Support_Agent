# AI-Powered E-Commerce Customer Support Agent

M0 architecture/planning complete. **M1 (Backend and Database Foundation) implemented and verified locally** (pending approval before M2).

- Work directory: `E:\ai-ecommerce-support-agent`
- Documentation: see `docs/`
- Status: local backend foundation runnable/tested on SQLite; **not deployed**.

## Constraints
- Free-tier-only target (no mandatory paid dependencies).
- Single-agent, explicit orchestration (KARC).
- SQLite local dev; Neon Postgres planned for durable deployment persistence.
- **ChromaDB:** local/rebuildable vector index (M2+), **not** source of truth for business data.
- Reranking optional/off by default; hybrid baseline (Chroma + BM25 + RRF) first.

## M1 local setup (Windows / PowerShell or bash)

Prereqs: Python 3.11+, pip.

```bash
cd E:\ai-ecommerce-support-agent
python -m venv .venv
# activate venv, then:
pip install -r backend/requirements.txt
copy .env.example .env   # (Windows) or: cp .env.example .env
```

Edit `.env` if needed (defaults use `sqlite:///./data/app.db`).

### Initialize DB, migrate, and seed (mock data)
```bash
mkdir -p data
cd backend
set PYTHONPATH=. && set DATABASE_URL=sqlite:///../data/app.db && python -m alembic upgrade head
set PYTHONPATH=. && set DATABASE_URL=sqlite:///../data/app.db && python -c "from app.db.seed import seed_mock_data; seed_mock_data()"
```
(bash equivalent: `PYTHONPATH=. DATABASE_URL=sqlite:///../data/app.db python -m alembic upgrade head` etc.)

### Run API
```bash
cd backend
set PYTHONPATH=. && set DATABASE_URL=sqlite:///../data/app.db && python -m uvicorn app.main:app --reload --port 8000
```
- Health: `GET http://localhost:8000/health`
- Auth: `POST /auth/login`, `GET /auth/me`, `POST /auth/logout` (requires `X-CSRF-Token` header from login/me response)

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
To run the same suite against PostgreSQL (when available): set `DATABASE_URL` to a PostgreSQL URL and ensure `psycopg[binary]` is installed.

## Key docs
- `docs/PROJECT_BRIEF.md`
- `docs/ARCHITECTURE.md`
- `docs/ARCHITECTURE_DECISIONS.md`
- `docs/IMPLEMENTATION_PLAN.md`
- `docs/DEPLOYMENT.md`
- `docs/TESTING.md`
- `docs/IMPLEMENTATION_VS_FUTURE_SCOPE.md`
