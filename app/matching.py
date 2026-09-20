"""
matching.py
-----------
Maps the LLM's free-text extraction ("CCTV camera", "Rongai") onto exact
rows in the price database. This is deliberately NOT done by the LLM -
fuzzy string matching against a known catalog is deterministic, auditable,
and cannot hallucinate a product or price that doesn't exist.

If nothing matches above the confidence threshold, the item is returned as
unmatched rather than force-fit to the closest (possibly wrong) product -
see app/pricing.py for how unmatched items are surfaced to the customer.
"""

from __future__ import annotations

from dataclasses import dataclass

from rapidfuzz import fuzz, process
from sqlalchemy.orm import Session

from .config import get_settings
from .models import Product, ServiceZone


@dataclass
class ProductMatch:
    product: Product | None
    confidence: float


def _candidate_strings(name: str, aliases: str) -> list[str]:
    strings = [name]
    if aliases:
        strings.extend(a.strip() for a in aliases.split(",") if a.strip())
    return strings


def match_product(db: Session, query: str) -> ProductMatch:
    products = db.query(Product).all()
    choices: dict[str, Product] = {}
    for p in products:
        for s in _candidate_strings(p.name, p.aliases or ""):
            choices[s.lower()] = p

    if not choices:
        return ProductMatch(product=None, confidence=0.0)

    # token_set_ratio gives a much cleaner separation between genuine matches
    # and unrelated items than WRatio does (WRatio's partial-match boosting
    # tends to score short unrelated strings like "underwater drone" against
    # "DVR" dangerously high). Verified empirically - see README "Testing
    # the matcher" section.
    best = process.extractOne(query.lower(), choices.keys(), scorer=fuzz.token_set_ratio)
    if best is None:
        return ProductMatch(product=None, confidence=0.0)

    matched_string, score, _ = best
    if score < get_settings().match_threshold:
        return ProductMatch(product=None, confidence=score)
    return ProductMatch(product=choices[matched_string], confidence=score)


def match_zone(db: Session, location: str) -> ProductMatch:
    if not location:
        return ProductMatch(product=None, confidence=0.0)

    zones = db.query(ServiceZone).all()
    choices: dict[str, ServiceZone] = {}
    for z in zones:
        for s in _candidate_strings(z.name, z.aliases or ""):
            choices[s.lower()] = z

    if not choices:
        return ProductMatch(product=None, confidence=0.0)

    best = process.extractOne(location.lower(), choices.keys(), scorer=fuzz.token_set_ratio)
    if best is None:
        return ProductMatch(product=None, confidence=0.0)

    matched_string, score, _ = best
    if score < get_settings().zone_match_threshold:
        return ProductMatch(product=None, confidence=score)
    return ProductMatch(product=choices[matched_string], confidence=score)
