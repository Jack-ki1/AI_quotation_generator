"""
extraction.py
-------------
Step 1 of the pipeline: "Extract requirements".

The LLM's ONLY job here is to turn free text into structured data
(what items, how many, where). It is explicitly forbidden from mentioning
prices - pricing comes exclusively from the database in app/pricing.py.
This is the core lesson of this automation:

    LLMs reason (they understand "6 CCTV cameras, installed in Rongai"
    means quantity=6, product=camera, location=Rongai).
    Databases remain the source of truth (the actual KES amount).

We enforce this with a forced tool call: the model MUST return
extract_quote_requirements(items, location, notes) as structured JSON -
there is no code path where a free-text number from the model ever reaches
a customer.
"""

from __future__ import annotations

from typing import Any

from .llm_client import LLMClient

EXTRACT_TOOL = {
    "name": "extract_quote_requirements",
    "description": (
        "Extract structured quotation requirements from a customer's message "
        "to a CCTV / security systems installation company. Do NOT include "
        "any prices - pricing is looked up separately from a price database."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "description": "Each distinct product/service the customer wants, with quantity.",
                "items": {
                    "type": "object",
                    "properties": {
                        "product_description": {
                            "type": "string",
                            "description": "Short description of the item, e.g. 'CCTV camera', 'NVR recorder', 'cable run'.",
                        },
                        "quantity": {"type": "number"},
                    },
                    "required": ["product_description", "quantity"],
                },
            },
            "location": {
                "type": "string",
                "description": "The area/suburb where installation is needed, if mentioned. Empty string if not mentioned.",
            },
            "customer_name": {
                "type": "string",
                "description": "Customer's name if they gave it, else empty string.",
            },
            "notes": {
                "type": "string",
                "description": "Any other relevant detail (e.g. 'wants remote phone viewing', 'urgent').",
            },
        },
        "required": ["items", "location", "customer_name", "notes"],
    },
}

SYSTEM_PROMPT = """You extract structured quotation requests for a CCTV & \
security systems installation company in Nairobi, Kenya. Always call the \
extract_quote_requirements tool. Never output prices - you do not know the \
company's prices and must not guess them."""


EMPTY_RESULT: dict[str, Any] = {
    "items": [],
    "location": "",
    "customer_name": "",
    "notes": "",
}


def _normalise(arguments: Any) -> dict[str, Any]:
    """
    Coerce whatever the model returned into the shape the rest of the pipeline
    expects. The LLM is untrusted input: it can omit keys, return `items` as a
    string, or put non-dict entries in the list. Normalising here means a bad
    model reply degrades to "nothing extracted" instead of a 500 downstream.
    """
    if not isinstance(arguments, dict):
        return dict(EMPTY_RESULT)

    raw_items = arguments.get("items")
    items: list[dict] = []
    if isinstance(raw_items, list):
        for entry in raw_items:
            if not isinstance(entry, dict):
                continue
            description = str(entry.get("product_description") or "").strip()
            if not description:
                continue
            items.append({"product_description": description, "quantity": entry.get("quantity", 0)})

    return {
        "items": items,
        "location": str(arguments.get("location") or "").strip(),
        "customer_name": str(arguments.get("customer_name") or "").strip(),
        "notes": str(arguments.get("notes") or "").strip(),
    }


def extract_requirements(llm: LLMClient, customer_message: str) -> dict[str, Any]:
    result = llm.chat_with_tools(
        system=SYSTEM_PROMPT,
        messages=[{"role": "user", "content": customer_message}],
        tools=[EXTRACT_TOOL],
        force_tool="extract_quote_requirements",
        temperature=0.0,
        max_tokens=500,
    )
    for call in result.get("tool_calls", []):
        if call.get("name") == "extract_quote_requirements":
            return _normalise(call.get("arguments"))
    # Defensive fallback - should not normally happen with force_tool set.
    return dict(EMPTY_RESULT)
