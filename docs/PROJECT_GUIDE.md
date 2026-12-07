# TripMate AI — Project Guide

Work so far, architecture, pipeline, limitations and the roadmap

**Live app:** https://tripmate-ai-wje7.onrender.com
**Code:** https://github.com/vanjaritejas/TripMate-AI---A-Multi-Agent-Travel-Planner-with-LangGraph
**State of this guide:** December 2026, `main` branch (65 automated tests passing, 18 pull requests merged)

---

## 1. What TripMate does

You describe a trip in plain words, or fill in the search form. A team of AI agents then works through it:

1. **Checks the request** is a genuine, safe travel request.
2. **Reads the details:** origin, destination, dates, travellers, budget, hotel style, pace and interests. If the budget can't cover even the cheapest version of the trip, it **stops here** and offers cheaper options you can start with one click.
3. **Researches in parallel:** flights, hotels and weather.
4. **Adds up costs** against your budget and says how far over it is, with fixes or other options.
5. **Writes a day-by-day itinerary.**
6. **Pauses for your review.** You approve it, or ask for changes and only the affected agents run again.
7. **Writes the final plan**, which you can download as a PDF.

Every trip is saved and can be reopened later.

---

## 2. Work so far

The app was built in 18 pull requests, each one tested on the live site before the next one started.

| Stage | Pull requests | What was added |
| --- | --- | --- |
| **1. Foundation** | #1–#4 | Multi-agent LangGraph planner (guardrail, supervisor, parallel flight/hotel/weather agents, budget, itinerary, human review, final plan), FastAPI streaming server, web page, PostgreSQL checkpoints, MCP servers, Docker + Render Blueprint deploy, README with live link |
| **2. Making the model reliable** | #5–#7 | Groq calls fall back step by step (structured output → JSON mode → backup model → rules); the model decides borderline off-topic requests; the app asks Groq which models the key can use (fixed `model_not_found`) |
| **3. Plan accuracy** | #8–#9 | Children counted as travellers; the final plan can't invent flights or prices; multi-place trips ("Vegas and Arizona" → base city + day trip); city nicknames ("vegas"); a hotel you name is looked up and listed first |
| **4. Design** | #10–#15 | Cleaner high-contrast design and a clean PDF; travel-site style home page with AI search bar and trip search card; light mode by default with a dark toggle; photo destination cards with Wikimedia credits; red Fredoka "tripmate" logo in a glossy blue header |
| **5. Docs** | #16 | This guide, in Markdown and PDF |
| **6. Budget guard** | #17 | Trending cards start a plan in one click; stop early when the budget is far too low, with cheaper alternatives; tiered advice when a plan goes over budget |
| **7. Speed** | #18 | A new plan went from about 22 s to 8 s; a budget-only change from about 35 s to under 1 s |

### Problems solved along the way

| Problem | Fix |
| --- | --- |
| Groq returned `model_not_found` for the configured models | Discover usable models from Groq's `/models` list and rank them |
| Genuine trips blocked as "off topic" by keyword rules | Rules only block clear cases; the model decides borderline ones |
| Final plan invented flights when no origin was given | Compact, fact-only payload and a stricter prompt |
| "vegas" found Vegas, Peru | Alias table for common city nicknames |
| Old cached page broke buttons after a deploy | `no-cache` headers on the web page and defensive JavaScript |
| Wikipedia rate limits (HTTP 429) for photos | Fixed photos for the home-page cards; in-memory caching elsewhere |
| PDF showed empty boxes for stars and arrows | Replace characters the PDF font can't draw |
| Slow plans and slow budget changes | Fewer model calls, parallel lookups, and a fast path that re-runs only the budget agent |

---

## 3. Pipeline

```mermaid
flowchart TD
    U["Your request (text or search form)"] --> G{"Guardrail"}
    G -->|blocked| X["Stop and explain why"]
    G -->|passes| S["Supervisor"]
    S -->|missing destination| Q["Ask for more info"]
    S -->|budget far too low| A["Stop with cheaper options"]
    S -->|budget-only change| B
    S --> F["Flight agent"] & H["Hotel agent"] & W["Weather agent"]
    F --> B["Budget agent"]
    H --> B
    W --> B
    B --> I["Itinerary agent"]
    I --> R{"Your review (pause)"}
    R -->|request changes| S
    R -->|approve| FR["Final response agent"]
    FR --> P[("PostgreSQL: checkpoints + saved trips")]
```

### What each step does

| Step | Job | Uses an LLM? | Data sources |
| --- | --- | --- | --- |
| **Guardrail** | Blocks prompt injection, unsafe and off-topic requests. Rules run first; the model decides borderline "is this travel?" cases. | Yes (structured) | — |
| **Supervisor** | Extracts trip details, finds the destination on a map, splits multi-place trips ("Vegas and Arizona" → base + day trip), and checks the budget can cover the cheapest version of the trip (if not, it stops with alternatives). Chooses which agents run; on a revision it re-runs only the agents your feedback affects, and a budget-only change goes straight to the budget agent. | Yes (structured) for new requests; rules for revisions | Open-Meteo geocoding, built-in cost model |
| **Flight agent** | Three round-trip options (nonstop, 1 stop, 2 stops) with a recommendation. | No | AviationStack (real airlines and flight numbers) + distance-based fare estimate |
| **Hotel agent** | 3–5 hotels in your style; a hotel you name is looked up and listed first. | Yes (summarises search results) | Tavily web search |
| **Weather agent** | Daily weather with rain, heat and cold alerts. | No | Open-Meteo forecast or historical data |
| **Budget agent** | Cost breakdown and total vs your budget. Within or up to 10% over: small tweaks. 10–40% over: suggested changes. More than 40% over: other options (budget hotels, skip flights, fewer nights, a realistic budget), each startable in one click. | No | Built-in cost model |
| **Itinerary agent** | Day-by-day plan, light first/last days, indoor sights on rainy days, pace respected. Fetches Wikipedia and Tavily at the same time. | Yes (structured) | Tavily + Wikipedia nearby sights |
| **Review** | Pauses the workflow (LangGraph `interrupt`) until you approve or request changes. Up to 5 revisions. | No | You |
| **Final response** | Writes the approved plan with "Before you go" tips. | Yes (text) | All of the above |

The flight, hotel and weather agents run **at the same time**. On the live site a new plan takes about **8 seconds** to reach the review step, and a budget-only change takes **under 1 second**. Rule-based mode (no model) takes about 2–5 seconds.

### Shared state (`TravelState`)

All agents read and write one shared record. Key fields:

| Field | Holds |
| --- | --- |
| `user_query` | Your original request |
| `guardrail` | Allowed or blocked, and why |
| `constraints` | Dates, nights, travellers, budget, currency, hotel style, pace, interests, named hotel, extra places |
| `assumptions` | Defaults the supervisor filled in (for example dates) |
| `budget_options` | Cheaper alternatives when the budget is too low or far exceeded |
| `origin_place`, `destination_place` | Map coordinates, country, airport code |
| `selected_agents` | Which agents the supervisor chose this round |
| `flight_results`, `hotel_results`, `weather`, `budget`, `itinerary` | Each agent's output |
| `feedback`, `revision_count`, `approved` | Your review history |
| `final_response` | The approved plan (Markdown) |
| `llm_calls`, `trace` | How many model calls were made, and a log of every step with timings |

---

## 4. Models

### Language model

| Setting | Value |
| --- | --- |
| Provider | **Groq** (default when `GROQ_API_KEY` is set). Anthropic Claude is also supported via `ANTHROPIC_API_KEY`. |
| Model on the live site | **`openai/gpt-oss-120b`**, chosen automatically |
| Backup model | **`openai/gpt-oss-20b`** (lighter, used if the main model fails) |
| How the model is chosen | On start-up the app asks Groq which models your key can use. It keeps `GROQ_MODEL` if available; otherwise it picks the best in this order: gpt-oss-120b, llama-4-maverick, kimi-k2, llama-3.3-70b, qwen3-32b, llama-4-scout, gpt-oss-20b. |
| Temperature | 0.3 (fairly consistent answers) |
| Max output | 2,048 tokens per call |
| Timeout / retries | 60 seconds, 3 retries |
| Calls per trip | About 5–6: guardrail, supervisor, hotels, itinerary, final; one more for destination ideas when the budget is far too low. Revisions are read by rules, and a budget-only change makes no model calls. |

### How each call is protected

Every model call falls back step by step, so the app never breaks because of the model:

1. **Structured output** (tool calling) on the main model.
2. If that fails: **JSON mode** on the main model, checked against the expected schema.
3. If that fails: the same on the **backup model**.
4. If everything fails, or no key is set: **rule-based logic** (regex parsing, templates, cost model).

### Other data sources

| Source | Used for | Key needed? |
| --- | --- | --- |
| **Open-Meteo** | City search, geocoding, weather forecast and history | No |
| **Wikipedia** | Nearby sights; destination photos (free licences only, with credits) | No |
| **Tavily** | Real hotel names and "things to do" research | Yes (`TAVILY_API_KEY`) |
| **AviationStack** | Real airlines and flight numbers on a route (no fares) | Yes, optional (set on the live site) |

---

## 5. Where it works best

TripMate gives its best plans when:

- **The destination is a well-known city** with good Wikipedia coverage (Paris, Tokyo, Lisbon, Rome, New York, Bali, Las Vegas…). It finds more real sights and better photos there.
- **The cities have airport codes in its list** (102 major cities), so flight cards show codes like `BOS → LIS`.
- **You give the key details:** where from, where to, dates, number of travellers and a budget. The search form fills all of these for you.
- **The trip is within the next 16 days** if you want a **real weather forecast**. Later trips get the same dates last year as a guide.
- **The trip has one base city** with optional day trips. Multi-city tours are only partly handled (see limitations).
- **The trip is 1–21 nights** for **1–12 travellers**.
- **The request is in English.**
- **A Groq key is set.** Without it the app still works, but plans are template-like.

Example requests that work very well:

- "5 days in Lisbon from Boston in March for 2 people, $3000, food and museums"
- "Long weekend in Paris from London with my partner, luxury hotel, art and food"
- "3 nights in Las Vegas, hotel at the Trump International Hotel, and a day trip to Arizona"

---

## 6. Limitations

### Prices and booking

- **Flight fares are estimates** based on distance, not live prices. Each card links to Google Flights to check real fares.
- **Hotel prices are estimates.** Hotel names are real when Tavily is on, but the nightly price is the model's estimate from search results. Links go to the article that mentioned the hotel or to a Booking.com search.
- **Daily costs** (food, activities, transport) come from a built-in table covering **48 countries**. Other countries use an average.
- **Currency conversion uses fixed rates** for 10 currencies (USD, EUR, GBP, INR, JPY, CAD, AUD, CHF, SGD, AED).
- **No booking.** TripMate plans; it does not book or take payment.

### Understanding requests

- **Rule-based mode** (no model, or every model call failing) only understands common phrasings. Unusual wording, nicknames ("city of lights") or other languages need the model.
- **Multi-city trips:** the first place found becomes the base and the others become day trips. It does not plan hotel changes between cities.
- **Airport codes** come from a fixed list of 102 cities. Other cities get flight estimates without codes, and AviationStack can't search them.
- **Ground transport** between cities (trains, buses, car hire) isn't planned.

### Data quality

- **Weather:** a real forecast only for the next 16 days; beyond that, last year's weather on the same dates.
- **Sights** come from Wikipedia within about 10 km of the city centre, so far-away highlights may be missed unless the model knows them.
- **The model can still make mistakes.** It is told not to invent flights, prices or links, and it labels estimates, but you should check details before booking.
- **Photos** depend on Wikipedia. If none is found, or Wikipedia rate-limits the server, the page shows no photo.

### Running on the free plan

- **Sleeps when idle.** Render's free plan stops the server after about 15 minutes without visitors; the next visit takes up to a minute.
- **Free database expires** about 30 days after it was created. Upgrade it or create a new one, or saved trips are lost.
- **Groq free-tier limits** on requests and tokens per minute. Many trips at once can slow down or fall back to rule-based output.
- **Rate limit:** each visitor (IP address) can run 30 plans per hour, to protect the API keys.
- **No user accounts.** Saved trips are shared by everyone who uses the site, and anyone can open or delete them. Don't enter private information.
- **One server process.** Caches (photos, model list) live in memory and reset when the server restarts.

### MCP (Model Context Protocol)

- The weather and flight tools can run through **local MCP servers** (`USE_MCP=1`), but this is **off** on the live site. Web search uses the Tavily API directly, not Tavily's MCP server.

---

## 7. Code structure

```
tripmate-ai/
├── tripmate/                 The planner (Python package)
│   ├── state.py              TravelState and data schemas (Pydantic)
│   ├── graph.py              The LangGraph workflow: nodes, parallel fan-out, review loop
│   ├── agents.py             All agents: guardrail, supervisor, flight, hotel, weather,
│   │                         budget, itinerary, review, final response
│   ├── parsing.py            Rule-based request parsing and guardrail rules
│   ├── budgeting.py          Cost estimates, budget precheck, over-budget tiers, alternatives
│   ├── llm.py                Groq / Claude access, model discovery and fallbacks
│   ├── toolbox.py            Runs tools directly or through MCP servers
│   ├── persistence.py        PostgreSQL or SQLite: checkpoints + saved-trips table
│   ├── pdf.py                Builds the trip PDF (reportlab)
│   ├── config.py             Settings from environment variables / .env
│   ├── tools/
│   │   ├── geo.py            Geocoding, city search, airport codes, cost table
│   │   ├── weather.py        Open-Meteo forecast and history, alerts
│   │   ├── flights.py        AviationStack lookups and fare estimates
│   │   ├── hotels.py         Tavily hotel search, named-hotel lookup
│   │   ├── search.py         Tavily search and Wikipedia nearby sights
│   │   ├── photos.py         Free-licence Wikipedia photos with credits
│   │   └── http.py           Shared HTTP helper
│   └── mcp_servers/
│       ├── weather_server.py Local weather MCP server (FastMCP)
│       └── flights_server.py Local flights MCP server (FastMCP)
├── server/app.py             FastAPI app: streaming API, PDF, photos, city search, web page
├── web/                      Front end: index.html, styles.css, app.js (no build step)
├── tests/                    65 tests: parsing, guardrail, workflow, LLM fallbacks, budget, PDF, photos
├── scripts/cli.py            Run a trip from the command line
├── scripts/build_guide_pdf.py  Builds this guide's PDF
├── Dockerfile, render.yaml   Deployment (Render Blueprint: web service + PostgreSQL)
└── requirements.txt          Pinned Python dependencies
```

### Main technologies

| Layer | Technology |
| --- | --- |
| Workflow and agents | **LangGraph** 1.2 (state graph, parallel nodes, `interrupt` for human review, checkpoints) |
| LLM access | **LangChain** (`langchain-groq`, `langchain-anthropic`) |
| Data validation | **Pydantic** 2 |
| API server | **FastAPI** + Uvicorn, streaming NDJSON (live progress) |
| Storage | **PostgreSQL** (live) or SQLite (local), via LangGraph checkpointers |
| Tool protocol | **MCP** (FastMCP servers, `langchain-mcp-adapters` client) |
| PDF | **reportlab** |
| Front end | Plain HTML, CSS and JavaScript; Inter and Fredoka fonts |
| Hosting | **Render** (Docker), free plan |

### API endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| `POST` | `/api/trips` | Start a trip; streams progress events |
| `POST` | `/api/trips/{id}/review` | Approve or request changes; streams progress events |
| `GET` | `/api/trips` | List saved trips |
| `GET` | `/api/trips/{id}` | Current state of one trip |
| `GET` | `/api/trips/{id}/pdf` | Download the plan as a PDF |
| `DELETE` | `/api/trips/{id}` | Delete a trip and its history |
| `GET` | `/api/places?q=` | City suggestions for the search form |
| `GET` | `/api/photo?name=` | Destination photo with credit |
| `GET` | `/api/health` | Which model, tools and database are active |

### Configuration (environment variables)

| Variable | Purpose |
| --- | --- |
| `GROQ_API_KEY` | Turns on the Groq model |
| `GROQ_MODEL`, `GROQ_FALLBACK_MODEL` | Preferred models (auto-replaced if unavailable) |
| `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL` | Use Claude instead of Groq |
| `TAVILY_API_KEY` | Real hotels and web research |
| `AVIATIONSTACK_API_KEY` | Real airlines and flight numbers |
| `DATABASE_URL` | PostgreSQL connection (SQLite file if empty) |
| `USE_MCP` | Run weather and flight tools through MCP servers |
| `MAX_REVISIONS` | Review rounds allowed (default 5) |

---

## 8. Roadmap: next phases

Each phase is one or two pull requests, tested on the live site before the next starts.

| Phase | Goal | New keys or cost? |
| --- | --- | --- |
| **1. Make it solid** | Fix known issues, add automated checks, keep each visitor's trips private | No |
| **2. Richer plans** | Map, calendar export, share links, packing list, local currency | No |
| **3. Smarter agents** | Edit a plan by chat, measure plan quality, remember preferences | Optional (tracing service) |
| **4. Real prices** | Live flight and hotel prices instead of estimates | Yes (booking API, test mode) |
| **5. Full product** | Sign-in, private trips, always-on hosting | Yes (paid hosting) |

### Phase 1 — Make it solid

- **Fix the PDF summary:** take it only from the opening of the write-up (today it can pick a hotel sentence).
- **GitHub Actions CI:** run all tests on every pull request, with a "tests passing" badge in the README.
- **"My trips" per browser:** an anonymous ID per browser, so visitors no longer see or delete each other's trips (no login needed).
- **Wake-up screen:** a friendly "waking up…" message while the free server starts after sleeping.

### Phase 2 — Richer plans

- **Day-by-day map** with pins for each day's sights (OpenStreetMap + Leaflet, free).
- **Calendar export** (`.ics`) and a **read-only share link** for a trip.
- **Packing list** from the forecast and planned activities.
- **Prices in your own currency** throughout the plan.

### Phase 3 — Smarter agents

- **Chat edits:** "swap day 2 and 3", "add a beach day" change only that part of the plan.
- **Evaluation suite:** 30–50 sample requests with expected results, scored automatically (rules plus an LLM judge) on every change, with tracing of each agent step.
- **Preference memory:** remember pace, budget style and interests between trips.
- **True multi-city trips** with hotel changes and transport between cities.

### Phase 4 — Real prices

- Connect a flight and hotel API in test mode (for example Duffel) behind the existing review step, re-checking prices before showing them, with caching to stay inside free limits.

### Phase 5 — Full product

- **User accounts** (for example Google sign-in) with private saved trips.
- **Paid hosting and database** so the site never sleeps and trips never expire.
- **Booking** behind an extra approval step.
