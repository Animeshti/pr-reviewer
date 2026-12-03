# AI PR Reviewer

A GitHub App that reviews pull requests with Nemotron 3 Ultra.
FastAPI + Postgres + Redis/RQ, deployed with Docker.

## Quick start

```bash
cp .env.example .env        # then put your real LLM_API_KEY in .env
docker compose up --build
```

- Liveness:  http://localhost:8000/health
- Readiness: http://localhost:8000/ready  (checks Postgres + Redis)
- API docs:  http://localhost:8000/docs

## Smoke-test your LLM key

```bash
docker compose exec api python -m scripts.test_llm
```

## Run tests

```bash
docker compose exec api pytest -q
```

## Roadmap
See the build plan: webhook receiver → queue/worker → LLM review → post comments → eval harness → deploy.
