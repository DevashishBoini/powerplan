"""Customer update templates (English), by status and A/B tone."""
from __future__ import annotations

from datetime import date, timedelta


def _items(items: list[dict]) -> str:
    return ", ".join(f"{i.get('qty', '')} {i.get('unit', '')} {i.get('name', '')}".strip() for i in items) or "order"


def alt_date(due: str) -> str:
    try:
        return (date.fromisoformat(due) + timedelta(days=1)).isoformat()
    except (TypeError, ValueError):
        return "tomorrow"


def render(order: dict, tone: str) -> str:
    ctx = {
        "name": order["customer_name"],
        "items": _items(order["items"]),
        "date": order["due_date"],
        "time": order.get("due_time") or "the agreed time",
        "alt_date": alt_date(order["due_date"]),
    }
    status = order["status"]
    if status == "waitlisted":
        t = "Hi {name}, we're fully booked right now. You're on our waitlist and we'll confirm soon."
    elif status == "at_risk" and tone == "discount_offer":
        t = "Hi {name}, festive rush! Your {items} can be ready on {alt_date} — and we'll take 10% off for waiting."
    elif status == "at_risk":
        t = "Hi {name}, we're very sorry — due to festive demand, your {items} may be late. Can we deliver on {alt_date}?"
    else:
        t = "Hi {name}, your {items} will be ready on {date} at {time}. Happy Diwali!"
    return t.format(**ctx)
