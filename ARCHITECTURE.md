# Architecture — Twiggy Genie

Twiggy Genie is split into three layers that all share the same commerce and safety rules:

```text
  React 18 Web App (frontend/) ──REST/SSE──┐
                                           ├──► FastAPI App (app/main.py)
  External MCP Clients ──Streamable HTTP───┘         │
        (/mcp + Bearer token)                        ▼
                                          MCP Tool Layer (app/mcp_server.py)
                                                     │
  LangGraph + Gemini Flash-Lite ─────────────────────┘
        (app/agent.py)                               │
                                                     ▼
                                          Commerce & Guardrails
                                     (app/commerce.py + app/guardrails.py)
                                                     │
                                                     ▼
                                          SQLite / Postgres + Order Sim
                                         (app/models.py + order_simulator.py)
```

## Key Design Decisions

### 1. Why `confirmation_id` lives in backend code
Telling an LLM "always ask before ordering" in a system prompt isn't reliable—a prompt injection in a restaurant description or a model mistake can still trigger `place_order`.

In Twiggy Genie, `place_order` is locked down in [app/commerce.py](file:///c:/Users/DELL/Downloads/AI-Open/app/commerce.py):
- Calling `preview_order` creates an `OrderConfirmation` record with a random ID, a 5-minute expiry, and a SHA-256 `cart_hash` of the exact items and total.
- Changing anything in the cart (`add_to_cart`, `update_cart_quantity`, `clear_cart`) automatically invalidates any pending confirmation.
- `place_order` runs an atomic conditional `UPDATE` so two concurrent requests can never reuse the same `confirmation_id`.
- If the order total is above ₹2,000, `place_order` rejects the first confirmation unless `extra_confirm=True` is passed after a second explicit confirmation.

### 2. Code-level guardrails (`app/guardrails.py`)
- **Diet rules**: `jain` allows only `veg` dishes marked `jain_friendly=True`; `veg` allows `veg`; `eggetarian` allows `veg` and `egg`; `nonveg` allows all.
- **Conservative allergen checks**: Singular/plural allergen names (`peanuts`/`peanut`, `tree_nuts`/`tree_nut`, `eggs`/`egg`) are normalized, and dishes with missing (`None`) or `"unknown"` allergen metadata are blocked whenever the user has allergens set.
- **Untrusted descriptions**: Restaurant and dish descriptions are stripped of common injection directives via `sanitize_untrusted_text()` before they reach any client or model.

### 3. How Genie decides when to ask vs. act
- **Ask**: If the user hasn't given enough to go on (e.g., *"I am hungry"* or *"something nice"*), Genie asks one short clarifying question instead of guessing. If the user gives an unclear confirmation like *"maybe"* or *"looks good"*, Genie asks for an explicit *"yes"*.
- **Act**: Once Genie has constraints (cuisine, spice, budget, or ETA), it searches via MCP tools, adds the best safe match, and calls `preview_order`—then waits for *"yes"* before calling `place_order`.

### 4. An eval failure we caught and fixed
During early eval runs, the query *"Get me something quick under 25 minutes"* failed with zero results. Our budget regex (`under (\d+)`) had matched `"under 25"` as a ₹25 price cap instead of a 25-minute delivery ETA. Adding a negative lookahead `(?!\s*(?:min|mins|minutes)\b)` to `_extract_budget()` in [app/agent.py](file:///c:/Users/DELL/Downloads/AI-Open/app/agent.py) fixed ETA queries cleanly.
