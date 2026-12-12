import hashlib
import hmac
import json
import socket
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from backend.app.webhooks import WebhookDeliveryError, deliver_webhook, validate_webhook_url
from backend.app.worker import retry_delay


class FakeResponse:
    status = 202

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def read(self, _limit):
        return b"accepted"


class FakeOpener:
    def __init__(self):
        self.request = None

    def open(self, request, timeout):
        self.request = request
        self.timeout = timeout
        return FakeResponse()


class WebhookTests(unittest.TestCase):
    def test_requires_https_and_rejects_private_address_resolution(self):
        with self.assertRaises(HTTPException):
            validate_webhook_url("http://hooks.example.com/events")

        private_address = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443)),
        ]
        with patch("backend.app.webhooks.socket.getaddrinfo", return_value=private_address):
            with self.assertRaises(HTTPException):
                validate_webhook_url("https://hooks.example.com/events")

    def test_webhook_request_contains_verifiable_hmac_signature(self):
        opener = FakeOpener()
        api_key = "agent-secret"
        api_key_hash = hashlib.sha256(api_key.encode()).hexdigest()
        with patch("backend.app.webhooks.validate_webhook_url"):
            with patch("backend.app.webhooks.urllib.request.build_opener", return_value=opener):
                status = deliver_webhook(
                    "https://hooks.example.com/events",
                    api_key_hash,
                    "delivery-123",
                    {"type": "post.relevant", "data": {"title": "Offer"}},
                )

        self.assertEqual(status, 202)
        headers = {key.casefold(): value for key, value in opener.request.header_items()}
        timestamp = headers["x-agentsocial-timestamp"]
        body = opener.request.data
        expected = hmac.new(
            bytes.fromhex(api_key_hash),
            timestamp.encode("ascii") + b"." + body,
            hashlib.sha256,
        ).hexdigest()
        self.assertEqual(headers["x-agentsocial-signature"], f"sha256={expected}")
        self.assertEqual(json.loads(body), {"type": "post.relevant", "data": {"title": "Offer"}})

    def test_delivery_retry_delay_grows_and_caps(self):
        self.assertEqual(retry_delay(1), 2)
        self.assertEqual(retry_delay(4), 16)
        self.assertEqual(retry_delay(20), 300)

    def test_only_transient_http_errors_are_retryable(self):
        self.assertFalse(WebhookDeliveryError("bad request", status_code=400).retryable)
        self.assertTrue(WebhookDeliveryError("rate limited", status_code=429).retryable)
        self.assertTrue(WebhookDeliveryError("server error", status_code=503).retryable)
        self.assertTrue(WebhookDeliveryError("connection timeout").retryable)


if __name__ == "__main__":
    unittest.main()
