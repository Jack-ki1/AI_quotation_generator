"""
pricing.py
----------
Step 2-4 of the pipeline: "Query price database -> Calculate quantities ->
Calculate labour -> Calculate tax". Pure arithmetic over database rows.
No LLM call happens anywhere in this file - this is intentional and is the
whole point of the automation.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from sqlalchemy.orm import Session

from .config import get_settings
from .matching import match_product, match_zone


@dataclass
class LineItem:
    description: str
    quantity: float
    matched: bool
    match_confidence: float
    matched_product_name: str | None = None
    unit_price: float | None = None
    labour_cost: float | None = None
    line_total: float | None = None


@dataclass
class QuoteCalculation:
    line_items: list[LineItem] = field(default_factory=list)
    zone_name: str | None = None
    callout_fee: float = 0.0
    materials_total: float = 0.0
    labour_total: float = 0.0
    subtotal: float = 0.0
    tax_total: float = 0.0
    grand_total: float = 0.0
    has_unmatched_items: bool = False
    zone_matched: bool = True


def build_quote(db: Session, extracted_items: list[dict], location: str) -> QuoteCalculation:
    calc = QuoteCalculation()

    zone_match = match_zone(db, location)
    if zone_match.product:
        calc.zone_name = zone_match.product.name
        calc.callout_fee = zone_match.product.callout_fee
        calc.zone_matched = True
    else:
        calc.zone_name = location or None
        calc.callout_fee = 0.0  # unknown zone - flagged in the PDF for manual confirmation
        calc.zone_matched = not bool(location)  # no location given at all isn't an "error"

    materials_total = 0.0
    labour_total = 0.0
    # The extracted items are untrusted input: they come straight from a model
    # (or, in tests, a stub) and a malformed reply must never crash the request.
    # Anything that is not a list of dicts is treated as "nothing extracted".
    if not isinstance(extracted_items, (list, tuple)):
        extracted_items = []

    for raw_item in extracted_items:
        if not isinstance(raw_item, dict):
            raw_item = {}
        description = str(raw_item.get("product_description") or "").strip()
        try:
            quantity = float(raw_item.get("quantity", 0)) or 0.0
        except (TypeError, ValueError):
            quantity = 0.0

        match = match_product(db, description)

        if match.product and quantity > 0:
            unit_price = match.product.unit_price
            labour_cost_per_unit = match.product.labour_cost_per_unit
            line_materials = unit_price * quantity
            line_labour = labour_cost_per_unit * quantity
            materials_total += line_materials
            labour_total += line_labour

            calc.line_items.append(
                LineItem(
                    description=description,
                    quantity=quantity,
                    matched=True,
                    match_confidence=match.confidence,
                    matched_product_name=match.product.name,
                    unit_price=unit_price,
                    labour_cost=line_labour,
                    line_total=line_materials + line_labour,
                )
            )
        else:
            calc.has_unmatched_items = True
            calc.line_items.append(
                LineItem(
                    description=description,
                    quantity=quantity,
                    matched=False,
                    match_confidence=match.confidence,
                )
            )

    # The callout/travel fee only applies when there is at least one priced
    # item to travel for. If nothing matched, there is no visit to quote, so
    # we must NOT surface a non-zero total for a quote with zero priced items
    # (the PDF tells the customer unmatched items are excluded from the totals).
    if calc.line_items and any(li.matched for li in calc.line_items):
        labour_total += calc.callout_fee
    else:
        calc.callout_fee = 0.0
    calc.materials_total = round(materials_total, 2)
    calc.labour_total = round(labour_total, 2)
    calc.subtotal = round(materials_total + labour_total, 2)
    calc.tax_total = round(calc.subtotal * get_settings().tax_rate, 2)
    calc.grand_total = round(calc.subtotal + calc.tax_total, 2)

    return calc
