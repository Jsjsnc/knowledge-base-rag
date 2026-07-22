# Contributing

This is an individual job-seeking portfolio project. Small, focused fixes and reproducibility improvements are
welcome, but the maintainer may decline broad feature work that makes the system harder to explain or finish.

## Before making a change

1. Use only public or synthetic data. Do not upload employer, customer, personal, or licensed commercial documents.
2. Do not commit `.env`, credentials, tokens, generated uploads, local evaluation runs, or demo state.
3. Keep FastAPI, Vue, Celery, PostgreSQL/pgvector, and Redis boundaries explicit; avoid adding infrastructure only for
   architectural appearance.
4. Automated tests must use deterministic providers. Any real LLM, Embedding, or Rerank run requires explicit human
   confirmation and must record its configuration and raw results.
5. Follow the repository license. Contributions do not grant permission to resubmit the project as another person's
   portfolio or academic work.

## Local checks

```powershell
cd backend
.\.venv\Scripts\python.exe -m pip install -c requirements.lock -e ".[dev]"
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m mypy app

cd ..\frontend
npm ci
npm run type-check
npm test
npm run build
```

From the repository root, run the release preflight without external model calls:

```powershell
.\scripts\release-check.ps1
```

Keep commits scoped to one concern and explain the user-visible behavior, tests, data boundary, and remaining risk in
the pull request description.
