"""SQLAlchemy 2.0 typed models — single source of truth for pricing."""

from __future__ import annotations

import datetime as dt

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .database import Base


def _utcnow() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


class Product(Base):
    """Price catalog — LLM never invents numbers here."""

    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    sku: Mapped[str] = mapped_column(String, unique=True, index=True)
    name: Mapped[str] = mapped_column(String, index=True)
    aliases: Mapped[str] = mapped_column(String, default="")
    category: Mapped[str | None] = mapped_column(String, nullable=True)
    unit: Mapped[str] = mapped_column(String, default="piece")
    unit_price: Mapped[float] = mapped_column(Float)
    labour_cost_per_unit: Mapped[float] = mapped_column(Float, default=0.0)


class ServiceZone(Base):
    """Callout / travel fee by area — structured data, not LLM-guessed."""

    __tablename__ = "service_zones"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True, index=True)
    aliases: Mapped[str] = mapped_column(String, default="")
    callout_fee: Mapped[float] = mapped_column(Float, default=0.0)


class Quotation(Base):
    __tablename__ = "quotations"

    id: Mapped[int] = mapped_column(primary_key=True)
    quote_number: Mapped[str] = mapped_column(String, unique=True, index=True)
    customer_name: Mapped[str | None] = mapped_column(String, nullable=True)
    customer_contact: Mapped[str] = mapped_column(String)
    raw_request: Mapped[str | None] = mapped_column(Text, nullable=True)
    zone_name: Mapped[str | None] = mapped_column(String, nullable=True)
    materials_total: Mapped[float] = mapped_column(Float, default=0.0)
    labour_total: Mapped[float] = mapped_column(Float, default=0.0)
    tax_total: Mapped[float] = mapped_column(Float, default=0.0)
    grand_total: Mapped[float] = mapped_column(Float, default=0.0)
    currency: Mapped[str] = mapped_column(String, default="KES")
    has_unmatched_items: Mapped[bool] = mapped_column(Boolean, default=False)
    pdf_path: Mapped[str | None] = mapped_column(String, nullable=True)
    created_at: Mapped[dt.datetime] = mapped_column(DateTime(timezone=True), default=_utcnow)

    line_items: Mapped[list[QuotationLineItem]] = relationship(
        back_populates="quotation", cascade="all, delete-orphan"
    )


class QuotationLineItem(Base):
    __tablename__ = "quotation_line_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    quotation_id: Mapped[int] = mapped_column(ForeignKey("quotations.id", ondelete="CASCADE"))
    description: Mapped[str] = mapped_column(String)
    matched_product_name: Mapped[str | None] = mapped_column(String, nullable=True)
    quantity: Mapped[float] = mapped_column(Float, default=0.0)
    unit_price: Mapped[float | None] = mapped_column(Float, nullable=True)
    labour_cost: Mapped[float | None] = mapped_column(Float, nullable=True)
    line_total: Mapped[float | None] = mapped_column(Float, nullable=True)
    matched: Mapped[bool] = mapped_column(Boolean, default=False)
    match_confidence: Mapped[float] = mapped_column(Float, default=0.0)

    quotation: Mapped[Quotation] = relationship(back_populates="line_items")
