# Twiggy Genie

Twiggy Genie is an AI food ordering app for 6 Indian cities (Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, and Pune). You can type things like *"order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian"* in the web chat or from an MCP client like Claude or Cursor, and get safe results every time.

## Why I built this

Relying only on an LLM prompt to enforce food allergies or budgets is risky. A prompt injection in a restaurant description or a bad model guess can still slip through.

So here, the safety rules live in Python code:
- Diet (`veg`, `jain`, `eggetarian`, `nonveg`) and allergens are checked before anything enters a cart.
- Closed restaurants and over-budget items are blocked at the API level.
- Placing an order requires a short-lived `confirmation_id` from `preview_order` tied to your user and cart. Orders over ₹2,000 ask for a second confirmation.

## What's inside

- **Backend (`app/`)**: FastAPI + SQLAlchemy Async serving 120 restaurants (`R001`–`R120`) and 3,000 dishes (`D0001`–`D3000`), with auth, distance-based ETA, and a live order status simulator.
- **MCP Server (`/mcp`)**: Streamable HTTP server built with the official MCP Python SDK. Uses per-user Bearer tokens and exposes `search_restaurants`, `get_menu`, `search_dishes`, `add_to_cart`, `view_cart`, `clear_cart`, `preview_order`, `place_order`, `track_order`, and `cancel_order`.
- **Genie Agent (`app/agent.py`)**: A LangGraph + Gemini Flash-Lite agent that calls the same MCP tools (with a deterministic fallback if no API key is set).
- **Web App (`frontend/`)**: React + Vite UI with Discover, Restaurant menus, 3-column Genie chat, Cart & Checkout, live SSE order tracking, voice ordering, Hinglish support, and shareable group order links.
- **Database**: Uses **Neon Serverless Postgres** in production (recommended via Vercel Storage) and SQLite (`twiggy.db`) for local development.

---

## How to run locally

### 1. Clone and install Python dependencies
```bash
git clone https://github.com/abhiram274/twiggy-genie.git
cd twiggy-genie

python -m venv .venv
# Windows PowerShell:
.\.venv\Scripts\Activate.ps1
# macOS / Linux:
# source .venv/bin/activate

pip install -r requirements.txt
```

### 2. Set up `.env`
```bash
cp .env.example .env
```
Add your Gemini key if you want LLM tool calling (otherwise the fallback handles it):
```env
GEMINI_API_KEY=your-gemini-api-key
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.5-flash-lite
```

### 3. Run the app
```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Open **http://127.0.0.1:8000**. You can browse and order right away as a Guest, or click **Sign In** to create an account or use the Demo User (`demo@twiggy.in` / `demo1234`).

*(If you edit anything in `frontend/src/`, run `cd frontend && npm install && npm run build` to rebuild.)*

---

## Using the MCP server & test tokens

Create a fresh test user and get a Bearer token:
```bash
curl -X POST http://127.0.0.1:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{
    "diet": "veg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "budget": 500
  }'
```

Connect **MCP Inspector**, **Cursor**, or **Claude Desktop**:
- **Transport**: Streamable HTTP
- **URL**: `http://127.0.0.1:8000/mcp`
- **Header**: `Authorization: Bearer <token>`

More details and tool schemas are in [docs/MCP_INTEGRATION.md](docs/MCP_INTEGRATION.md).

---

## Tests & Eval Results

Run the test suite (44 tests):
```bash
pytest -v
```
Result: **44/44 passed**.

Run the end-to-end eval script on all 40 official intents (`twiggy_genie_v1_dataset/intents.json`):
```bash
python evals/run_evals.py
```

| Metric | Result |
| --- | --- |
| Sample Intents Run | **40 / 40** |
| Task Success Rate | **100.0%** |
| Constraint Violations | **0** |
| Avg Tool Calls / Intent | **3.08** |
| Avg Latency | **176.6 ms** |
| Avg Cost | \$0.00000 (fallback) / ~\$0.0001 (Gemini Flash-Lite) |
