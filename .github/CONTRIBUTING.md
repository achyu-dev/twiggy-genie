# Contributing

## Setup

You need [uv](https://docs.astral.sh/uv/), Node.js 22 or newer, [pnpm](https://pnpm.io/) and [PostgreSQL](https://www.postgresql.org/download/) 17 or newer.

Create the database user and two databases, one for development and one for tests. The password is for local use only.

```bash
sudo -u postgres psql -c "CREATE ROLE twiggy LOGIN PASSWORD 'twiggy'"
sudo -u postgres createdb -O twiggy twiggy
sudo -u postgres createdb -O twiggy twiggy_test
```

Then install everything, create the tables and load the dataset:

```bash
cp .env.example .env
uv sync
uv run pre-commit install
pnpm --dir frontend install
uv run alembic upgrade head
uv run python -m scripts.seed
```

Run these in two terminals, and open http://localhost:5173:

```bash
uv run uvicorn app.main:app --reload --timeout-graceful-shutdown 1
pnpm --dir frontend dev
```

Genie needs an `LLM_API_KEY` in `.env`. Everything else works without one.

### With Docker instead

`docker compose up --build` runs the app and its own database, with the tables and dataset loaded. Open http://localhost:8000.

## Changing the database

1. Edit the tables in `app/models.py`.
1. Run `uv run alembic revision --autogenerate --rev-id 0003 -m "add something"`, with the next free number.
1. Read the new file in `migrations/versions/`. Alembic does not notice every change, such as edited check constraints.
1. Run `uv run alembic upgrade head`.

## Making a change

1. Pick an issue and create a branch from `dev`, such as `feat/5-carts-guardrails`.
1. Make the change and add tests for it.
1. Raise `version` in `pyproject.toml` by one step, then run `uv lock`. Use a minor bump for an issue and a patch for a fix.
1. Open a PR into `dev` with `Closes #<issue>` in the description.

Commit messages and PR titles follow [Conventional Commits](https://www.conventionalcommits.org/): `feat:`, `fix:`, `docs:`, `test:`, `refactor:`, `ci:` or `chore:`.

## Checks

| What         | Command                                                    |
| ------------ | ---------------------------------------------------------- |
| All hooks    | `uv run pre-commit run --all-files`                        |
| Python types | `uv run mypy`                                              |
| Python tests | `uv run pytest --cov`                                      |
| Frontend     | `pnpm --dir frontend lint`, `typecheck`, `test` or `build` |

CI runs the same checks and also builds the Docker image. A PR can be merged once `Greenlight` passes.

### Evals and trap tests

The evals use a real language model, so they run on demand and not in CI. [evals/README.md](../evals/README.md) explains both.

| What                                           | Command                                              |
| ---------------------------------------------- | ---------------------------------------------------- |
| How well Genie orders, with the real model     | `uv run python -m evals.run`                         |
| Attempts to trick `/mcp`, on a running service | `uv run python -m evals.traps http://localhost:8000` |

## Good to know

- Files in `data/` are the provided dataset. Do not edit or reformat them.
- Tests erase the database they run on. They use `twiggy_test`, or the one in `TEST_DATABASE_URL`, and refuse any name that does not end in `_test`.
- Tests never call a real LLM, so they need no API keys.
- The CI and hook setup is adapted from [pesu-dev/auth](https://github.com/pesu-dev/auth) (MIT License).
