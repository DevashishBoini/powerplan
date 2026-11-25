"""Seed a few demo orders (no Sarvam needed).  python scripts/seed.py"""
import os
import sys
from datetime import date, timedelta

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from dotenv import load_dotenv  # noqa: E402

load_dotenv()
from app import flags, orders  # noqa: E402

V = os.getenv("VENDOR_ID", "sharma-sweets")
fri = (date.today() + timedelta(days=2)).isoformat()
demo = [
    ("Sharma ji", [{"name": "kaju katli", "qty": 2, "unit": "kg"}], fri, "18:00", "hi-IN"),
    ("Anita", [{"name": "gift hamper", "qty": 3, "unit": "hamper"}], fri, "12:00", "kn-IN"),
    ("Rahul", [{"name": "veg catering", "qty": 50, "unit": "people"}], fri, "13:00", "hi-IN"),
]
f = flags.vendor_flags(V)
for name, items, d, t, lang in demo:
    orders.create_order(V, {"customer_name": name, "items": items, "due_date": d, "due_time": t,
                            "customer_language": lang}, "(seeded)", f)
print("seeded", len(demo), "orders")
