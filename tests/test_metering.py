import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "src"))

from property_billing import EventKind, UsageEvent, billable_units


def test_maintenance_request_becomes_one_customer_unit():
    event = UsageEvent("customer-42", "building-7", "maint-1001", EventKind.MAINTENANCE_REQUEST)

    assert billable_units(event) == {
        "customer_id": "customer-42",
        "property_id": "building-7",
        "event_id": "maint-1001",
        "unit": "maintenance_request",
        "quantity": 1,
    }
