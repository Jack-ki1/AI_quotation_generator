from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from .config import get_settings


def _settings():
    return get_settings()


class QuoteRequest(BaseModel):
    """Inbound payload for POST /quote/generate."""

    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    customer_message: str = Field(
        ...,
        min_length=1,
        max_length=4000,
        description="The raw customer request, e.g. 'I need 6 CCTV cameras in Rongai.'",
        examples=["I need 6 CCTV cameras, installation in Rongai."],
    )
    customer_contact: str = Field(
        ...,
        min_length=1,
        max_length=254,
        description="Where to send the quotation — phone or email.",
        examples=["+254712345678"],
    )
    channel: str = Field(
        default="whatsapp",
        description="Delivery channel. Only affects the notifier stub.",
        examples=["whatsapp"],
    )

    @field_validator("customer_message", "customer_contact")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("must not be blank")
        return v.strip()

    @field_validator("customer_message")
    @classmethod
    def _check_message_len(cls, v: str) -> str:
        limit = _settings().max_message_length
        if len(v) > limit:
            raise ValueError(f"must be at most {limit} characters")
        return v

    @field_validator("customer_contact")
    @classmethod
    def _check_contact_len(cls, v: str) -> str:
        limit = _settings().max_contact_length
        if len(v) > limit:
            raise ValueError(f"must be at most {limit} characters")
        return v

    @field_validator("channel")
    @classmethod
    def _known_channel(cls, v: str) -> str:
        normalised = v.strip().lower()
        if normalised not in _settings().supported_channels:
            raise ValueError(
                f"unsupported channel '{v}'. Must be one of: {', '.join(_settings().supported_channels)}"
            )
        return normalised


class LineItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    description: str
    matched: bool
    matched_product_name: str | None = None
    quantity: float
    unit_price: float | None = None
    labour_cost: float | None = None
    line_total: float | None = None


class QuoteResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    quote_number: str
    zone_name: str | None
    zone_matched: bool
    materials_total: float
    labour_total: float
    subtotal: float
    tax_total: float
    grand_total: float
    currency: str
    has_unmatched_items: bool
    line_items: list[LineItemOut]
    pdf_url: str


class HealthResponse(BaseModel):
    status: str
    provider: str
    llm_configured: bool
    version: str
    environment: str


class QuotationListItem(BaseModel):
    quote_number: str
    customer_contact: str
    zone_name: str | None
    grand_total: float
    currency: str
    has_unmatched_items: bool
    created_at: str | None
