"""
Tests the full pipeline offline (fake LLM, no API key needed):
extraction -> DB-driven pricing -> PDF generation -> record -> API response.

Run with: pytest tests/test_core.py -v
"""

import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

os.environ["DATABASE_URL"] = "sqlite:///./test_quotations.db"
os.environ.setdefault("OPENAI_API_KEY", "sk-test-fake-key")

from fastapi.testclient import TestClient

import app.main as main_module
from app import seed
from app.database import Base, SessionLocal, engine
from app.extraction import extract_requirements
from app.matching import match_product
from app.pdf_generator import (
    generate_quote_number,
    sanitize_quote_number,
    unique_quote_number,
)
from app.pricing import build_quote


class FakeLLM:
    """Deterministic stand-in for LLMClient - no network call, no API key needed."""

    def __init__(self, items, location="", customer_name=""):
        self.items = items
        self.location = location
        self.customer_name = customer_name

    def chat_with_tools(self, system, messages, tools, force_tool=None, **kw):
        return {
            "tool_calls": [
                {
                    "name": "extract_quote_requirements",
                    "arguments": {
                        "items": self.items,
                        "location": self.location,
                        "customer_name": self.customer_name,
                        "notes": "",
                    },
                }
            ],
            "text": "",
        }


def setup_module(module):
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    seed.run()


def teardown_module(module):
    db_file = Path("./test_quotations.db")
    if db_file.exists():
        db_file.unlink()
    # Remove only the PDFs this test run generated - do NOT rmtree the output
    # directory itself, or we delete the tracked output/.gitkeep file.
    out_dir = Path("./output")
    if out_dir.exists():
        for pdf in out_dir.glob("*.pdf"):
            pdf.unlink()
    log = Path("./notifications.log")
    if log.exists():
        log.unlink()


# --------------------------------------------------------------------- #
# Pricing / matching guard-rails (the core lesson of this automation)
# --------------------------------------------------------------------- #
def test_known_item_matches_and_prices_from_db_not_llm():
    db = SessionLocal()
    calc = build_quote(
        db, [{"product_description": "cctv camera", "quantity": 6}], location="Rongai"
    )
    assert calc.line_items[0].matched is True
    assert calc.line_items[0].unit_price == 6500.0  # exact catalog price, never LLM-invented
    assert calc.materials_total == 39000.0
    db.close()


def test_unrelated_item_is_flagged_not_hallucinated():
    db = SessionLocal()
    match = match_product(db, "underwater drone")
    assert match.product is None  # must NOT silently match an unrelated product
    db.close()


def test_all_unmatched_items_yield_zero_total_no_callout_leak():
    # If NO item is priced, there is nothing to travel for: the callout fee
    # must not leak into the totals, or the PDF would show a non-zero Grand
    # Total while claiming unmatched items are "not included in the totals".
    db = SessionLocal()
    calc = build_quote(
        db, [{"product_description": "underwater drone", "quantity": 1}], location="Rongai"
    )
    assert calc.has_unmatched_items is True
    assert calc.callout_fee == 0.0
    assert calc.labour_total == 0.0
    assert calc.subtotal == 0.0
    assert calc.tax_total == 0.0
    assert calc.grand_total == 0.0
    db.close()


def test_callout_fee_still_applies_when_something_is_priced():
    db = SessionLocal()
    calc = build_quote(
        db, [{"product_description": "cctv camera", "quantity": 1}], location="Rongai"
    )
    assert calc.callout_fee == 2000.0
    assert calc.labour_total == 2000.0 + 2000.0  # item labour + callout
    db.close()


def test_unknown_zone_flagged_and_excluded_from_callout_fee():
    db = SessionLocal()
    calc = build_quote(
        db, [{"product_description": "cctv camera", "quantity": 1}], location="Atlantis"
    )
    assert calc.zone_matched is False
    assert calc.callout_fee == 0.0
    db.close()


def test_tax_calculation_is_correct():
    db = SessionLocal()
    calc = build_quote(
        db, [{"product_description": "cctv camera", "quantity": 1}], location="Nairobi CBD"
    )
    expected_subtotal = calc.materials_total + calc.labour_total
    assert calc.subtotal == round(expected_subtotal, 2)
    assert calc.tax_total == round(expected_subtotal * 0.16, 2)
    assert calc.grand_total == round(expected_subtotal * 1.16, 2)
    db.close()


# --------------------------------------------------------------------- #
# Full API pipeline (HTTP -> extraction -> pricing -> PDF -> DB record)
# --------------------------------------------------------------------- #
def test_full_quote_generation_pipeline():
    with TestClient(main_module.app) as client:
        # Set the fake LLM AFTER the app's startup event has fired, since
        # startup() would otherwise overwrite it with a real LLMClient().
        main_module._llm = FakeLLM(
            items=[
                {"product_description": "CCTV camera", "quantity": 6},
                {"product_description": "NVR recorder", "quantity": 1},
            ],
            location="Rongai",
        )
        resp = client.post(
            "/quote/generate",
            json={
                "customer_message": "I need 6 CCTV cameras and an NVR, installed in Rongai.",
                "customer_contact": "+254700111222",
                "channel": "whatsapp",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["has_unmatched_items"] is False
        assert body["grand_total"] > 0
        assert len(body["line_items"]) == 2

        pdf_resp = client.get(body["pdf_url"])
        assert pdf_resp.status_code == 200
        assert pdf_resp.headers["content-type"] == "application/pdf"
        assert len(pdf_resp.content) > 1000  # a real, non-trivial PDF was generated

        list_resp = client.get("/quotations")
        assert any(q["quote_number"] == body["quote_number"] for q in list_resp.json())


def test_pipeline_flags_unmatched_items_without_inventing_price():
    with TestClient(main_module.app) as client:
        main_module._llm = FakeLLM(
            items=[{"product_description": "underwater drone", "quantity": 1}],
            location="Rongai",
        )
        resp = client.post(
            "/quote/generate",
            json={
                "customer_message": "I need an underwater drone installed in Rongai.",
                "customer_contact": "+254700333444",
                "channel": "email",
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["has_unmatched_items"] is True
        assert body["line_items"][0]["matched"] is False
        assert body["line_items"][0]["unit_price"] is None
        # The unmatched item must not contribute to the total - and neither
        # should the zone's callout fee (nothing priced = nothing to travel for).
        assert body["materials_total"] == 0.0
        assert body["labour_total"] == 0.0
        assert body["grand_total"] == 0.0


# --------------------------------------------------------------------- #
# Input validation / API error handling
# --------------------------------------------------------------------- #
def _valid_body(**overrides):
    body = {
        "customer_message": "I need 6 CCTV cameras, installed in Rongai.",
        "customer_contact": "+254700111222",
        "channel": "whatsapp",
    }
    body.update(overrides)
    return body


def test_malformed_request_is_422_not_500():
    """A bad request must be a clean 422, never an internal error."""
    with TestClient(main_module.app) as client:
        main_module._llm = FakeLLM(items=[{"product_description": "CCTV camera", "quantity": 1}])

        assert client.post("/quote/generate", json={}).status_code == 422
        assert (
            client.post("/quote/generate", json=_valid_body(customer_message="")).status_code == 422
        )
        assert (
            client.post("/quote/generate", json=_valid_body(customer_message="   ")).status_code
            == 422
        )
        assert (
            client.post("/quote/generate", json=_valid_body(customer_message=12345)).status_code
            == 422
        )


def test_unknown_channel_rejected():
    with TestClient(main_module.app) as client:
        main_module._llm = FakeLLM(items=[{"product_description": "CCTV camera", "quantity": 1}])
        resp = client.post("/quote/generate", json=_valid_body(channel="carrier-pigeon"))
        assert resp.status_code == 422
        assert "channel" in str(resp.json()).lower()


def test_oversized_input_rejected():
    """Unbounded input would be forwarded to the paid LLM API - cap it."""
    with TestClient(main_module.app) as client:
        main_module._llm = FakeLLM(items=[{"product_description": "CCTV camera", "quantity": 1}])
        assert (
            client.post(
                "/quote/generate", json=_valid_body(customer_message="x" * 100_000)
            ).status_code
            == 422
        )
        assert (
            client.post(
                "/quote/generate", json=_valid_body(customer_contact="x" * 10_000)
            ).status_code
            == 422
        )


def test_health_reports_llm_configuration():
    with TestClient(main_module.app) as client:
        body = client.get("/health").json()
        assert body["status"] == "ok"
        assert "llm_configured" in body


def test_unconfigured_llm_returns_503_not_500(monkeypatch):
    """No API key is a server-configuration problem: 503, not a raw traceback."""
    with TestClient(main_module.app) as client:
        # Force the "no client" state and stop it from being rebuilt.
        monkeypatch.setattr(main_module, "_llm", None)

        def _boom():
            raise main_module.HTTPException(status_code=503, detail="not configured")

        monkeypatch.setattr(main_module, "get_llm", _boom)
        resp = client.post("/quote/generate", json=_valid_body())
        assert resp.status_code == 503


# --------------------------------------------------------------------- #
# Quote number generation (uniqueness + path safety)
# --------------------------------------------------------------------- #
def test_quote_numbers_are_unique_under_burst():
    numbers = {generate_quote_number() for _ in range(20_000)}
    # A handful of same-millisecond collisions is acceptable at generation time
    # (unique_quote_number retries against the DB), but it must not be systemic.
    assert len(numbers) > 19_900


def test_unique_quote_number_avoids_existing_values():
    taken = {generate_quote_number()}
    generated = unique_quote_number(exists=lambda qn: qn in taken)
    assert generated not in taken


def test_quote_number_cannot_escape_output_dir():
    """A crafted quote number must not produce a path outside output/."""
    assert "/" not in sanitize_quote_number("../../etc/passwd")
    assert ".." not in sanitize_quote_number("../evil")
    assert sanitize_quote_number("") == "QT-INVALID"
    assert sanitize_quote_number("QT-20260101-000-000-ABC123") == ("QT-20260101-000-000-ABC123")


# --------------------------------------------------------------------- #
# The LLM is untrusted input: malformed replies must not crash the app
# --------------------------------------------------------------------- #
class _BadLLM:
    def __init__(self, arguments):
        self.arguments = arguments

    def chat_with_tools(self, system, messages, tools, force_tool=None, **kw):
        return {
            "tool_calls": [{"name": "extract_quote_requirements", "arguments": self.arguments}],
            "text": "",
        }


def test_extraction_survives_malformed_model_output():
    for arguments in [None, "nonsense", {}, {"items": None}, {"items": "oops"}, {"items": [1, 2]}]:
        result = extract_requirements(_BadLLM(arguments), "I need cameras")
        assert result["items"] == []
        assert result["location"] == ""


def test_extraction_drops_items_without_a_description():
    llm = _BadLLM({"items": [{"quantity": 3}, {"product_description": "  "}]})
    assert extract_requirements(llm, "msg")["items"] == []


def test_pricing_ignores_non_list_items():
    """build_quote must not blow up if handed something other than a list."""
    db = SessionLocal()
    calc = build_quote(db, None, "Rongai")  # type: ignore[arg-type]
    assert calc.line_items == []
    assert calc.grand_total == 0.0
    db.close()


def test_full_pipeline_survives_malformed_extraction():
    with TestClient(main_module.app) as client:
        main_module._llm = _BadLLM({"items": "definitely not a list"})
        resp = client.post("/quote/generate", json=_valid_body())
        # No items extracted -> a clean 422, not a crash.
        assert resp.status_code == 422


# --------------------------------------------------------------------- #
# Configuration safety (the "I copied .env.example and it broke" case)
# --------------------------------------------------------------------- #
def test_placeholder_api_key_is_treated_as_unconfigured(monkeypatch):
    """
    Copying .env.example leaves OPENAI_API_KEY=sk-... which is *not* empty.
    It must be rejected with a clear message rather than sent upstream and
    surfacing as an opaque 401/500.
    """
    from app.llm_client import LLMClient

    for placeholder in ["", "   ", "sk-...", "...", "your-api-key", "changeme"]:
        monkeypatch.setenv("OPENAI_API_KEY", placeholder)
        with pytest.raises(RuntimeError, match="not set to a real key"):
            LLMClient("openai")


def test_real_looking_key_is_accepted(monkeypatch):
    from app.llm_client import LLMClient

    monkeypatch.setenv("OPENAI_API_KEY", "sk-proj-abcdef1234567890")
    client = LLMClient("openai")
    assert client.provider == "openai"


def test_env_example_does_not_ship_a_usable_placeholder():
    """Guard against re-introducing a key value that looks real."""
    env_example = (Path(__file__).resolve().parent.parent / ".env.example").read_text()
    for line in env_example.splitlines():
        stripped = line.strip()
        if stripped.startswith(("OPENAI_API_KEY", "ANTHROPIC_API_KEY", "GEMINI_API_KEY")):
            value = stripped.partition("=")[2]
            assert value.strip() == "", (
                f"{stripped!r} must ship empty so that a copied .env reports "
                f"'not configured' instead of failing upstream."
            )
