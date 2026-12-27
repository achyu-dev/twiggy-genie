# Twiggy Genie: order food from any AI assistant, over MCP

- **What it does:** say what you feel like eating, in English, Hindi or Hinglish, and get a safe order. It works in Twiggy's own chat, called Genie, and in any assistant that supports MCP.
- **How it is built:** one Python service holds the shop, the MCP server and Genie. The rules on diet, allergies, spending and confirmation are in code, so no prompt can talk its way past them.
- **What is next:** one-click connection with OAuth, group orders and stronger evals. See [the plan](https://github.com/achyu-dev/twiggy-genie/issues/29).

**Try it:** [twiggy-genie-cij9.onrender.com](https://twiggy-genie-cij9.onrender.com) · [API docs](https://twiggy-genie-cij9.onrender.com/docs) · MCP endpoint: `https://twiggy-genie-cij9.onrender.com/mcp`

Restaurants, orders and deliveries are simulated. No real food or money is involved.

![Genie shows the order and waits for a yes](docs/images/web-desktop.png)

## What you can do

- **Order in your own words:** "something spicy under ₹300 that arrives in 30 minutes, no peanuts". Then "make it two", or "swap it for something milder".
- **See what Genie does:** answers stream in with every tool call, next to a live cart and order tracking.
- **Stay safe:** dishes that break your diet or contain your allergens are refused. Nothing is ordered before you see a preview and say yes. Above ₹2,000 or your budget, you are asked twice.
- **Order quicker:** your usual order, "Order again" on past orders, and ideas for the time of day.
- **Speak:** talk to Genie in English or Hindi and hear the answer, in browsers with speech recognition.

| Choices, with reasons                                                                                               | On a phone: your usual, voice and past orders                                                                   |
| ------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------------------------------------------------------- |
| <img src="docs/images/choices-desktop.png" width="460" alt="Three dishes to choose from, each with a short reason"> | <img src="docs/images/usual-mobile.png" width="460" alt="The start page, listening to speech, and past orders"> |

## Connect an AI assistant

**1. Get a test token.** This creates a new user with the profile you send:

```bash
curl -s https://twiggy-genie-cij9.onrender.com/api/eval/token -H 'Content-Type: application/json' \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

It returns `{"token": "..."}`, which works for 7 days.

- `diet`: `veg`, `jain`, `eggetarian` or `nonveg`
- `allergens`: any of `dairy`, `egg`, `gluten`, `peanut`, `shellfish`, `soy` and `tree_nut`
- `city`: Bengaluru, Chennai, Delhi, Hyderabad, Mumbai or Pune

**2. Send it as a bearer token** to `/mcp` (Streamable HTTP). For example, with MCP Inspector:

```bash
npx @modelcontextprotocol/inspector --transport http --server-url https://twiggy-genie-cij9.onrender.com/mcp \
  --header "Authorization: Bearer YOUR_TOKEN"
```

[docs/connect.md](docs/connect.md) covers Cursor, Claude Code and Codex, tokens for your own account, and all 8 tools.

## Run it on your computer

With [Docker](https://docs.docker.com/get-started/get-docker/), which also brings a database with the dataset loaded:

```bash
git clone https://github.com/achyu-dev/twiggy-genie.git
cd twiggy-genie
cp .env.example .env   # add your LLM_API_KEY to use Genie
docker compose up --build
```

Open http://localhost:8000. To run it without Docker or change the code, follow [CONTRIBUTING.md](.github/CONTRIBUTING.md).

### Settings

These go in `.env`. Only the first two matter for most people, and [.env.example](.env.example) explains the rest.

| Setting                                          | What it is                                                       | Where to get it                                                           |
| ------------------------------------------------ | ---------------------------------------------------------------- | ------------------------------------------------------------------------- |
| `DATABASE_URL`                                   | PostgreSQL address                                               | Already right for local use. When deployed, from [Neon](https://neon.com) |
| `LLM_API_KEY`                                    | Key for Genie's language model. Everything else works without it | Free from [Google AI Studio](https://aistudio.google.com/apikey)          |
| `LLM_MODEL`, `LLM_BACKUP_MODELS`, `LLM_BASE_URL` | Another model, or another provider with an OpenAI-compatible API | Optional                                                                  |
| `SIMULATOR_SPEED`                                | How many times faster than real life orders move. Default 10     | Optional                                                                  |

## Eval results

All 40 sample requests, from the first message to the placed order, with `gemini-3.5-flash-lite` on 27 December 2026 (version 0.12.0):

| Measure                                               | Result                                      |
| ----------------------------------------------------- | ------------------------------------------- |
| **Task success**                                      | **38 of 40 (95%)**                          |
| Requests the dataset can satisfy                      | 17 of 17                                    |
| Requests it cannot satisfy, where Genie should say so | 15 of 17                                    |
| Vague requests, where Genie should ask                | 6 of 6                                      |
| Constraint violations                                 | 1, a price limit                            |
| Average tool calls per request                        | 5.2                                         |
| Time to answer a message                              | 5.7 s median, 13.5 s at the 95th percentile |
| Average cost per request                              | $0.019                                      |

Both failures were "a dessert under 150", in cities with nothing that fits. Code now handles both cases, but these numbers are from before that change. [evals/README.md](evals/README.md) explains the grading, both failures and what changed, and [results.md](evals/results.md) lists every request.

```bash
uv run python -m evals.run                             # the evals, with the real model
uv run python -m evals.traps http://localhost:8000     # 16 attempts to trick /mcp
uv run pytest                                          # the tests, without a model
```

These need the setup in [CONTRIBUTING.md](.github/CONTRIBUTING.md). All 16 attempts to trick `/mcp` fail, as they should, locally and on the deployed staging service.

## More

- [ARCHITECTURE.md](ARCHITECTURE.md): how it works, the main decisions and the known limits
- [docs/deploy.md](docs/deploy.md): how it is deployed on Render and Neon
- [CONTRIBUTING.md](.github/CONTRIBUTING.md): development setup and checks

The CI and hook setup is adapted from [pesu-dev/auth](https://github.com/pesu-dev/auth) (MIT License).
