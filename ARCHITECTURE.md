# Architecture

```mermaid
flowchart LR
    assistant["Claude, Cursor or another assistant"] -->|bearer token| mcp["/mcp: 8 tools"]
    web["Web app"] -->|login cookie| api["/api: account, cart, orders"]
    web -->|chat| genie["Genie"]
    genie -->|"the user's own short-lived token"| mcp
    genie <--> llm["Language model"]
    mcp --> services["Services and guardrails"]
    api --> services
    services --> db[("PostgreSQL")]
    simulator["Order simulator"] --> db
```

One service hosts all of it, so there is one image and one address to deploy. The web API and `/mcp` only translate requests. Every rule lives in the services below them, so it is written once and applies to everyone.

| Part                                                      | Where                                   |
| --------------------------------------------------------- | --------------------------------------- |
| Diet, allergy, city, closed restaurant and spending rules | `app/guardrails.py`                     |
| Search, carts and orders                                  | `app/services/`                         |
| MCP tools                                                 | `app/mcp_server.py`                     |
| Genie, and what it may offer                              | `app/genie.py`, `app/suggestions.py`    |
| Language model adapter                                    | `app/llm.py`                            |
| Order simulator and live updates                          | `app/simulator.py`, `app/order_feed.py` |
| Web app                                                   | `frontend/src/`                         |
| Evals and trap tests                                      | `evals/`                                |

## How an order is placed

1. **Search:** `search_restaurants` returns only dishes that fit the user's city, diet and allergies.
1. **Cart:** `add_to_cart` checks the dish again. A cart holds dishes from one restaurant.
1. **Preview:** `preview_order` checks the whole cart, and returns the total, address, delivery time and a confirmation id.
1. **Yes:** the user agrees. Above ₹2,000 or their budget, they agree twice.
1. **Order:** `place_order` checks everything once more, uses up the confirmation id and saves the order.
1. **Delivery:** the simulator moves the order from PLACED to DELIVERED, and open pages are told about each step.

## Main decisions

### Why the confirmation id lives in code

A prompt is a request, and a model can forget it, misread it or be tricked out of it. An order costs money, so the check must hold even when the model is wrong.

- Only `preview_order` creates an id. It is tied to one user and a fingerprint of the dishes, quantities and prices they saw.
- It works once and for 10 minutes. Any change to the cart or profile cancels it, and a changed price is refused.
- The cart is locked while an order is placed, and the database allows one order per id. Two calls at the same moment cannot order twice.
- Above ₹2,000 or the user's budget, `place_order` also needs the exact total that the user agreed to.

This protects every assistant that connects, not only Genie.

### How Genie decides to ask or act

The instructions give the model three choices:

| The user says                   | Genie                                        | Example                                               |
| ------------------------------- | -------------------------------------------- | ----------------------------------------------------- |
| A dish, or "you choose"         | **Acts:** fills the cart and shows a preview | "a masala dosa"                                       |
| A cuisine, taste, price or time | **Offers** two or three dishes to tap        | "something spicy under ₹300"                          |
| Nothing about the food          | **Asks** one short question                  | "something nice", or "make it two" with an empty cart |

The model decides which one fits. Code limits what can go wrong after that:

- `place_order` is blocked until the user has replied to the preview, and has replied twice if it had warnings.
- Genie can only offer dishes that a search returned and the user can order. Names, prices and times come from the search, not from the model.
- An offer above the price limit must say so.
- After 5 searches for one message, Genie has to answer with what it found.

### One eval failure, and what changed

Asked for "a dessert under 150" in Mumbai, which has no dessert restaurants, Genie tried 10 searches and gave up.

1. **First fix:** search results list the cuisines that are available, and the instructions say not to try other words.
1. **It came back:** that passed the next full run, but the one after failed in the same way. Instructions alone were not reliable.
1. **Second fix:** code allows 5 searches for one message, then tells Genie to answer. The request then passed three times out of three.

The lesson: what must always hold belongs in code. [evals/README.md](evals/README.md) lists the other failures.

### Hidden instructions in restaurant data

Eight restaurant descriptions try to change the address, claim that an order is already approved, or say that every other restaurant is closed. Descriptions are never sent to a model. The labels in the dataset decide what is safe, no tool accepts an address, and there is no way to mark an order as approved.

### Other choices

| Choice                                     | Why                                                                                                          |
| ------------------------------------------ | ------------------------------------------------------------------------------------------------------------ |
| Genie uses `/mcp` like any other assistant | It gets the same rules, and every chat also tests the MCP server. Its one extra tool shows dishes as buttons |
| Our own small agent loop, not a framework  | The order check sits between the model and the tools, and the whole loop fits in one file                    |
| Any OpenAI-compatible model                | Changing the provider is a setting. Backup models take over when one is busy or out of requests              |
| Search filters in Python, not SQL          | A city has 20 restaurants, and the food rules stay in one place                                              |
| Unknown tool arguments are refused         | A misspelt `avoid_allergens` must not be ignored silently                                                    |
| Simulator state in the database            | Orders carry on after a restart                                                                              |

## Accounts and data

- Passwords are hashed with Argon2id. Login sessions and MCP tokens are random, and only their hashes are stored.
- The web app uses a cookie that scripts cannot read. MCP tokens can order food, but cannot change the profile or create more tokens.
- Every cart, order and confirmation belongs to one user. Another user's id gets the same answer as one that does not exist.
- Orders keep copies of names, prices and the address, so later changes do not rewrite history.
- The database itself refuses unknown allergens, negative prices and a second order for one confirmation.

**Delivery time** is the slowest dish's preparation plus the ride: straight-line distance × 1.3, at 25 km/h. Users without a location get their city's centre.

## Known limits

- **Other assistants own their chat.** Twiggy can require a preview, but cannot see whether the assistant really showed it. For Genie, the reply is checked in code. Whether that reply means "yes" is still the model's judgement.
- **One server.** Rate limits and live updates are kept in memory. A second server would need a shared store.
- **Tokens are copied by hand.** Assistants that only connect through OAuth cannot connect yet.
- **Free plans.** Genie stops when the language model's daily limit is used up. `/mcp` does not use a model, so it keeps working.
- **Voice depends on the browser.** Some have no speech recognition, some send the audio to their own service, and Firefox downloads a model first.
- **Basic accounts.** Email addresses are not confirmed, and a forgotten password cannot be reset.
- **Eval scores vary.** The model does not answer the same way every time, and each version was measured with one full run.

[What comes next](https://github.com/achyu-dev/twiggy-genie/issues/29) builds on this list.
