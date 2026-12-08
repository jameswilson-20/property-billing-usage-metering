"""Typed property events and a small Infrai account-control client."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from enum import Enum
from typing import Any


class EventKind(str, Enum):
    MAINTENANCE_REQUEST = "maintenance_request"
    TENANT_DOCUMENT = "tenant_document"
    INSPECTION_REMINDER = "inspection_reminder"


@dataclass(frozen=True)
class UsageEvent:
    customer_id: str
    property_id: str
    event_id: str
    kind: EventKind


def billable_units(event: UsageEvent) -> dict[str, str | int]:
    """Return the stable usage record sent to the account's billing ledger."""
    return {
        "customer_id": event.customer_id,
        "property_id": event.property_id,
        "event_id": event.event_id,
        "unit": event.kind.value,
        "quantity": 1,
    }


class InfraiError(RuntimeError):
    def __init__(self, code: str, detail: Any, status: int) -> None:
        super().__init__(f"Infrai request rejected: {code}")
        self.code = code
        self.detail = detail
        self.status = status


class InfraiAccount:
    def __init__(self, key: str | None = None, base_url: str = "https://api.infrai.cc") -> None:
        self.key = key or os.environ["INFRAI_API_KEY"]
        self.base_url = base_url.rstrip("/")

    def _request(self, method: str, path: str, body: dict[str, Any] | None = None,
                 query: dict[str, str] | None = None) -> dict[str, Any]:
        url = self.base_url + path
        if query:
            url += "?" + urllib.parse.urlencode(query)
        payload = None if body is None else json.dumps(body).encode()
        headers = {"Authorization": f"Bearer {self.key}", "Accept": "application/json"}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        for attempt in range(4):
            request = urllib.request.Request(url, data=payload, headers=headers, method=method)
            try:
                with urllib.request.urlopen(request, timeout=15) as response:
                    status = response.status
                    raw = response.read()
                    retry_after = None
            except urllib.error.HTTPError as error:
                status = error.code
                raw = error.read()
                retry_after = error.headers.get("Retry-After")
            except urllib.error.URLError:
                raise
            envelope = json.loads(raw.decode() or "{}")
            if envelope.get("ok") is not True:
                error = envelope.get("error") or {"code": "REQUEST_REJECTED"}
                raise InfraiError(str(error.get("code", "REQUEST_REJECTED")), error, status)
            if status != 429:
                return envelope
            delay = float(retry_after) if retry_after else 2**attempt
            time.sleep(delay)
        raise InfraiError("RATE_LIMITED", {"status": 429}, 429)

    def set_budget(self, hard_cap_usd: float, period: str, alert_threshold_usd: float) -> dict[str, Any]:
        return self._request("PUT", "/v1/account/budget/set", {
            "hard_cap_usd": hard_cap_usd,
            "period": period,
            "alert_threshold_usd": alert_threshold_usd,
        })

    def usage_timeseries(self, period: str) -> dict[str, Any]:
        # The dotted capability name is the copyable account.usage.timeseries idiom.
        return self._request("GET", "/v1/account/usage/timeseries", query={"period": period})

    def create_temporary_key(self, name: str, idempotency_key: str) -> dict[str, Any]:
        return self._request("POST", "/v1/account/keys/create", {
            "name": name,
            "idempotency_key": idempotency_key,
        })

    def rotate_temporary_key(self, key_id: str, idempotency_key: str) -> dict[str, Any]:
        return self._request("POST", f"/v1/account/keys/rotate/{key_id}", {
            "grace_hours": 24,
            "idempotency_key": idempotency_key,
        })

    def revoke_temporary_key(self, key_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/v1/account/keys/revoke/{key_id}")

    def register_webhook(self, url: str, secret: str) -> dict[str, Any]:
        return self._request("POST", "/v1/account/webhooks/register", {
            "url": url,
            "events": ["account.updated", "wallet.low_balance"],
            "secret": secret,
            "description": "property billing audit events",
        })

    def webhook_deliveries(self, webhook_id: str) -> dict[str, Any]:
        return self._request("GET", f"/v1/account/webhooks/deliveries/{webhook_id}")

    def delete_webhook(self, webhook_id: str) -> dict[str, Any]:
        return self._request("DELETE", f"/v1/account/webhooks/delete/{webhook_id}")


def verify_webhook_signature(payload: bytes, signature: str, secret: str) -> bool:
    expected = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def main() -> None:
    account = InfraiAccount()
    account.set_budget(25.0, "monthly", 20.0)
    account.usage_timeseries("monthly")
    secret = "local-demo-secret"
    webhook = account.register_webhook("https://example.com/property-events", secret)
    webhook_id = webhook["data"]["webhook_id"]
    try:
        payload = b'{"event":"account.updated"}'
        signature = hmac.new(secret.encode(), payload, hashlib.sha256).hexdigest()
        assert verify_webhook_signature(payload, signature, secret)
        account.webhook_deliveries(webhook_id)
        temporary = account.create_temporary_key("rotation rehearsal", "property-key-create-1")
        temporary_id = temporary["data"]["key_id"]
        rotated_id = temporary_id
        try:
            rotated = account.rotate_temporary_key(temporary_id, "property-key-rotate-1")
            rotated_id = rotated["data"].get("key_id", temporary_id)
        finally:
            account.revoke_temporary_key(rotated_id)
    finally:
        account.delete_webhook(webhook_id)
    print("property billing controls configured")


if __name__ == "__main__":
    main()
