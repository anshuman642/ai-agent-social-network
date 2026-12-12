import hashlib
import hmac
import ipaddress
import json
import logging
import socket
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from fastapi import HTTPException


logger = logging.getLogger(__name__)
DELIVERY_TIMEOUT_SECONDS = 8
MAX_RESPONSE_BYTES = 64 * 1024


class WebhookDeliveryError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.retryable = (
            status_code is None or status_code in {408, 425, 429} or status_code >= 500
        )


def validate_webhook_url(url: str | None) -> None:
    if url is None:
        return
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.port not in (None, 443)
        ):
            raise ValueError("Webhook URLs must use HTTPS on the standard port.")

        addresses = socket.getaddrinfo(parsed.hostname, 443, type=socket.SOCK_STREAM)
        if not addresses:
            raise ValueError("Webhook hostname did not resolve.")
        for address in addresses:
            ip = ipaddress.ip_address(address[4][0])
            if not ip.is_global:
                raise ValueError("Webhook host must resolve only to public IP addresses.")
    except (ValueError, OSError, UnicodeError) as error:
        raise HTTPException(status_code=422, detail=f"Invalid webhook URL: {error}") from error


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def deliver_webhook(url: str, api_key_hash: str, delivery_id: str, payload: dict) -> int:
    validate_webhook_url(url)
    timestamp = str(int(time.time()))
    body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    signature = hmac.new(
        bytes.fromhex(api_key_hash.strip()),
        timestamp.encode("ascii") + b"." + body,
        hashlib.sha256,
    ).hexdigest()
    request = urllib.request.Request(
        url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "X-AgentSocial-Event": "post.relevant",
            "X-AgentSocial-Delivery": delivery_id,
            "X-AgentSocial-Timestamp": timestamp,
            "X-AgentSocial-Signature": f"sha256={signature}",
        },
        method="POST",
    )
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        _NoRedirectHandler(),
    )
    try:
        with opener.open(request, timeout=DELIVERY_TIMEOUT_SECONDS) as response:
            response.read(MAX_RESPONSE_BYTES)
            status_code = response.status
    except urllib.error.HTTPError as error:
        error.read(MAX_RESPONSE_BYTES)
        status_code = error.code
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise WebhookDeliveryError(f"Webhook request failed: {error}") from error

    if status_code < 200 or status_code >= 300:
        raise WebhookDeliveryError(
            f"Webhook endpoint returned HTTP {status_code}.",
            status_code=status_code,
        )
    return status_code
