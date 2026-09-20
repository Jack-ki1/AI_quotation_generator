"""Loads data/seed_products.json and data/seed_zones.json into the database.
Safe to re-run: it upserts by unique name/sku.

Usage:
    python -m app.seed
"""

import json
from pathlib import Path

from .database import SessionLocal, init_db
from .models import Product, ServiceZone

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def run():
    init_db()
    db = SessionLocal()
    try:
        products = json.loads((DATA_DIR / "seed_products.json").read_text())
        for p in products:
            existing = db.query(Product).filter(Product.sku == p["sku"]).first()
            if existing:
                for k, v in p.items():
                    setattr(existing, k, v)
            else:
                db.add(Product(**p))

        zones = json.loads((DATA_DIR / "seed_zones.json").read_text())
        for z in zones:
            existing = db.query(ServiceZone).filter(ServiceZone.name == z["name"]).first()
            if existing:
                for k, v in z.items():
                    setattr(existing, k, v)
            else:
                db.add(ServiceZone(**z))

        db.commit()
        print(f"Seeded {len(products)} products and {len(zones)} service zones.")
    finally:
        db.close()


if __name__ == "__main__":
    run()
