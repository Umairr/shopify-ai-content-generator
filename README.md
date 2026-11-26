# AI Product Content Generator for Shopify

**Generate SEO product copy with an LLM, check it automatically, review it side by side, and bulk-publish it to Shopify safely.**

Merchants with hundreds of products rarely have good descriptions, SEO titles or alt text for all of them. Content Studio pulls the catalogue from the Shopify Admin GraphQL API, writes a draft for every product (from the product data and its image), runs deterministic quality checks, and puts each draft next to the current copy for a human to edit and approve. Only approved drafts are published, publishing is idempotent, and every publish can be rolled back.

![Python](https://img.shields.io/badge/python-3.12-blue)
![FastAPI](https://img.shields.io/badge/FastAPI-API-009688)
![React](https://img.shields.io/badge/React-dashboard-61dafb)
![Shopify](https://img.shields.io/badge/Shopify-GraphQL%20Admin%20API-95bf47)
![Tests](https://img.shields.io/badge/tests-41%20passing-16a34a)
![License](https://img.shields.io/badge/license-MIT-green)

![Review screen: current copy vs AI draft, with live character counters and a search preview](docs/screenshots/published.png)

---

## Why it's built this way

This is a **workflow, not an autonomous agent.** The steps are known (fetch → write → check → review → publish), so the LLM only does the one thing it's good at, writing copy, and code controls everything else. That keeps it predictable, cheap and easy to test.

| Risk | How it's handled |
| --- | --- |
| The model invents facts ("100% waterproof") | The prompt forbids facts not in the product data, and a check flags risky claims that aren't in the source data |
| Bad output reaches the live store | Nothing is published without human approval. Drafts with errors can't be approved |
| Broken format | Structured output (a Pydantic schema), plus checks on length, HTML tags, placeholders and banned words |
| Publishing twice, or a retry duplicating work | Publishing is idempotent: a content hash of the last published draft is stored and unchanged drafts are skipped |
| A publish goes wrong | The original copy is saved before the first publish, and **Roll back** restores it |
| Rate limits on 1,000+ products | Generation runs at most N calls at once with retries and exponential backoff; Shopify `THROTTLED` / 429 responses are retried |

## Features

- **Shopify sync** through the Admin GraphQL API (`products` query with cursor pagination).
- **AI writer** using the OpenAI Responses API with structured output. The product image is sent to the vision model when there is one.
- **Brand voice**: brand name, tone, audience, language, banned words and extra rules, used in every prompt.
- **Deterministic quality checks**: SEO title 30-60 chars, meta description 70-160, description length, allowed HTML tags only, placeholders, banned words, unverified claims, keyword in SEO title. Errors block approval; warnings don't.
- **Review dashboard**: current copy vs draft side by side, editable fields with live counters, HTML preview, Google-style search preview.
- **Bulk actions**: generate, approve and publish many products at once, with per-product results.
- **Safe publishing**: `productUpdate` mutation, idempotent, per-product error reporting, one-click rollback.
- **Demo mode**: with no keys it uses a sample catalogue and a template writer, so it runs anywhere for a demo. The UI always shows which mode it's in.

## Screenshots

| Quality checks catch problems before approval | Brand voice used in every prompt |
| --- | --- |
| ![Errors and warnings on a draft](docs/screenshots/quality-checks.png) | ![Brand voice settings](docs/screenshots/brand-voice.png) |

## Architecture

```mermaid
flowchart LR
    S[(Shopify<br/>Admin GraphQL)] -->|products query| SY[Sync]
    SY --> DB[(SQLite<br/>products · drafts · brand voice)]
    DB --> G[Batch generate<br/>semaphore + retries]
    G -->|structured output + image| LLM[OpenAI]
    G --> Q[Quality checks<br/>deterministic]
    Q --> R[Review dashboard<br/>edit · approve · reject]
    R -->|approved only| P[Publish<br/>idempotent]
    P -->|productUpdate| S
    P -. original kept .-> RB[Rollback]
    RB -->|productUpdate| S
```

| File | Responsibility |
| --- | --- |
| `backend/app/shopify.py` | `ShopifyStore` (GraphQL client: pagination, throttling retries, `productUpdate`) and `DemoStore` |
| `backend/app/writer.py` | `OpenAIWriter` (structured output + vision), `DemoWriter`, and `generate_many()` (concurrency limit, retries, backoff) |
| `backend/app/quality.py` | The deterministic checks |
| `backend/app/service.py` | The workflow: sync, generate, edit, approve, reject, publish, rollback |
| `backend/app/db.py` | SQLite storage |
| `backend/app/main.py` | FastAPI routes; serves the built dashboard |
| `frontend/src/App.jsx` | The React review dashboard |

## Quick start

**Mac:** double-click `start-mac.command`, then open http://localhost:8000.

**Any OS:**

```bash
cp .env.example .env          # optional: add OpenAI and Shopify keys
cd frontend && npm install && npm run build && cd ..
cd backend && uv sync && uv run uvicorn app.main:app --port 8000
```

**Docker:**

```bash
docker compose up --build     # http://localhost:8000
```

For frontend development, run `npm run dev` in `frontend/` (port 5173, proxies `/api` to 8000).

### Connecting a real store

1. In Shopify admin: **Settings → Apps and sales channels → Develop apps → Create an app**.
2. Give it the `read_products` and `write_products` Admin API scopes and install it.
3. Put the domain (`your-store.myshopify.com`) and the Admin API access token in `.env`.

### Configuration

| Variable | Default | Meaning |
| --- | --- | --- |
| `OPENAI_API_KEY` | empty → demo writer | Enables the AI writer |
| `OPENAI_MODEL` | `gpt-5.4-mini` | Any OpenAI model with structured output (vision for images) |
| `SHOPIFY_STORE_DOMAIN`, `SHOPIFY_ACCESS_TOKEN` | empty → demo catalogue | Your store |
| `SHOPIFY_API_VERSION` | `2025-10` | Admin API version |
| `GENERATION_CONCURRENCY` | `5` | Max LLM calls at once |
| `GENERATION_RETRIES` | `3` | Attempts per product, with exponential backoff |
| `DB_PATH` | `backend/data/content.db` | SQLite file |

## API

| Method | Path | Purpose |
| --- | --- | --- |
| GET | `/api/health` | Store and writer mode |
| GET | `/api/products` | Products with their draft |
| POST | `/api/sync` | Pull products from the store |
| POST | `/api/generate` | `{product_ids}` → drafts |
| PUT | `/api/drafts/{id}` | Save edits (re-runs checks, needs re-approval) |
| POST | `/api/approve`, `/api/reject` | `{product_ids}` |
| POST | `/api/publish` | `{product_ids}` → per-product result |
| POST | `/api/rollback/{id}` | Restore the original copy |
| GET/PUT | `/api/brand-voice` | Brand voice settings |

## Tests

41 offline tests (no OpenAI or Shopify calls): quality rules, the writer prompt and schema, batch concurrency/retries/backoff, the full workflow (approval gate, idempotent publish, per-product errors, rollback), the Shopify client against a mocked GraphQL API (pagination, `userErrors`, throttling, auth errors), and the HTTP API.

```bash
cd backend && uv run pytest -q
```

GitHub Actions runs the tests, builds the dashboard and builds the Docker image on every push.

## Roadmap

- Shopify bulk operations for catalogues over 10,000 products
- Translations into multiple languages
- An eval set to compare models and prompts on copy quality
- Shopify embedded app (OAuth) instead of a custom-app token

## License

MIT
