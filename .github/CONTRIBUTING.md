# Contributing

## Setup

You need [uv](https://docs.astral.sh/uv/), Node.js 22 or newer, [pnpm](https://pnpm.io/) and Docker.

```bash
cp .env.example .env
uv sync
uv run pre-commit install
pnpm --dir frontend install
docker compose up --detach db
```

Then run these in two terminals, and open http://localhost:5173:

```bash
uv run uvicorn app.main:app --reload
pnpm --dir frontend dev
```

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

## Good to know

- Files in `data/` are the provided dataset. Do not edit or reformat them.
- Tests never call a real LLM, so they need no API keys.
- The CI and hook setup is adapted from [pesu-dev/auth](https://github.com/pesu-dev/auth) (MIT License).
