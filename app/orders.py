"""SQLite storage plus capacity / risk logic."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import date, datetime, timedelta

SCHEMA = """
CREATE TABLE IF NOT EXISTS orders (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  vendor_id TEXT, customer_name TEXT, items_json TEXT, units REAL,
  due_date TEXT, due_time TEXT, customer_language TEXT, transcript TEXT,
  status TEXT, variant TEXT, audio_url TEXT, accepted INTEGER DEFAULT 0,
  created_at TEXT
);
"""


def conn() -> sqlite3.Connection:
    c = sqlite3.connect(os.getenv("DB_PATH", "./powerplan.db"), check_same_thread=False)
    c.row_factory = sqlite3.Row
    c.executescript(SCHEMA)
    return c


def compute_units(items: list[dict]) -> float:
    """1 kg = 1 unit, 1 hamper/piece = 1 unit, catering = people / 10."""
    total = 0.0
    for it in items or []:
        try:
            qty = float(it.get("qty") or 0)
        except (TypeError, ValueError):
            qty = 0
        unit = str(it.get("unit") or "").lower()
        total += qty / 10 if unit in ("people", "person", "pax", "log") else qty
    return round(total, 2)


def create_order(vendor_id: str, data: dict, transcript: str, flags: dict) -> int:
    items = data.get("items") or []
    due = data.get("due_date") or (date.today() + timedelta(days=1)).isoformat()
    status = "waitlisted" if flags["waitlist_mode"] else "confirmed"  # waitlist is sticky
    with conn() as c:
        cur = c.execute(
            "INSERT INTO orders(vendor_id,customer_name,items_json,units,due_date,due_time,"
            "customer_language,transcript,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                vendor_id,
                data.get("customer_name") or "Customer",
                json.dumps(items, ensure_ascii=False),
                compute_units(items),
                due,
                data.get("due_time"),
                data.get("customer_language") or "hi-IN",
                transcript,
                status,
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
        return cur.lastrowid


def _past_cutoff(created_at: str, due_date: str, cutoff: str) -> bool:
    created = datetime.fromisoformat(created_at)
    try:
        due = date.fromisoformat(due_date)
    except ValueError:
        return False
    soon = due <= created.date() + timedelta(days=1)
    return soon and created.strftime("%H:%M") > cutoff


def board(vendor_id: str, flags: dict) -> dict:
    """Recompute statuses with *current* flag values on every call."""
    cap = flags["daily_capacity"]
    with conn() as c:
        rows = [dict(r) for r in c.execute(
            "SELECT * FROM orders WHERE vendor_id=? ORDER BY created_at, id", (vendor_id,))]
        load: dict[str, float] = {}
        for r in rows:
            r["items"] = json.loads(r.pop("items_json"))
            if r["status"] == "waitlisted":
                continue
            day = r["due_date"]
            if load.get(day, 0) + r["units"] > cap:
                new = "at_risk"
            elif _past_cutoff(r["created_at"], day, flags["order_cutoff_time"]):
                new = "at_risk"
            else:
                new = "confirmed"
            load[day] = load.get(day, 0) + r["units"]
            if new != r["status"]:
                c.execute("UPDATE orders SET status=? WHERE id=?", (new, r["id"]))
                r["status"] = new
    days = [
        {"date": d, "load": round(u, 2), "capacity": cap, "pct": round(100 * u / cap) if cap else 0}
        for d, u in sorted(load.items())
    ]
    return {"orders": rows[::-1], "days": days}


def get_order(order_id: int) -> dict | None:
    with conn() as c:
        r = c.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["items"] = json.loads(d.pop("items_json"))
    return d


def update_order(order_id: int, **fields) -> None:
    sets = ",".join(f"{k}=?" for k in fields)
    with conn() as c:
        c.execute(f"UPDATE orders SET {sets} WHERE id=?", (*fields.values(), order_id))


def experiments() -> dict:
    with conn() as c:
        rows = c.execute(
            "SELECT variant, COUNT(*) n, SUM(accepted) acc FROM orders "
            "WHERE variant IS NOT NULL GROUP BY variant").fetchall()
    return {r["variant"]: {"sent": r["n"], "accepted": r["acc"] or 0} for r in rows}
