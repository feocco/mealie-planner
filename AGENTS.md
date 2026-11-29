# Mealie Planner

Dinner planner for Joe's Mealie instance. It proposes a plan from recipe metadata, notifies Joe and Jess, and writes to Mealie only after the plan is accepted.

Plan generation defaults to xAI Grok (`LLM_PROVIDER=xai`, model `grok-4.7`). `LLM_PROVIDER=openai` keeps the OpenAI Responses path (`OPENAI_API_KEY`, `OPENAI_MODEL`, `OPENAI_BASE_URL`).

## Tests

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[test]'
.venv/bin/pytest
```

`.github/workflows/tests.yml` runs that pytest job on pull requests and on pushes to `main`, plus ruff, pyright, and `.cursor/skills/verify-mealie-planner/verify.py`.

## Images

`.github/workflows/container.yml` also runs pytest on pull requests, on pushes to `main`, and on workflow dispatch. It publishes `ghcr.io/<owner>/mealie-planner` only when that pytest job's result is `success`. A failed or skipped pytest job does not push tags.

The commit SHA tag is pushed for a `main` push or a workflow dispatch after that successful pytest. `:latest` is added only when the ref is `refs/heads/main`. Tag choice lives in `mealie_planner/image_tags.py`.

## Secrets

Do not put API keys, tokens, or `.env.local` in the repo, commits, pull requests, or chat. Placeholders in `.env.example` are not credentials.

## Merge

Do not merge without Joe.
