from __future__ import annotations

import logging
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from . import __version__
from .config import get_settings
from .database import SessionLocal, get_db, init_db
from .extraction import extract_requirements
from .llm_client import LLMClient
from .models import Product, Quotation, QuotationLineItem
from .notify import send_quotation
from .pdf_generator import render_quotation_pdf, unique_quote_number
from .pricing import build_quote
from .schemas import HealthResponse, LineItemOut, QuoteRequest, QuoteResponse

# ---------------------------------------------------------------------------
# Logging — structlog if available, else stdlib
# ---------------------------------------------------------------------------
try:
    import structlog  # type: ignore

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.JSONRenderer(),
        ]
    )
    logger = structlog.get_logger("quotation_generator")
except ImportError:
    logger = logging.getLogger("quotation_generator")

_settings = get_settings()

# Module-level handle so tests can inject a fake LLM.
_llm: LLMClient | None = None

# Rate limiting (optional — degrades gracefully if slowapi not installed)
try:
    from slowapi import Limiter  # type: ignore
    from slowapi.errors import RateLimitExceeded  # type: ignore
    from slowapi.middleware import SlowAPIMiddleware  # type: ignore
    from slowapi.util import get_remote_address  # type: ignore

    limiter = Limiter(
        key_func=get_remote_address, default_limits=[f"{_settings.rate_limit_per_minute}/minute"]
    )
    _has_limiter = True
except ImportError:
    limiter = None  # type: ignore
    _has_limiter = False


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        if db.query(Product).count() == 0:
            from . import seed

            seed.run()
    finally:
        db.close()

    global _llm
    _llm = None
    try:
        _llm = LLMClient()
        logging.getLogger("quotation_generator").info(
            "LLM client ready (provider=%s)", _llm.provider
        )
    except (RuntimeError, ValueError) as e:
        logging.getLogger("quotation_generator").warning("LLM client not configured: %s", e)
    yield


app = FastAPI(
    title="AI Quotation Generator",
    version=__version__,
    description=(
        "Turns a free-text customer request into a priced, branded PDF quotation. "
        "Prices always come from the database, never from the LLM."
    ),
    lifespan=lifespan,
    contact={"name": "Nexus CCTV & Security Ltd", "email": _settings.business_email},
    license_info={"name": "MIT"},
)

# ---- CORS ----
origins = (
    [o.strip() for o in _settings.cors_origins.split(",")]
    if _settings.cors_origins != "*"
    else ["*"]
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

if _has_limiter:
    from fastapi.responses import JSONResponse

    app.state.limiter = limiter  # type: ignore
    app.add_middleware(SlowAPIMiddleware)  # type: ignore

    @app.exception_handler(RateLimitExceeded)  # type: ignore
    async def rate_limit_exceeded_handler(request: Request, exc):  # type: ignore
        return JSONResponse(
            status_code=429, content={"detail": "Rate limit exceeded. Try again shortly."}
        )


# ---- Request timing middleware ----
@app.middleware("http")
async def add_process_time_header(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    response.headers["X-Process-Time"] = f"{time.perf_counter() - start:.4f}s"
    response.headers["X-App-Version"] = __version__
    return response


# ---- Frontend (Tailwind SPA) ----
STATIC_DIR = Path(__file__).resolve().parent.parent / "static"
FRONTEND_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"
FRONTEND_SRC = Path(__file__).resolve().parent.parent / "frontend"
FRONTEND_INDEX = None
for cand in [FRONTEND_DIR / "index.html", FRONTEND_SRC / "index.html", STATIC_DIR / "index.html"]:
    if cand.exists():
        FRONTEND_INDEX = cand
        break
# Serve frontend assets
for _dir in [FRONTEND_DIR, STATIC_DIR]:
    if _dir.exists():
        try:
            app.mount("/static", StaticFiles(directory=str(_dir)), name="static")
        except Exception:
            pass
        break
if FRONTEND_SRC.exists():
    try:
        app.mount("/frontend", StaticFiles(directory=str(FRONTEND_SRC), html=True), name="frontend")
    except Exception:
        pass


def get_llm() -> LLMClient:
    global _llm
    if _llm is None:
        try:
            _llm = LLMClient()
        except (RuntimeError, ValueError) as e:
            raise HTTPException(
                status_code=503,
                detail=(
                    "LLM provider is not configured on the server. Set "
                    "LLM_PROVIDER and the matching API key in the environment "
                    f"(e.g. OPENAI_API_KEY), then restart. ({e})"
                ),
            ) from e
    return _llm


# ------------------------------------------------------------------
# Routes
# ------------------------------------------------------------------


@app.get("/health", response_model=HealthResponse, tags=["system"])
def health():
    s = get_settings()
    return {
        "status": "ok",
        "provider": s.llm_provider,
        "llm_configured": _llm is not None,
        "version": __version__,
        "environment": s.app_env,
    }


@app.get("/", tags=["system"], include_in_schema=False)
def root(request: Request):
    # Serve the SPA for browsers, JSON for API clients
    accept = request.headers.get("accept", "")
    if "text/html" in accept and FRONTEND_INDEX and FRONTEND_INDEX.exists():
        return FileResponse(str(FRONTEND_INDEX), media_type="text/html")
    return {
        "name": "AI Quotation Generator",
        "version": __version__,
        "docs": "/docs",
        "health": "/health",
        "frontend": "/frontend/" if FRONTEND_SRC.exists() else None,
    }


@app.get("/app", tags=["system"], include_in_schema=False)
def app_entry():
    if FRONTEND_INDEX and FRONTEND_INDEX.exists():
        return FileResponse(str(FRONTEND_INDEX), media_type="text/html")
    raise HTTPException(status_code=404, detail="Frontend not built")


def _generate_and_persist(req: QuoteRequest, db: Session, llm: LLMClient) -> QuoteResponse:
    extracted = extract_requirements(llm, req.customer_message)
    if not extracted.get("items"):
        raise HTTPException(
            status_code=422,
            detail="Could not identify any products/services in the message. "
            "Try being specific, e.g. '6 CCTV cameras installed in Rongai'.",
        )
    calc = build_quote(db, extracted["items"], extracted.get("location", "") or "")
    quote_number = unique_quote_number(
        lambda qn: db.query(Quotation).filter(Quotation.quote_number == qn).first() is not None
    )
    pdf_path = render_quotation_pdf(
        calc,
        quote_number=quote_number,
        customer_name=extracted.get("customer_name") or "",
        customer_contact=req.customer_contact,
    )
    quotation = Quotation(
        quote_number=quote_number,
        customer_name=extracted.get("customer_name") or None,
        customer_contact=req.customer_contact,
        raw_request=req.customer_message,
        zone_name=calc.zone_name,
        materials_total=calc.materials_total,
        labour_total=calc.labour_total,
        tax_total=calc.tax_total,
        grand_total=calc.grand_total,
        currency=get_settings().currency,
        has_unmatched_items=calc.has_unmatched_items,
        pdf_path=str(pdf_path),
    )
    try:
        db.add(quotation)
        db.commit()
        db.refresh(quotation)
        for li in calc.line_items:
            db.add(
                QuotationLineItem(
                    quotation_id=quotation.id,
                    description=li.description,
                    matched_product_name=li.matched_product_name,
                    quantity=li.quantity,
                    unit_price=li.unit_price,
                    labour_cost=li.labour_cost,
                    line_total=li.line_total,
                    matched=li.matched,
                    match_confidence=li.match_confidence,
                )
            )
        db.commit()
    except SQLAlchemyError as e:
        db.rollback()
        logging.getLogger("quotation_generator").exception(
            "Failed to persist quotation %s", quote_number
        )
        raise HTTPException(status_code=500, detail="Could not save the quotation.") from e

    try:
        send_quotation(req.customer_contact, req.channel, pdf_path, quote_number)
    except Exception:
        logging.getLogger("quotation_generator").exception(
            "Delivery of quotation %s failed (quote still saved)", quote_number
        )

    return QuoteResponse(
        quote_number=quote_number,
        zone_name=calc.zone_name,
        zone_matched=calc.zone_matched,
        materials_total=calc.materials_total,
        labour_total=calc.labour_total,
        subtotal=calc.subtotal,
        tax_total=calc.tax_total,
        grand_total=calc.grand_total,
        currency=get_settings().currency,
        has_unmatched_items=calc.has_unmatched_items,
        line_items=[
            LineItemOut(
                description=li.description,
                matched=li.matched,
                matched_product_name=li.matched_product_name,
                quantity=li.quantity,
                unit_price=li.unit_price,
                labour_cost=li.labour_cost,
                line_total=li.line_total,
            )
            for li in calc.line_items
        ],
        pdf_url=f"/quotations/{quote_number}/pdf",
    )


@app.post("/quote/generate", response_model=QuoteResponse, tags=["quotations"])
def generate_quote(req: QuoteRequest, db: Session = Depends(get_db)):
    llm = get_llm()
    return _generate_and_persist(req, db, llm)


# Versioned alias — modern clients should use /api/v1
@app.post("/api/v1/quote/generate", response_model=QuoteResponse, tags=["quotations"])
def generate_quote_v1(req: QuoteRequest, db: Session = Depends(get_db)):
    llm = get_llm()
    return _generate_and_persist(req, db, llm)


@app.get("/quotations/{quote_number}/pdf", tags=["quotations"])
def download_pdf(quote_number: str, db: Session = Depends(get_db)):
    quotation = db.query(Quotation).filter(Quotation.quote_number == quote_number).first()
    if not quotation or not quotation.pdf_path or not Path(quotation.pdf_path).exists():
        raise HTTPException(status_code=404, detail="Quotation PDF not found")
    return FileResponse(
        quotation.pdf_path, media_type="application/pdf", filename=f"{quote_number}.pdf"
    )


@app.get("/api/v1/quotations/{quote_number}/pdf", tags=["quotations"], include_in_schema=False)
def download_pdf_v1(quote_number: str, db: Session = Depends(get_db)):
    return download_pdf(quote_number, db)


@app.get("/quotations", tags=["quotations"])
def list_quotations(db: Session = Depends(get_db)):
    quotations = db.query(Quotation).order_by(Quotation.id.desc()).all()
    return [
        {
            "quote_number": q.quote_number,
            "customer_contact": q.customer_contact,
            "zone_name": q.zone_name,
            "grand_total": q.grand_total,
            "currency": q.currency,
            "has_unmatched_items": q.has_unmatched_items,
            "created_at": q.created_at.isoformat() if q.created_at else None,
        }
        for q in quotations
    ]


@app.get("/api/v1/quotations", tags=["quotations"], include_in_schema=False)
def list_quotations_v1(db: Session = Depends(get_db)):
    return list_quotations(db)


@app.get("/products", tags=["catalog"])
def list_products(db: Session = Depends(get_db)):
    products = db.query(Product).all()
    return [
        {
            "sku": p.sku,
            "name": p.name,
            "category": p.category,
            "unit": p.unit,
            "unit_price": p.unit_price,
            "labour_cost_per_unit": p.labour_cost_per_unit,
        }
        for p in products
    ]


@app.get("/api/v1/products", tags=["catalog"], include_in_schema=False)
def list_products_v1(db: Session = Depends(get_db)):
    return list_products(db)


def run():
    """Entrypoint for `quotation-generator` console script."""
    import uvicorn

    uvicorn.run("app.main:app", host="0.0.0.0", port=8000, reload=True)
