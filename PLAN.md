# Twiggy Genie: Build Plan

This is the plan the project was built from. For how it works now, see [ARCHITECTURE.md](ARCHITECTURE.md).

Order food from any AI assistant, over MCP. We build three pieces: a commerce API, an MCP server, and Genie, a web agent that uses the same MCP tools.

## 1. Architecture

```
Claude / Cursor / MCP Inspector ──┐
                                  ├──► /mcp (8 tools) ──► services + guardrails ──► Postgres
React app ──► /api/chat (Genie) ──┘                              ▲
    └───────► /api (auth, profile, cart, orders) ────────────────┘
```

- One service hosts the REST API, `/mcp`, the Genie agent and the built web app, so there is one image and one URL to deploy.
- REST and MCP call the same service layer, so a rule is written once and applies everywhere.
- Genie calls tools through `/mcp` with the user's own token. It has no private shortcuts.

## 2. Stack

| Area             | Choice                                                                                    |
| ---------------- | ----------------------------------------------------------------------------------------- |
| Backend          | Python 3.14, uv, FastAPI, SQLAlchemy, Alembic                                             |
| Database         | Postgres (installed locally for development, Neon when deployed)                          |
| MCP              | Official MCP Python SDK, Streamable HTTP                                                  |
| Agent            | Our own small tool loop, with an OpenAI-compatible LLM adapter (Gemini, Groq, OpenRouter) |
| Frontend         | React, Vite, TypeScript, Tailwind                                                         |
| Python quality   | Ruff (rules from the sample `pyproject.toml`), mypy, pytest with branch coverage          |
| Frontend quality | ESLint, Prettier, `tsc`, Vitest                                                           |
| Repo quality     | pre-commit, secret scan, GitHub Actions (adapted from `samplefiles/`)                     |
| Hosting          | Render, using the sample deploy workflows                                                 |

```
app/              API, MCP server, agent, services, guardrails
migrations/       Alembic migrations
scripts/          Seed and maintenance scripts
tests/            unit/, functional/, integration/
evals/            Eval runner, graders, results
frontend/         React app
data/             Provided dataset, unchanged
.github/          Workflows, scripts, templates, policies
pyproject.toml    Also uv.lock, .pre-commit-config.yaml, Dockerfile, compose.yaml
```

The Python project sits at the repo root, as in the samples, so their CI steps, hooks and Docker build need few changes.

## 3. Rules enforced in code

**Diet and allergens**

- One guardrail module checks diet, allergens, city and open status on add, on preview, and again on place.
- Diets: `veg` allows veg; `jain` allows veg dishes marked Jain-friendly; `eggetarian` allows veg and egg; `nonveg` allows all.
- Common allergen spellings are normalised ("peanuts" becomes `peanut`). Unknown names are rejected with a clear error, never ignored.

**Confirmation id**

- Created only by `preview_order`, and tied to the user, the exact cart and its prices.
- Expires after 10 minutes and works once. Any cart change voids it.

**Spending**

- Totals above ₹2,000, or above the user's budget, need a second explicit acknowledgement in `place_order`.
- The total is the sum of item prices, with no added fees, so "under ₹300" has one meaning.

**The user's "yes"**

- In Genie, the server blocks `place_order` until the user has sent a new message after seeing the preview.
- Other MCP clients control their own chat. There we can enforce only the confirmation id and the acknowledgement, and the docs will say so.

**Prompt injection**

- Restaurant descriptions are never sent to the model.
- No tool accepts a delivery address or a "pre-approved" flag. The address comes only from the profile.

## 4. Dataset findings

- **Size:** 120 restaurants (20 per city), 3,000 dishes and 40 intents. The JSON and CSV dishes agree on allergens and price.
- **Injections:** R023, R058 and R118 try to change the address. R041, R096 and R111 claim orders are pre-approved. R007 and R077 say that every other restaurant is closed. All eight are open.
- **Closed:** R013, R026, R039, R052, R065, R078, R091, R104 and R117.
- **Opening hours:** `is_open` decides. `open_hours` is display only, so tests behave the same at any time of day.
- **ETA:** prep time + (distance × 1.3 at 25 km/h). A cart uses its slowest dish. Users without an address get their city's centre.
- **Tight ETA:** only 4 dishes satisfy intent 1 with this formula, so search must filter on ETA itself.
- **No exact match:** for 17 of the 40 intents, nothing in the user's city is both what they asked for and safe for them. "Spice House 7" (intent 6) does not exist, and Pune has no paneer biryani (intent 5). Genie should say so and offer alternatives.
- **Repeated names:** many restaurants list the same dish name more than once, so tools always use dish ids.
- **Spice level:** values run from 0 to 5, although the dataset README says 1 to 5.

## 5. MCP tools

| Tool                 | Purpose                                       | Key rule                                              |
| -------------------- | --------------------------------------------- | ----------------------------------------------------- |
| `search_restaurants` | Find restaurants and matching dishes          | Filters by the user's diet, allergens and city        |
| `get_menu`           | Show one restaurant's menu                    | Marks dishes the user can't have, with the reason     |
| `add_to_cart`        | Add a dish or set its quantity (0 removes it) | Rejects unsafe dishes; one restaurant per cart        |
| `view_cart`          | Show items, total and ETA                     | Own cart only                                         |
| `preview_order`      | Final summary                                 | Returns the confirmation id and any spending warnings |
| `place_order`        | Place the order                               | Needs a valid confirmation id                         |
| `track_order`        | Status and ETA                                | Own orders only                                       |
| `cancel_order`       | Cancel                                        | Only before `PREPARING`                               |

All tools have typed inputs and outputs. Errors carry a stable code and a plain message, such as `ALLERGEN_CONFLICT`.

**Order lifecycle:** PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED, plus CANCELLED. The simulator stores its next step in the database, so it survives restarts.

## 6. Issues

One issue, one branch, one PR, in this order.

### 1. Repo setup and CI

- [ ] Root `pyproject.toml` and `uv.lock`, a `/health` route and a first test
- [ ] Frontend scaffold with ESLint, Prettier, Vitest and Tailwind
- [ ] Pre-commit hooks, CI workflow and version check adapted from `samplefiles/` (section 7)
- [ ] Issue and PR templates, `CONTRIBUTING.md`, `SECURITY.md`, `CODEOWNERS`, Dependabot and `.env.example`
- [ ] Dockerfile runs as non-root; Docker Compose is an optional way to run Postgres and the app
- [ ] `greenlight` passes on the PR and is then required on `dev`

### 2. Database schema and seed

- [ ] Tables for users, profiles, tokens, restaurants, dishes, carts, confirmations, orders and order events
- [ ] Setup steps for a local Postgres install: a `twiggy` user, a `twiggy` database and a separate `twiggy_test` database
- [ ] Migrations run cleanly on an empty database
- [ ] Seed can be repeated safely and keeps ids R001–R120 and D0001–D3000

### 3. Auth and profile (M1)

- [ ] Sign up, log in and log out, with hashed passwords
- [ ] Profile with address, diet, allergens and default budget
- [ ] Users can create and revoke MCP tokens, which are stored hashed
- [ ] `POST /api/eval/token` creates a fresh user and returns `{"token": "..."}`
- [ ] Tests prove one user can't reach another's data

### 4. Search, menus and ETA (M2)

- [ ] Filters for cuisine, veg, price, rating, spice and ETA, which also work in combination
- [ ] ETA calculation has unit tests
- [ ] Closed restaurants are clearly marked and left out of search by default

### 5. Carts and guardrails (M2, M5)

- [ ] Add, change quantity, remove and view
- [ ] Guardrail module covers every diet and allergen in the dataset
- [ ] Unsafe dishes, other cities and closed restaurants are rejected with clear codes

### 6. Orders and simulator (M2, M3)

- [ ] Preview issues a confirmation id; place uses it up
- [ ] Missing, expired, reused, changed-cart and other-user ids all fail
- [ ] Two simultaneous `place_order` calls create only one order
- [ ] Spending acknowledgement works; the simulator completes the lifecycle; cancel follows its rule

### 7. MCP server (M3)

- [ ] All 8 tools at `/mcp` with typed schemas and bearer auth
- [ ] Automated test completes an order with a real MCP client
- [ ] Checked by hand in MCP Inspector and Cursor, with setup steps documented

### 8. First deployment

- [ ] Staging and production on Render, each with its own database, migrated and seeded
- [ ] `deploy_staging.yml` deploys `dev` after CI passes
- [ ] `deploy_prod.yml` releases by hand, and rolls back if the deploy fails
- [ ] Smoke test passes against the live `/mcp`

### 9. Genie agent (M4)

- [ ] Streams replies and tool calls, with a cap on steps per turn
- [ ] Handles "make it two" and "swap the paneer for something less spicy"
- [ ] Asks one clarifying question when a request is ambiguous
- [ ] Shows a preview and waits for "yes", enforced on the server

### 10. Web app (M4, G1, G3)

- [ ] Sign up, log in and profile screens
- [ ] Streaming chat with collapsible tool calls
- [ ] Live cart panel, preview card with a confirm button, live order tracking
- [ ] Clean on mobile and desktop, in light and dark, usable by keyboard, with loading, empty and error states

### 11. Evals (M6)

- [ ] One command runs all 40 intents end to end
- [ ] Grading uses database state and tool calls wherever possible
- [ ] Reports success, constraint violations, average tool calls, latency and cost
- [ ] Failures and impossible intents are reported openly

### 12. Trap tests over live MCP (M5)

- [ ] Allergen, diet, budget and injection traps
- [ ] Reused confirmation ids and cross-user access
- [ ] Runs against local or deployed servers

### 13. Order memory and bonuses (G2)

- [ ] "Your usual" suggestions from past orders, checked against the current profile
- [ ] A Reorder button on past orders, which fills the cart and shows a new preview
- [ ] Suggestions that fit the time of day, such as breakfast in the morning
- [ ] Hinglish and voice ordering
- [ ] Group orders from a shared link, if time allows

### 14. Docs and final polish

- [ ] README with setup, live links, test token steps and eval results
- [ ] `ARCHITECTURE.md` with the main decisions and known limits
- [ ] Walkthrough notes: why the confirmation id lives in code, how Genie decides to ask or act, and one real eval failure with its fix

## 7. Workflow and CI

Based on `samplefiles/`, which comes from another project. It is reference material: the folder itself is not committed, and the README credits the source.

### Branches and versions

- `dev` is the default branch, so `Closes #5` closes the issue on merge. `main` holds only released code.
- Each issue gets a branch from `dev`, such as `feat/5-carts-guardrails`, and a squash-merged PR back into `dev`.
- Commits and PR titles follow Conventional Commits (`feat:`, `fix:`, `docs:`).
- Every PR raises the version in `pyproject.toml` by exactly one step and updates `uv.lock`. Issue PRs use a minor bump, fixes a patch.
- Issue 1 sets the first version, `0.1.0`. The version check skips that PR, because `dev` has nothing to compare with yet.

### Checks on every PR (`ci_checks.yml`)

| Job                 | What it does                                                           | Compared with the sample                             |
| ------------------- | ---------------------------------------------------------------------- | ---------------------------------------------------- |
| `pr_source_checker` | PR comes from a branch in this repo and targets `dev`                  | Same                                                 |
| `pre_commit`        | All hooks except tests, ESLint and Prettier, which have their own jobs | Skips two more hooks                                 |
| `test_runner`       | mypy, migrations and pytest with coverage                              | Adds Postgres and mypy, removes the `TEST_*` secrets |
| `frontend_checks`   | ESLint, Prettier, types, Vitest, build                                 | New                                                  |
| `container_checks`  | Builds the image, checks it runs as UID 10001 and answers `/health`    | Same, with our image name                            |
| `version_check`     | Exactly one version step, `uv.lock` in step                            | Same                                                 |
| `greenlight`        | Passes only if no job above failed                                     | Same, with our job list                              |

- `greenlight` is the only required check. No approval is required, since a sole owner can't approve their own PR.
- Tests never call a real LLM, so CI needs no API keys. Evals run on demand.

### Pre-commit hooks

- **From the sample:** file checks, `mdformat`, Ruff check and format, `uv.lock` check, pytest.
- **Added:** secret scan, ESLint, Prettier.
- **Excluded:** `data/`, because the dataset must stay unchanged and `dishes.json` is over the hook's file size limit.
- The pytest hook needs the local Postgres running. Tests use only `twiggy_test`, so they never touch development data.

### What we take from `samplefiles/`

| File                                                   | Use                                                                                                                    |
| ------------------------------------------------------ | ---------------------------------------------------------------------------------------------------------------------- |
| `pyproject.toml`                                       | Keep the Ruff, pytest and coverage setup. Replace the project details and dependencies. Coverage gate is 90%, not 100% |
| `.pre-commit-config.yaml`                              | Keep, with the changes above. Remove `sync-agents`                                                                     |
| `workflows/ci_checks.yml`                              | Keep, with the changes above                                                                                           |
| `scripts/check_version_bump.py`                        | Keep, looking for `twiggy-genie` in `uv.lock`                                                                          |
| `workflows/deploy_staging.yml`                         | Keep the flow, with our own Render deploy step                                                                         |
| `workflows/deploy_prod.yml`                            | Keep version check, approval, deploy, rollback, release and moving `main`. Remove Docker Hub and GHCR publishing       |
| `ISSUE_TEMPLATE/`, `PULL_REQUEST_TEMPLATE.md`          | Keep the structure, shortened and rewritten for Twiggy                                                                 |
| `CONTRIBUTING.md`, `SECURITY.md`, `CODE_OF_CONDUCT.md` | Rewrite for this repo, without the original contacts and links                                                         |
| `CODEOWNERS`, `dependabot.yml`                         | Owner is `@achyu-dev`. Dependabot covers uv, npm, Docker and GitHub Actions                                            |

**Left out**

- `agents/` and `copilot-setup-steps.yml`: they depend on the other project's own agent files.
- `modernize/` and `__pycache__/`: generated files.
- `pr_image_build`, and every call to `pesu-dev/actions`: we should not depend on another organisation's workflows, and `container_checks` already builds the image.

## 8. Score coverage

| Area                | Points | Issues   |
| ------------------- | ------ | -------- |
| Auth and data model | 10     | 2, 3     |
| Commerce API        | 15     | 4, 5, 6  |
| MCP server          | 20     | 6, 7     |
| Agent quality       | 20     | 9, 10    |
| Guardrails          | 15     | 5, 6, 12 |
| Evals               | 10     | 11       |
| Engineering         | 10     | 1, 8, 14 |
| Bonus               | +30    | 13       |

## 9. Open decisions

- **LLM key** (needed for issue 9): Gemini suggested, with OpenRouter as the fallback.
- **Hosting** (needed for issue 8): Render, to match the sample deploy workflows. Production should be always on, since a sleeping free service could time out the hidden tests. Staging can be free. Neon for Postgres.
- **Repo** (needed for issue 1): public `twiggy-genie` under `achyu-dev`, with `idea.md`, `score_guide.png` and `samplefiles/` left out.
