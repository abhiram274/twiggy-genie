# Twiggy Genie

Twiggy Genie is an AI food ordering app built for 6 Indian cities (Bengaluru, Mumbai, Delhi, Hyderabad, Chennai, and Pune). The idea is simple: you should be able to type *"order something spicy under ₹300 that arrives in 30 minutes, no peanuts, I'm vegetarian"* — either in Twiggy's own web chat or from an external AI assistant like Claude, Cursor, or ChatGPT over MCP — and the app should handle it safely every single time.

## Why I built this

Most AI food demos rely only on system prompts to keep users safe. That breaks easily when a restaurant description has a hidden prompt injection or when an AI hallucinates a checkout without asking.

In Twiggy Genie, all the important safety rules live in backend code:
- **Diet and allergens** are checked in Python before anything can enter a cart.
- **Closed restaurants and over-budget items** are blocked at the API/service level.
- **Order placement** requires a short-lived `confirmation_id` from `preview_order` bound to the user and exact cart snapshot. Orders above ₹2,000 require a second explicit confirmation.

## What's inside

1. **Commerce Backend (`app/`)**: FastAPI + SQLAlchemy Async serving 120 restaurants (`R001`–`R120`) and 3,000 dishes (`D0001`–`D3000`) from `twiggy_genie_v1_dataset/`, with user auth, Haversine delivery ETA, and a background order simulator (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`).
2. **MCP Server (`/mcp`)**: Built with the official MCP Python SDK (`MCPServer`, Streamable HTTP). Every request is authenticated per user with a Bearer token and exposes typed tools (`search_restaurants`, `get_menu`, `search_dishes`, `add_to_cart`, `view_cart`, `clear_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`).
3. **Genie Agent (`app/agent.py`)**: A LangGraph agent using Gemini Flash-Lite (`gemini-3.5-flash-lite`) that calls the exact same MCP tools. If no API key is configured, it falls back cleanly to a deterministic NLU state machine.
4. **Web App (`frontend/`)**: A React 18 + Vite storefront with Discover, Restaurants, a 3-column Genie AI chat, Cart & Checkout, Live Order Tracking (SSE + floating widget), Profile guardrails, voice mic (speech in + speech out), Hinglish support, group order links, and weather/time-of-day suggestions.

---

## How to run it locally

### 1. Clone and set up Python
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

### 2. Add your environment variables
Copy `.env.example` to `.env`:
```bash
cp .env.example .env
```
If you want Genie to use Gemini Flash-Lite, add your key in `.env`:
```env
GEMINI_API_KEY=your-gemini-api-key
LLM_PROVIDER=gemini
LLM_MODEL=gemini-3.5-flash-lite
```
*(If you leave `GEMINI_API_KEY` empty, the deterministic fallback still runs all MCP tools.)*

### 3. Build the React frontend (optional)
The built frontend is already committed under `static/dist/`. If you edit files in `frontend/src/`, rebuild it:
```bash
cd frontend
npm install
npm run build
cd ..
```

### 4. Start the server
```bash
uvicorn app.main:app --host 127.0.0.1 --port 8000
```
Open **http://127.0.0.1:8000**. You can start ordering right away as a Guest, or click **Sign In** to create an account / use the Demo User (`demo@twiggy.in` / `demo1234`).

---

## Connecting an MCP client & getting a test token

Automated tests and external MCP clients can spin up an isolated user and get a Bearer token via `POST /api/eval/token`:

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

Use that token in **MCP Inspector**, **Cursor**, or **Claude Desktop**:
- **Transport**: Streamable HTTP
- **URL**: `http://127.0.0.1:8000/mcp`
- **Header**: `Authorization: Bearer <token>`

See [MCP_INTEGRATION.md](file:///c:/Users/DELL/Downloads/AI-Open/MCP_INTEGRATION.md) for full tool schemas and examples.

---

## Tests & Eval Results

Run the pytest suite (43 tests covering auth, isolation, guardrails, MCP Streamable HTTP, and multi-turn agent flows):
```bash
pytest -v
```
Result: **43/43 passed**.

Run the end-to-end eval script across all 40 official intents (`twiggy_genie_v1_dataset/intents.json`):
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
| Avg Cost | \$0.00000 (deterministic fallback) / ~\$0.0001 (Gemini Flash-Lite) |
