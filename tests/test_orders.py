import pytest

from app import flags, messages, orders


@pytest.fixture(autouse=True)
def fresh_db(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.delenv("FLAGSMITH_ENV_KEY", raising=False)
    flags._overrides.clear()
    flags._cache.clear()


def mk(units, day="2030-01-01", unit="kg"):
    return {"items": [{"name": "x", "qty": units, "unit": unit}], "due_date": day, "customer_name": "A"}


def statuses(f):
    return {o["id"]: o["status"] for o in orders.board("v", f)["orders"]}


def test_units_catering_is_people_over_ten():
    assert orders.compute_units([{"qty": 50, "unit": "people"}]) == 5


def test_over_capacity_flags_at_risk_and_flag_change_reflects():
    f = flags.vendor_flags("v")
    orders.create_order("v", mk(15), "t", f)
    orders.create_order("v", mk(10), "t", f)
    assert statuses(f) == {1: "confirmed", 2: "at_risk"}
    flags.set_override("daily_capacity", 100)
    assert set(statuses(flags.vendor_flags("v")).values()) == {"confirmed"}


def test_waitlist_mode_is_sticky_for_new_orders():
    flags.set_override("waitlist_mode", True)
    orders.create_order("v", mk(1), "t", flags.vendor_flags("v"))
    flags.set_override("waitlist_mode", False)
    assert statuses(flags.vendor_flags("v")) == {1: "waitlisted"}


def test_caterer_segment_capacity_fallback():
    assert flags.vendor_flags("v", "caterer")["daily_capacity"] == flags.CATERER_CAPACITY


def test_message_tones():
    o = {"customer_name": "A", "items": [{"qty": 1, "unit": "kg", "name": "ladoo"}],
         "due_date": "2030-01-01", "due_time": None, "status": "at_risk"}
    assert "10% off" in messages.render(o, "discount_offer")
    assert "sorry" in messages.render(o, "apologetic")
    assert "waitlist" in messages.render({**o, "status": "waitlisted"}, "apologetic")
