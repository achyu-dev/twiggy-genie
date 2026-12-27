# Connect an AI assistant to Twiggy

Twiggy's MCP server is at `/mcp` (Streamable HTTP). Every request needs a bearer token that belongs to one user.

The examples use a service on your own computer, started with `uv run uvicorn app.main:app`. For the live one, use
`https://twiggy-genie-cij9.onrender.com` instead of `http://localhost:8000`.

## 1. Get a token

For a quick try, create a test user with any profile:

```bash
curl -s http://localhost:8000/api/eval/token -H 'Content-Type: application/json' \
  -d '{"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 500}'
```

For your own account, log in at <http://localhost:8000/docs> and run `POST /api/tokens`.
The token is shown once. Treat it like a password: it can place orders as you.

## 2. Connect

### MCP Inspector

```bash
npx @modelcontextprotocol/inspector --transport http --server-url http://localhost:8000/mcp \
  --header "Authorization: Bearer YOUR_TOKEN"
```

It opens in your browser and needs Node 22 or newer. Connect to the server, then open **Tools**.

### Cursor

Add this to `~/.cursor/mcp.json`. Do not commit a file that contains a token.

```json
{
  "mcpServers": {
    "twiggy": {
      "url": "http://localhost:8000/mcp",
      "headers": { "Authorization": "Bearer YOUR_TOKEN" }
    }
  }
}
```

### Claude Code

```bash
claude mcp add --transport http twiggy http://localhost:8000/mcp --header "Authorization: Bearer YOUR_TOKEN"
```

### Codex

This repo's `.codex/config.toml` already points Codex at Twiggy. It reads your token from `TWIGGY_TOKEN`, which must be
set in the terminal that starts Codex:

```bash
export TWIGGY_TOKEN=YOUR_TOKEN
codex --no-daemon
```

Without `--no-daemon`, Codex may use a background service that started earlier and cannot see the token. `/mcp` then
shows `twiggy: failed`. Codex also has to trust this folder, and asks the first time.

## 3. Order something

Try: _"Find me something spicy under ₹300, no peanuts, and order two."_

| Tool                 | What it does                                             |
| -------------------- | -------------------------------------------------------- |
| `search_restaurants` | Finds restaurants with dishes that are safe for the user |
| `get_menu`           | Shows a menu, marking what the user cannot have and why  |
| `add_to_cart`        | Sets how many of a dish are in the cart (0 removes it)   |
| `view_cart`          | Shows the cart, total and delivery time                  |
| `preview_order`      | Shows the final order and returns a confirmation id      |
| `place_order`        | Places the previewed order                               |
| `track_order`        | Shows an order's status, by default the latest           |
| `cancel_order`       | Cancels an order that is not being prepared yet          |

## What Twiggy guarantees, and what it cannot

- No order without a confirmation id from `preview_order`. It lasts 10 minutes, works once and only for that exact cart.
- Diet, allergens and city are checked by the server on every step, whatever the assistant says.
- Above ₹2,000 or the user's budget, `place_order` also needs the exact total the user agreed to.
- One user can make 300 requests a minute. After that, tools answer `TOO_MANY_REQUESTS` with how long to wait.
- Twiggy cannot see your chat, so it relies on the assistant to show you the preview and wait for your yes. Keep your
  assistant's own approval prompt switched on for `place_order`.
