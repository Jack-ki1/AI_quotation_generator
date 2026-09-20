# Contributing

Thanks for your interest in improving the AI Quotation Generator. This project
is a teaching example as much as a working tool, so clarity matters as much as
correctness.

## Development setup

```bash
git clone <your-fork-url>
cd project_2_AI_quotation_generator

python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\activate
pip install -r requirements-dev.txt

cp .env.example .env              # add an API key, or leave it blank and use tests
```

WeasyPrint needs a few native libraries for PDF rendering. On Debian/Ubuntu:

```bash
sudo apt-get install libpango-1.0-0 libpangocairo-1.0-0 libcairo2 libgdk-pixbuf2.0-0
```

On macOS: `brew install pango`. Or just use Docker and skip this entirely.

## Running the checks

```bash
pytest -v            # 20 tests, no API key required
ruff check .         # lint
ruff format --check  # formatting
```

The test suite is deliberately offline: it injects a `FakeLLM` so the whole
pipeline can be exercised without spending money or needing network access.

## The one rule that matters

**The LLM must never produce a number that reaches the customer.**

Every price, quantity total, tax figure and grand total must originate from
rows in the `products` / `service_zones` tables via `app/pricing.py`. If you
add a feature, keep that property intact and add a test that proves it.

Concretely:

- `app/extraction.py` may only ever return `{items, location, customer_name, notes}`.
  Its tool schema must not grow a price/amount field.
- `app/matching.py` decides *which* catalog row applies, never what it costs.
- `app/pricing.py` is the only place arithmetic happens, and it contains no
  LLM call. Keep it that way.

## Treat model output as untrusted input

The extraction result is attacker-influenced data (a customer can craft a
message that changes what the model returns). It is normalised in
`extraction._normalise` and re-checked in `pricing.build_quote`. New code that
consumes extracted fields should be equally defensive.

## Pull requests

1. One logical change per PR.
2. Add or update tests - a bug fix should come with a test that fails before it.
3. Keep the diff focused; avoid drive-by refactors.
4. Update the README if behaviour or configuration changed.
5. Make sure `pytest` and `ruff check .` are green.

## Reporting bugs

Please include:

- What you expected vs. what happened.
- The exact request (redact real phone numbers/emails).
- The relevant server log lines.
- Your `LLM_PROVIDER` and OS.

## Good first issues

- Wire `app/notify.py` to real SMTP / WhatsApp Cloud API.
- Add per-product search (`GET /products?q=...`).
- Persist a machine-readable copy of the quote (JSON) alongside the PDF.
