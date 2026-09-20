<div align="center">

# AI Quotation Generator

**Turn a free-text customer request into a priced, branded PDF quotation — automatically.**

`"I need 6 CCTV cameras, installation in Rongai"` → a ready-to-send PDF

[![CI](https://github.com/Jack-ki1/AI-QUOTATION-GENERATOR/actions/workflows/ci.yml/badge.svg)](https://github.com/Jack-ki1/AI-QUOTATION-GENERATOR/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-blue.svg)](https://www.python.org/downloads/)
[![Tests](https://img.shields.io/badge/tests-23%20passing-brightgreen.svg)](tests/test_core.py)
[![Frontend](https://img.shields.io/badge/frontend-Tailwind%20SPA-blue.svg)](#screenshots)
[![No API key needed to test](https://img.shields.io/badge/tests-no%20API%20key%20needed-blue.svg)](#-run-the-tests)

</div>

---

## Table of contents

- [What it does](#what-it-does)
- [Screenshots](#screenshots)
- [The one idea that matters](#the-one-idea-that-matters-the-llm-must-not-invent-prices)
- [Quickstart](#quickstart) — [one command](#option-a--one-command-recommended) · [manual](#option-b--manual-step-by-step) · [Docker](#option-c--docker)
- [See it work](#see-it-work-60-seconds)
- [Run the tests](#run-the-tests)
- [Configuration](#configuration)
- [API reference](#api-reference)
- [Editing the price catalog](#editing-the-price-catalog)
- [Wiring up real email / WhatsApp](#wiring-up-real-email--whatsapp)
- [Project layout](#project-layout)
- [Troubleshooting](#troubleshooting)
- [FAQ](#faq)

---

## What it does

You run a CCTV & security installation business. Customers message you in
plain English on WhatsApp:

> *"Hi, I need 6 CCTV cameras and an NVR, installation in Rongai. Name's Jane."*

Today someone reads that, looks up prices, does the maths, and types a quote.
This service does all of it:

```
Customer message
      │
      ▼
Extract requirements      ← LLM: forced tool call → structured JSON
      │                     (it is forbidden from stating prices)
      ▼
Query price database      ← plain SQL, zero LLM involvement
      │
      ▼
Calculate quantities
      │
      ▼
Calculate labour          ← plain Python arithmetic
      │
      ▼
Calculate tax
      │
      ▼
Generate PDF quotation    ← Jinja2 template → WeasyPrint
      │
      ▼
Email / WhatsApp customer ← stub; drop in real SMTP / WhatsApp Cloud API
      │
      ▼
Record (Quotation + LineItem rows in the database)
```

You get back a **quote number**, the **totals**, and a **URL to download the
PDF**.

---

## Screenshots

Live capture from `http://localhost:8000` (v2.0 modern frontend — Tailwind, no build step).

| Frontend (generate + catalog + history) | Quote result (totals + PDF link) |
|---|---|
| ![Frontend home](docs/screenshots/01-frontend-home.png) | ![Quote result](docs/screenshots/04-quote-result.png) |

| Swagger / OpenAPI (`/docs`) | Health (`/health`) | PDF quotation |
|---|---|---|
| ![API docs](docs/screenshots/02-api-docs.png) | ![Health](docs/screenshots/03-health.png) | ![PDF preview](docs/screenshots/05-pdf-preview.png) |

> All screenshots are committed under [`docs/screenshots/`](docs/screenshots/) and regenerated via `browser-automation` against a live server (`uv run uvicorn app.main:app`). The quote shown is `QT-20260920-132534-564-28B8A9` (6× CCTV + NVR in Rongai → KES 85,840). Frontend lives at `/frontend/` and also at `/` when `Accept: text/html`.

---

## The one idea that matters: the LLM must not invent prices

If you take one thing from this project, take this.

**Every number in the final PDF comes from the database. Never from the model.**

The LLM gets to do the one thing it is genuinely good at — understanding messy
human language. It never does arithmetic, and it never sees a price.

| Question | Answered by | File |
|----------|-------------|------|
| *What* does the customer want, and how many? | LLM (forced tool call) | `app/extraction.py` |
| *Which* catalog row does that map to? | `rapidfuzz` fuzzy matching | `app/matching.py` |
| *How much* does it cost? | Plain Python over DB rows | `app/pricing.py` |

`app/pricing.py` contains **no LLM call at all**. That is the whole point.

### The four guard-rails

**1. A forced tool call with no price fields.**

The model must return `{items: [{product_description, quantity}], location, ...}`
— structured data, not prose. The tool schema has no field for a price, so there
is nowhere for the model to put one. The system prompt says it outright:

> *"You do not know the company's prices and must not guess them."*

**2. Deterministic fuzzy matching, with a floor.**

Each `product_description` is matched against the catalog with
`rapidfuzz.token_set_ratio`. Anything scoring below `MATCH_THRESHOLD` (70/100)
is **not priced**. It is printed in the PDF under *"Items Requiring Manual
Quotation"* instead of being force-matched to the nearest — possibly wrong —
product.

> **Why `token_set_ratio` and not `WRatio`?** This was tuned empirically. An
> earlier version using `fuzz.WRatio` let *"underwater drone"* false-match an
> NVR recorder at **68%** confidence. `token_set_ratio` at threshold 70 cleanly
> separates real matches (80–100) from unrelated noise (~40). See
> `test_unrelated_item_is_flagged_not_hallucinated`.

**3. LLM-free arithmetic.**

`app/pricing.py` sums materials + per-unit labour + the zone callout fee, then
applies VAT. There is no code path where a model-produced number reaches a
customer.

**4. Unknown locations are flagged, not guessed.**

If the service zone can't be matched, the callout fee becomes 0 and the PDF says
the travel fee still needs confirming — rather than silently under-quoting.

### Model output is untrusted input

A customer can word a message to manipulate what the model returns. So the
extraction result is treated as hostile: it is normalised in
`extraction._normalise()` and re-validated in `pricing.build_quote()`. A
malformed model reply degrades to *"nothing extracted"* (a clean `422`) instead
of crashing the request. See `test_extraction_survives_malformed_model_output`.

---

## Quickstart

Pick **one** of the three options below. Option A is the fastest.

> **Requirements:** Python **3.11 or newer** (3.14 recommended). Check with `python3 --version`. `uv` is preferred — see [pyproject.toml](pyproject.toml).
>
> No API key is required just to start the server or run the tests — see
> [Configuration](#configuration).

### Option A — One command (recommended)

```bash
git clone https://github.com/Jack-ki1/AI-QUOTATION-GENERATOR.git
cd AI-QUOTATION-GENERATOR

./scripts/setup.sh
```

That script creates `.venv`, installs everything, writes `.env`, runs a
self-check, and prints your next steps. It is safe to re-run.

Then start the server:

```bash
source .venv/bin/activate
uvicorn app.main:app --reload --port 8000
```

Open **http://localhost:8000/frontend/** for the modern Tailwind UI and **http://localhost:8000/docs** for Swagger.

> **Prefer `make`?** The same thing is available as `make setup`, then
> `make run`. Run `make help` to see all targets.

### Option B — Manual, step by step

If you'd rather do it yourself, or `setup.sh` didn't suit you:

```bash
# 1. Get the code
git clone https://github.com/Jack-ki1/AI-QUOTATION-GENERATOR.git
cd AI-QUOTATION-GENERATOR

# 2. Create a virtual environment
python3 -m venv .venv

# 3. Activate it
source .venv/bin/activate        # macOS / Linux
# .venv\Scripts\activate         # Windows (PowerShell)

# 4. Install dependencies
pip install -r requirements.txt

# 5. Create your settings file
cp .env.example .env             # then edit .env and add an API key

# 6. Run it
uvicorn app.main:app --reload --port 8000
```

**If step 2 fails**, your OS probably ships Python without the `venv` module.
That is the single most common setup problem — see
[Troubleshooting](#1-python3--m-venv-fails-with-ensurepip-is-not-available).

**If step 6 fails** with a message about `libpango` or `libgobject`, WeasyPrint
is missing its native libraries — see
[Troubleshooting](#2-weasyprint-complains-about-libpango--libgobject).

### Option C — Docker

The container installs the WeasyPrint native libraries itself, so there is
nothing to configure on your host.

```bash
git clone https://github.com/Jack-ki1/AI-QUOTATION-GENERATOR.git
cd AI-QUOTATION-GENERATOR

cp .env.example .env             # then edit .env and add an API key
docker compose up --build
```

Open **http://localhost:8001** (note: **8001**, not 8000 — the compose file maps
container port 8000 to host port 8001).

To stop it: `Ctrl+C`, or `docker compose down`.

---

## See it work (60 seconds)

With the server running, in a second terminal:

```bash
curl -X POST http://localhost:8000/quote/generate \
  -H "Content-Type: application/json" \
  -d '{
    "customer_message": "I need 6 CCTV cameras, installation in Rongai.",
    "customer_contact": "+254712345678",
    "channel": "whatsapp"
  }'
```

You get back (`abridged`):

```json
{
  "quote_number": "QT-20260917-121638-003-FDDBE1",
  "zone_name": "Rongai",
  "zone_matched": true,
  "materials_total": 39000.0,
  "labour_total": 14000.0,
  "subtotal": 53000.0,
  "tax_total": 8480.0,
  "grand_total": 61480.0,
  "currency": "KES",
  "has_unmatched_items": false,
  "line_items": [ { "description": "CCTV camera", "matched": true, "...": "..." } ],
  "pdf_url": "/quotations/QT-20260917-121638-003-FDDBE1/pdf"
}
```

Download the actual PDF using the `quote_number` from the response:

```bash
curl -O http://localhost:8000/quotations/QT-20260917-121638-003-FDDBE1/pdf
```

Open the file — that's a branded, priced quotation.

> **Want to try it without an API key?** You can't generate a new quote (that
> needs the LLM), but you *can* run the full pipeline offline via the test suite
> — see below. This is the fastest way to see the whole thing work.

---

## Run the tests

**No API key, no network, no cost.** The suite injects a deterministic `FakeLLM`,
so the entire pipeline — extraction → matching → pricing → **a real PDF** →
database record — runs offline.

```bash
pytest -v
```

Or with the virtualenv: `make test`, or `.venv/bin/pytest -v`.

```
23 passed
```

What's covered:

| Test | What it proves |
|------|----------------|
| `test_known_item_matches_and_prices_from_db_not_llm` | A known item uses the exact catalog price |
| `test_unrelated_item_is_flagged_not_hallucinated` | *"underwater drone"* is rejected, not force-matched |
| `test_all_unmatched_items_yield_zero_total_no_callout_leak` | A quote with nothing priced totals **zero** |
| `test_callout_fee_still_applies_when_something_is_priced` | The callout fee is applied when it should be |
| `test_unknown_zone_flagged_and_excluded_from_callout_fee` | Unknown areas are flagged, not priced at 0 silently |
| `test_tax_calculation_is_correct` | Subtotal / VAT / grand total arithmetic |
| `test_full_quote_generation_pipeline` | HTTP → extraction → pricing → **real downloadable PDF** → appears in `/quotations` |
| `test_malformed_request_is_422_not_500` | Bad input returns `422`, never a `500` |
| `test_unconfigured_llm_returns_503_not_500` | A missing API key returns `503`, not a traceback |
| `test_unknown_channel_rejected` | Only `whatsapp` / `email` are accepted |
| `test_oversized_input_rejected` | Message/contact length is capped |
| `test_quote_numbers_are_unique_under_burst` | Quote numbers don't collide under load |
| `test_quote_number_cannot_escape_output_dir` | A crafted quote number can't traverse the filesystem |
| `test_extraction_survives_malformed_model_output` | A broken model reply degrades gracefully |
| `test_full_pipeline_survives_malformed_extraction` | The HTTP layer survives a broken model reply |
| `test_placeholder_api_key_is_treated_as_unconfigured` | A copied `.env.example` reports *not configured*, not a 500 |
| `test_real_looking_key_is_accepted` | A genuine key is accepted |
| `test_env_example_does_not_ship_a_usable_placeholder` | Guards against shipping a fake-but-real-looking key |

Lint and formatting (uses `ruff`, installed by `setup.sh`):

```bash
ruff check .
ruff format --check .
```

---

## Configuration

Everything is environment-driven. Copy `.env.example` to `.env` and edit it.

**The only setting most people need is an API key.**

```env
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-your-key-here
```

Full reference:

| Variable | Default | Notes |
|----------|---------|-------|
| **LLM** | |
| `LLM_PROVIDER` | `openai` | One of: `openai`, `anthropic`, `gemini` |
| `OPENAI_API_KEY` | — | Required when provider is `openai` |
| `ANTHROPIC_API_KEY` | — | Required when provider is `anthropic` |
| `GEMINI_API_KEY` | — | Required when provider is `gemini` |
| `OPENAI_MODEL` | `gpt-4o-mini` | Or `ANTHROPIC_MODEL` / `GEMINI_MODEL` |
| `LLM_TIMEOUT_SECONDS` | `60` | Give up on a hung provider |
| **Pricing** | |
| `TAX_RATE` | `0.16` | Kenya VAT |
| `CURRENCY` | `KES` | Shown throughout the PDF |
| `MATCH_THRESHOLD` | `70` | Product fuzzy-match floor (0–100). Lower = more matches, more wrong ones |
| `ZONE_MATCH_THRESHOLD` | `65` | Service-zone fuzzy-match floor (0–100) |
| **Input limits** | |
| `MAX_MESSAGE_LENGTH` | `4000` | Rejects oversized requests before spending an LLM call |
| `MAX_CONTACT_LENGTH` | `254` | Same, for the contact field |
| **Storage** | |
| `DATABASE_URL` | `sqlite:///./quotations.db` | Any SQLAlchemy URL; see below for Postgres |
| `OUTPUT_DIR` | `output` | Where generated PDFs are written |
| **Branding** | |
| `BUSINESS_NAME` | `Nexus CCTV & Security Ltd` | Printed in the PDF header |
| `BUSINESS_EMAIL` | `info@nexuscctv.example.com` | Printed in the PDF header |
| `BUSINESS_PHONE` | `+254 700 000 000` | Printed in the PDF header |

### Switching LLM provider

Change two lines and restart — no code changes, no reinstall. Only
`app/llm_client.py` knows which SDK is in use.

```env
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=sk-ant-...
```

Or:

```env
LLM_PROVIDER=gemini
GEMINI_API_KEY=AIza...
```

### Using Postgres instead of SQLite

```env
DATABASE_URL=postgresql+psycopg2://user:pass@localhost:5432/quotations
```

Then uncomment `psycopg2-binary` in `requirements.txt` and reinstall.

### What happens without an API key?

The server still starts. This is deliberate — the catalog and existing
quotations stay usable. `/health` reports the truth:

```json
{ "status": "ok", "provider": "openai", "llm_configured": false }
```

`POST /quote/generate` returns a clear **`503`** explaining the server isn't
configured. It does **not** return a 500 traceback.

---

## API reference

Base URL: `http://localhost:8000` (or `http://localhost:8001` under Docker)

| Method | Endpoint | Description |
|--------|----------|-------------|
| `GET` | `/health` | Liveness + whether the LLM is configured |
| `POST` | `/quote/generate` | Run the full pipeline and return the quote + PDF URL |
| `GET` | `/quotations/{quote_number}/pdf` | Download the generated PDF |
| `GET` | `/quotations` | List every quotation generated so far |
| `GET` | `/products` | Inspect the live price catalog |
| `GET` | `/docs` | Interactive Swagger UI |
| `GET` | `/openapi.json` | Raw OpenAPI schema |

### `POST /quote/generate`

**Request body**

| Field | Type | Required | Notes |
|-------|------|----------|-------|
| `customer_message` | string | ✅ | 1–`MAX_MESSAGE_LENGTH` chars, non-blank |
| `customer_contact` | string | ✅ | Phone or email, 1–`MAX_CONTACT_LENGTH` chars |
| `channel` | string | — | `whatsapp` (default) or `email` |

**Responses**

| Status | Meaning |
|--------|---------|
| `200` | Quotation generated; body contains totals and `pdf_url` |
| `422` | Invalid body (blank/oversized field, unknown `channel`) **or** nothing could be extracted from the message |
| `503` | The server has no LLM configured |
| `404` | (on the PDF endpoint) no such quotation |

The distinction matters: `422` means *"your request was wrong"*, `503` means
*"the server isn't set up"*.

---

## Editing the price catalog

Prices live in two JSON files. This is your source of truth — edit them, not the
database.

- `data/seed_products.json` — items, prices, per-unit labour cost
- `data/seed_zones.json` — service areas and callout fees

Apply your changes (upserts by SKU / name; existing quotations are untouched):

```bash
python -m app.seed
```

To start completely fresh instead, delete the database and restart:

```bash
rm quotations.db
uvicorn app.main:app --reload
```

### Improving match accuracy with `aliases`

The cheapest, highest-impact tuning you can do. Add the exact phrasings your
customers use:

```json
{
  "sku": "CAM-IP-1080",
  "name": "IP CCTV Camera (1080p, night vision)",
  "aliases": "cctv camera, ip camera, security camera, camera, dome camera, cctv, cam",
  "category": "camera",
  "unit": "piece",
  "unit_price": 6500,
  "labour_cost_per_unit": 2000
}
```

If a customer says *"I need 4 cams"* and `cam` isn't an alias, that line item
comes back as *"requires manual quotation"*. Add the alias and it prices
automatically.

Check what's loaded at any time:

```bash
curl http://localhost:8000/products
```

---

## Wiring up real email / WhatsApp

`app/notify.py` currently logs to stdout and `notifications.log`, so the app runs
with zero third-party setup. It contains commented-out, ready-to-uncomment
examples for:

- **Email** — `smtplib` with the PDF attached
- **WhatsApp** — the Cloud API's two-step media upload + document message

Delivery is deliberately **best-effort**: if sending fails, the quotation has
already been saved to the database and the error is logged. You never lose a
quote because an email bounced.

To change the log file location, edit `LOG_PATH` in `app/notify.py`.

---

## Project layout

```
app/
  main.py           FastAPI routes + startup/shutdown (lifespan)
  extraction.py     LLM requirement extraction — forced tool call, no prices
  matching.py       Fuzzy-matches extracted text onto catalog rows
  pricing.py        Pure DB arithmetic: materials + labour + tax. NO LLM.
  pdf_generator.py  Jinja2 + WeasyPrint rendering, safe quote numbers
  notify.py         Email/WhatsApp delivery (stub → swap for a real channel)
  models.py         Product, ServiceZone (source of truth), Quotation records
  seed.py           Loads data/seed_*.json into the database
  llm_client.py     Provider-agnostic OpenAI / Claude / Gemini wrapper
  database.py       SQLAlchemy engine + session (SQLite by default)
  config.py         Env-driven settings
  schemas.py        Pydantic request/response models — validation lives here

templates/quotation.html      Jinja2 → PDF template
frontend/index.html           Modern Tailwind SPA (no build step, served at /frontend/)
docs/screenshots/             Live captures (browser-automation, committed)
data/seed_products.json       Price catalog (the source of truth)
data/seed_zones.json          Service areas + callout fees
tests/test_core.py            Offline end-to-end tests
scripts/setup.sh              One-command local setup (uv preferred)
Makefile                      make setup / run / test / lint / docker
.github/workflows/ci.yml      Lint + test on Python 3.11–3.14 + Docker build
```

---

## Troubleshooting

### 1. `python3 -m venv` fails with *"ensurepip is not available"*

Your OS ships Python without the `venv` module. This is **the** most common
setup problem, and it's an OS package issue, not a project one.

**On Debian / Ubuntu:**

```bash
sudo apt-get update
sudo apt-get install -y python3-venv python3-pip
```

**On Fedora / RHEL:**

```bash
sudo dnf install -y python3-pip
```

You have two other ways around it:

- **Run `./scripts/setup.sh`** — it detects this and bootstraps pip for you.
- **Use Docker** — `docker compose up --build`, no host Python needed.

### 2. WeasyPrint complains about `libpango` / `libgobject`

WeasyPrint renders the PDF and needs native libraries that pip cannot install.

**On Debian / Ubuntu:**

```bash
sudo apt-get install -y libpango-1.0-0 libpangocairo-1.0-0 \
                        libcairo2 libgdk-pixbuf-2.0-0
```

**On macOS:**

```bash
brew install pango
```

**On Windows / anything else:** use Docker. That is the supported path.

### 3. `uvicorn: command not found`

Your virtual environment isn't active. Activate it first:

```bash
source .venv/bin/activate        # Windows: .venv\Scripts\activate
```

The `(venv)` or `(.venv)` prefix in your prompt confirms it worked.

### 4. `POST /quote/generate` returns `503`

The server has no LLM configured. Put a real key in `.env` and **restart the
server** (`.env` is read at startup):

```env
OPENAI_API_KEY=sk-...
```

Confirm with `curl http://localhost:8000/health` — you want
`"llm_configured": true`.

### 5. `POST /quote/generate` returns `422`

Nothing could be extracted from the message, or the body is invalid. Try being
specific — include a quantity and a product:

> ✅ *"I need 6 CCTV cameras installed in Rongai"*
> ❌ *"hi"*

### 6. Docker: the page won't load on port 8000

Under Docker the app is on **http://localhost:8001**. The compose file maps
container `8000` → host `8001` to avoid clashing with a local dev server.

### 7. An item shows up as *"requires manual quotation"* in the PDF

Working as designed. The item didn't match anything in the catalog above the
confidence threshold, so it was **not** priced — better a blank than a wrong
number. Fix it by adding the customer's phrasing to that product's `aliases` in
`data/seed_products.json`, then run `python -m app.seed`.

### 8. `docker compose up` can't find `.env`

Create it first: `cp .env.example .env`.

---

## FAQ

<details>
<summary><b>Why not just let the LLM calculate the prices?</b></summary>

Because it will be confidently wrong, and you'll have quoted a customer a price
your business can't honour. Language models are excellent at *interpreting*
"6 cameras and an NVR in Rongai". They are unreliable at recalling a specific
price from your catalog and multiplying it correctly. Keep each tool doing what
it's actually good at.
</details>

<details>
<summary><b>What does the LLM actually see?</b></summary>

Only the customer's message. It never sees the price catalog, and the tool
schema it must respond with has no price field. In `app/pricing.py` — where the
money is calculated — there is no LLM call at all.
</details>

<details>
<summary><b>Can I run this without any API key?</b></summary>

Yes, for everything except generating a new quote. The server starts, `/docs`
works, `/products` and `/quotations` work, and the full 20-test suite passes
offline using a fake LLM. `POST /quote/generate` returns `503` until you add a
key.
</details>

<details>
<summary><b>How do I stop a wrong item from being auto-priced?</b></summary>

Raise `MATCH_THRESHOLD` in `.env` (e.g. to `85`). More items will fall through
to *"requires manual quotation"*. You can see exactly how a phrase scores by
reading `app/matching.py` — it's ~40 lines and deliberately simple.
</details>

<details>
<summary><b>Does this handle multiple items in one message?</b></summary>

Yes. *"6 cameras, an NVR and 50 metres of cabling"* produces three line items,
each matched and priced independently.
</details>

<details>
<summary><b>Where are the PDFs stored?</b></summary>

In `OUTPUT_DIR` (default `output/`) on the server, named by quote number. The
filesystem path is saved on the `Quotation` row as `pdf_path`. For production,
point this at durable storage.
</details>

---

## Security notes

- **Prices are never model-generated.** The central property of the design.
- **Model output is treated as untrusted input** and re-validated before use.
- **Input is bounded** so a caller can't forward megabytes to your paid LLM API.
- **Quote numbers are sanitised** before being used as filenames, so a crafted
  value cannot escape `output/`.
- **Delivery failures don't lose data** — the quotation is persisted first.
- **No secrets in the repo.** `.env` and `.venv` are git-ignored; `.env.example`
  holds placeholders only.

---

## Contributing

Contributions are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).

> The one rule that must never be broken: **the LLM never produces a number that
> reaches the customer.**

## License

[MIT](LICENSE)
# AI_QUOTATION_GENERATOR
# AI_QUOTATION_GENERATOR
