# Deployment (Free-Tier Target)

## Constraint
Deployment and development must remain **completely free** (no paid subscriptions/services required).

## Recommended free stack (verified 2026-12-18)

| Component | Choice | Free? | Notes |
|---|---|---:|---|
| Backend API | **Render Web Service (Free)** | Yes | Free instance sleeps after inactivity; 750 free instance-hours/workspace/month. Good for demo. |
| Frontend | **Vercel Hobby** | Yes | Static React/Vite deploy is free. Use `VITE_API_BASE_URL` to point to Render backend. |
| Database | **Neon Postgres Free** | Yes | Permanent free plan ($0), no credit card stated by Neon. 1 GB storage/project, 100 CU-hours/project/month, scale-to-zero after 5 min. |
| LLM (optional) | **Groq/Gemini free API tiers** (user-supplied keys) | Yes (with limits) | Runtime supports config-driven provider/fallback; tests are mocked and require no keys. |
| Embeddings/vector | **Local sentence-transformers + Chroma + BM25** | Yes | Runs in-process; Chroma/BM25 artifacts are rebuildable (ephemeral on Render free disk). |

## Why not Render Postgres Free
Render's free Postgres database is **not long-term free**:
- 1 free Postgres DB per workspace, 1 GB.
- **Expires 30 days after creation**.
- 14-day grace period to upgrade, then Render deletes the DB/data.
- No backups / no managed connection pooling.

Source (Render docs/pricing, checked 2026-12-18): https://render.com/docs/free , https://render.com/pricing

## Why Neon Postgres Free
Neon Free is $0/month and permanent (not a 30-day trial):
- 100 projects, 10 branches/project.
- 100 CU-hours/project/month (enough for small demo usage with scale-to-zero).
- 1 GB Postgres storage/project (20 GB total across projects).
- 5 GB egress/project/month.
- Scale-to-zero after 5 minutes inactivity.

Source (Neon docs/pricing, checked 2026-12-18): https://neon.com/docs/introduction/plans , https://neon.com/pricing

## Vercel frontend notes
Vercel Hobby is free and suitable for static SPA hosting. Hobby is intended for personal/non-commercial use (per Vercel terms/fair-use). For this demo/assignment, it is acceptable; for commercial production, use Pro.

Source (checked 2026-12-18): https://vercel.com/docs/plans/hobby

## Backend deploy (Render)
1. Create a Neon free project/database and copy the connection string.
2. In Render, create a **Web Service** from this repo.
   - Root: `backend`
   - Build: `pip install -r requirements.txt`
   - Start: `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
3. Set env vars:
   - `DATABASE_URL` = Neon Postgres URL (use `postgresql+psycopg://...?...sslmode=require`; install/add psycopg driver if deploying to Postgres)
   - `SESSION_SECRET` = random secret
   - `SESSION_COOKIE_SECURE=true`
   - `SESSION_COOKIE_SAMESITE=none` (required for cross-site Vercel->Render cookie auth)
   - `CORS_ALLOW_ORIGINS=https://<your-vercel-app>.vercel.app`
   - `FRONTEND_ORIGIN=https://<your-vercel-app>.vercel.app`
   - Optional: `GROQ_API_KEY` / `GEMINI_API_KEY`
4. Run migrations/seed (one-off shell): `python -m alembic upgrade head` and seed script if needed.

A starter `render.yaml` is included at repo root.

## Frontend deploy (Vercel)
1. Import `frontend/` as a Vercel project.
2. Set env var: `VITE_API_BASE_URL=https://<your-render-backend>.onrender.com`
3. Build command: `npm run build`; output: `dist`.

`frontend/vercel.json` includes SPA rewrite.

## Local dev (free)
```bash
# backend
cd backend
python -m venv .venv
# activate venv
pip install -r requirements.txt
cp ../.env.example ../.env   # or copy on Windows
set PYTHONPATH=. && python -m alembic upgrade head
set PYTHONPATH=. && python -c "from app.db.seed import seed_mock_data; seed_mock_data()"
set PYTHONPATH=. && python -m uvicorn app.main:app --reload --port 8000

# frontend
cd frontend
npm install
npm run dev
```

## Important production caveats (free tier)
- Render free web services sleep on idle and have ephemeral filesystem (Chroma/BM25 local files may be lost on restart; rebuild from DB).
- Neon free has compute/storage limits; sufficient for demo.
- Cross-site cookies require HTTPS + `SameSite=None; Secure` and correct CORS allowlist.
- Real LLM providers are optional and rate/quota-limited on free tiers; tests use mocks.
