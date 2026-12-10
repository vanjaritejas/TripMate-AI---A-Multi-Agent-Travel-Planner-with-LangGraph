# TripMate AI

**A multi-agent travel planner built with LangGraph.** Describe a trip in plain words; specialist agents research flights, hotels, weather and costs, build a day-by-day itinerary, and pause for your approval before writing the final plan.

[![Tests](https://github.com/vanjaritejas/TripMate-AI---A-Multi-Agent-Travel-Planner-with-LangGraph/actions/workflows/tests.yml/badge.svg)](https://github.com/vanjaritejas/TripMate-AI---A-Multi-Agent-Travel-Planner-with-LangGraph/actions/workflows/tests.yml) [![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/vanjaritejas/TripMate-AI---A-Multi-Agent-Travel-Planner-with-LangGraph)

**Live demo: [tripmate-ai-wje7.onrender.com](https://tripmate-ai-wje7.onrender.com)**  
_Hosted on Render's free plan: the first visit after a quiet period can take up to a minute to wake the server._

**Project guide:** [work so far, architecture, pipeline, models, limitations and roadmap](docs/PROJECT_GUIDE.md) ([PDF](docs/PROJECT_GUIDE.pdf))

- Web app (FastAPI + a plain HTML/JS front end) with live agent progress
- Input guardrail → supervisor → parallel specialists → budget → itinerary → human review → final plan
- Revisions re-run only the agents your feedback affects
- Every trip is checkpointed (PostgreSQL or SQLite), private to the browser that made it, and shareable as a view-only link
- Multi-city trips ("Rome, Florence and Venice", "3 nights in Tokyo and 2 in Kyoto"): nights split per city, a hotel and weather for each, travel between cities in the budget, city labels on every day and the route on the map; nearby places stay day trips
- Remembers how you usually travel (home city, group size, hotel style, pace, interests) from your approved trips in this browser, fills in only what a new request leaves out, and can be switched off or forgotten
- Approved plans come with a day-by-day map with landmark pins, a weather-based packing list, prices in your home or local currency (live ECB rates), a PDF and a calendar (`.ics`) export
- Weather and flight tools can be served through local MCP servers
- Works with no API keys at all (demo mode), and uses real LLM and search APIs when keys are set

## Architecture

```mermaid
flowchart TD
    U["User request"] --> G{"Input guardrail"}
    G -->|blocked| X["Stop and explain why"]
    G -->|pass| S["Supervisor: extract constraints, pick specialists"]
    S --> F["Flight agent"] & H["Hotel agent"] & W["Weather agent"]
    F --> B["Budget agent"]
    H --> B
    W --> B
    B --> I["Itinerary agent"]
    I --> R{"Human review (interrupt)"}
    R -->|revise| S
    R -->|approve| FR["Final response agent"]
    FR --> P[("PostgreSQL / SQLite checkpoints")]
```

| Agent | What it does | Data source |
| --- | --- | --- |
| Guardrail | Blocks off-topic, unsafe and prompt-injection requests (rules first, then LLM) | — |
| Supervisor | Extracts dates, travellers, budget, style, pace and interests; geocodes places; picks which specialists run (on revisions, only the affected ones) | LLM + rules, Open-Meteo geocoding |
| Flight | Round-trip options (nonstop / 1 stop / 2 stops) with a recommendation | AviationStack schedules; fares are distance-based **estimates** with a Google Flights link |
| Hotel | 3–5 options in the requested style | Tavily search summarised by the LLM, or price-tier estimates with a Booking.com link |
| Weather | Daily forecast, or the same dates last year when the trip is beyond 16 days; rain/heat/cold alerts | Open-Meteo (no key) |
| Budget | Cost breakdown, total vs your budget, savings suggestions | Deterministic cost model + LLM tip |
| Itinerary | Day-by-day plan, indoor sights on rainy days, paced to your preference | LLM + Tavily + Wikipedia geosearch |
| Review | Pauses with LangGraph `interrupt()` until you approve or request changes (max 5 revisions) | You |
| Final | Writes the approved plan in Markdown | LLM, or a template |

`TravelState` (see `tripmate/state.py`) holds the query, constraints, places, each agent's results, feedback, revision count, LLM call count, and a trace of every step.

### Modes

| Keys set | Behaviour |
| --- | --- |
| none | **Demo mode.** Rule-based parsing and planning; live weather (Open-Meteo) and sights (Wikipedia); flight and hotel prices are estimates |
| `GROQ_API_KEY` (or `ANTHROPIC_API_KEY`) | LLM guardrail, constraint extraction, revision routing, itinerary and final write-up |
| `TAVILY_API_KEY` | Real hotel names and attraction research |
| `AVIATIONSTACK_API_KEY` | Real airlines and flight numbers on the route (free plan has no fares) |
| `USE_MCP=1` | Weather and flight tools are called through the local MCP servers in `tripmate/mcp_servers/` |
| `DATABASE_URL` | PostgreSQL instead of the local SQLite file |

## Run locally

Requires Python 3.11+.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # optional: add API keys
uvicorn server.app:app --reload --port 8000
```

Open http://localhost:8000.

With conda instead:

```bash
conda create -n travel python=3.11 -y
conda activate travel
pip install -r requirements.txt
```

Command-line run (plan, one revision, approve):

```bash
python -m scripts.cli "5 days in Lisbon from Boston in March for 2 people, \$3000" "make it cheaper"
```

Run the MCP servers on their own (for MCP Inspector or another client):

```bash
python -m tripmate.mcp_servers.weather_server
python -m tripmate.mcp_servers.flights_server
```

Tests (no network or keys needed):

```bash
pytest -q
```

## Deploy

**Render (recommended):** click the *Deploy to Render* button above, or in Render choose *New + → Blueprint* and select the repo. `render.yaml` creates the web service and a PostgreSQL database and wires `DATABASE_URL`. Add `GROQ_API_KEY`, `TAVILY_API_KEY` and `AVIATIONSTACK_API_KEY` when prompted.

**Any Docker host** (Railway, Fly.io, Cloud Run):

```bash
docker build -t tripmate-ai .
docker run -p 8000:8000 --env-file .env tripmate-ai
```

The public API has a simple per-IP limit (30 planning runs per hour) to protect your API keys.

## API

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/trips` `{query}` | Start a trip; streams NDJSON events (`start`, `node`, `done`, `error`) |
| `POST` | `/api/trips/{id}/review` `{action: approve\|revise, feedback}` | Resume from review; streams events |
| `GET` | `/api/trips` | This browser's saved trips (`X-TripMate-Owner` header) |
| `GET` | `/api/trips/{id}` | Current state and pending review |
| `GET` | `/api/trips/{id}/pdf` | Plan as a PDF |
| `GET` | `/api/trips/{id}/ics` | Plan as a calendar file |
| `DELETE` | `/api/trips/{id}` | Delete a trip and its checkpoints |
| `GET` | `/api/health` | Active LLM, tools, MCP and database |

## Evaluation

`evals/cases.json` holds 26 sample requests (plans, guardrails, missing info, budget limits and 8 revisions), each with expected results. Every plan is also checked for quality: day count, no empty slots, consecutive dates, map pins, a budget that adds up, flights only with a departure city, packing list and currency info. Live runs add named places, weather-free titles and speed.

```bash
python -m evals.run                        # offline: real graph, no model or network (runs in CI)
python -m evals.run --live --limit 8       # the deployed site's real model (30 runs/hour)
python -m evals.run --live --judge         # plus an LLM judge score (needs a model key locally)
```

Each run prints a scorecard (pass rate by group, failures, average time per agent) and saves it to `evals/results/`.

## Project layout

```
tripmate/
  state.py         TravelState and schemas
  graph.py         LangGraph workflow
  agents.py        All agent nodes
  parsing.py       Rule-based parsing and guardrail rules
  llm.py           Groq / Claude access with graceful fallback
  toolbox.py       Direct or MCP tool calls
  persistence.py   Checkpointer + trips table (Postgres or SQLite)
  mapping.py       Day-by-day map pins
  packing.py       Rule-based packing list
  ics.py           Calendar export
  pdf.py           Trip PDF
  tools/           geo, weather, flights, hotels, search, photos, landmarks, fx
  mcp_servers/     weather_server.py, flights_server.py (FastMCP)
server/app.py      FastAPI app and streaming API
web/               index.html, styles.css, app.js
tests/             offline tests, run by GitHub Actions on every pull request
evals/             evaluation cases, runner, checks and optional LLM judge
```

## Limitations and next steps

- Flight and hotel prices are estimates. Live fares need a pricing API such as Duffel or Amadeus.
- Booking is not implemented. The planned next phase is Duffel test-mode booking behind the existing approval gate, with re-pricing before checkout and booking attempts recorded before provider calls.
- Ground transport between cities is not covered yet.
- Exchange rates cover about 30 currencies; others stay in USD.

## License

MIT. See [LICENSE](LICENSE).
