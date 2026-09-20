"""
pdf_generator.py
-----------------
Step 5 of the pipeline: "Generate PDF quotation". Renders the calculated
quote (app/pricing.py output) through a Jinja2 HTML template, then converts
that HTML to PDF with WeasyPrint.
"""

from __future__ import annotations

import datetime as dt
import re
import secrets
from collections.abc import Callable
from pathlib import Path

from jinja2 import Environment, FileSystemLoader
from weasyprint import HTML

from .config import get_settings
from .pricing import QuoteCalculation

TEMPLATE_DIR = Path(__file__).resolve().parent.parent / "templates"


def _output_dir() -> Path:
    p = Path(__file__).resolve().parent.parent / get_settings().output_dir
    p.mkdir(parents=True, exist_ok=True)
    return p


OUTPUT_DIR = _output_dir()

_env = Environment(loader=FileSystemLoader(str(TEMPLATE_DIR)), autoescape=True)

# Only characters we generate are allowed in a quote number. This is what stops
# a crafted value from escaping OUTPUT_DIR via "../" (path traversal) when the
# number is used to build the PDF filename.
_SAFE_QUOTE_NUMBER = re.compile(r"[^A-Za-z0-9._-]")


def sanitize_quote_number(quote_number: str) -> str:
    """Reduce a quote number to a safe, single path segment."""
    safe = _SAFE_QUOTE_NUMBER.sub("", str(quote_number)).strip(".")
    if not safe:
        safe = "QT-INVALID"
    return safe


def generate_quote_number() -> str:
    """
    Build a human-readable, collision-resistant quote number.

    The timestamp alone is not enough: at millisecond resolution two requests
    arriving in the same millisecond (or any burst traffic) produce the same
    string, and because `Quotation.quote_number` is UNIQUE that would surface
    as an IntegrityError -> HTTP 500. A short random suffix makes collisions
    vanishingly unlikely.
    """
    now = dt.datetime.now(dt.UTC)
    # 6 hex chars = ~16.7M values. Combined with the millisecond timestamp this
    # keeps collisions negligible even for large bursts while staying readable.
    return (
        "QT-"
        + now.strftime("%Y%m%d-%H%M%S-")
        + f"{now.microsecond // 1000:03d}-"
        + secrets.token_hex(3).upper()
    )


def unique_quote_number(exists: Callable[[str], bool], attempts: int = 5) -> str:
    """
    Generate a quote number that does not already exist.

    `exists(quote_number)` is supplied by the caller (usually a DB lookup), so
    this stays free of database imports. Collisions are astronomically rare,
    but `quote_number` is UNIQUE in the schema, so we retry rather than risk an
    IntegrityError / HTTP 500 on a busy server.
    """
    candidate = generate_quote_number()
    for _ in range(attempts):
        if not exists(candidate):
            return candidate
        candidate = generate_quote_number()
    # Fallback: guaranteed-unique-looking value if even retries collided.
    return f"{generate_quote_number()}-{secrets.token_hex(4).upper()}"


def render_quotation_pdf(
    calc: QuoteCalculation,
    quote_number: str,
    customer_name: str,
    customer_contact: str,
) -> Path:
    matched_items = [li for li in calc.line_items if li.matched]
    unmatched_items = [li for li in calc.line_items if not li.matched]

    s = get_settings()
    template = _env.get_template("quotation.html")
    html_content = template.render(
        business_name=s.business_name,
        business_email=s.business_email,
        business_phone=s.business_phone,
        quote_number=quote_number,
        date=dt.date.today().strftime("%d %B %Y"),
        customer_name=customer_name,
        customer_contact=customer_contact,
        zone_name=calc.zone_name,
        currency=s.currency,
        matched_items=matched_items,
        unmatched_items=unmatched_items,
        materials_total=calc.materials_total,
        labour_total=calc.labour_total,
        subtotal=calc.subtotal,
        tax_rate=s.tax_rate,
        tax_total=calc.tax_total,
        grand_total=calc.grand_total,
        zone_matched=calc.zone_matched,
    )

    output_path = _output_dir() / f"{sanitize_quote_number(quote_number)}.pdf"
    HTML(string=html_content, base_url=str(TEMPLATE_DIR)).write_pdf(str(output_path))
    return output_path
