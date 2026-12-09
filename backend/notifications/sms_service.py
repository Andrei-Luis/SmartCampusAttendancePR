from dataclasses import dataclass

import requests

from backend.config import Config


QUEUED = "queued"
FAILED = "failed"
UNKNOWN = "unknown"
_USE_CONFIG = object()


@dataclass(frozen=True)
class SmsSendResult:
    status: str
    error_code: str | None = None
    batch_id: str | None = None


def send_textbee_sms(
    recipient,
    message,
    idempotency_key,
    *,
    post=None,
    api_key=None,
    device_id=_USE_CONFIG,
    base_url=None,
    timeout=10,
):

    api_key = Config.TEXTBEE_API_KEY if api_key is None else api_key
    device_id = Config.TEXTBEE_DEVICE_ID if device_id is _USE_CONFIG else device_id
    base_url = Config.TEXTBEE_BASE_URL if base_url is None else base_url

    recipient = str(recipient or "").strip()
    if not recipient:
        return SmsSendResult(FAILED, "missing_phone")
    if not api_key:
        return SmsSendResult(FAILED, "missing_api_key")
    if not isinstance(idempotency_key, str) or not idempotency_key:
        return SmsSendResult(FAILED, "missing_idempotency_key")

    payload = {"recipients": [recipient], "message": message}
    if device_id:
        payload["deviceId"] = device_id
    headers = {
        "x-api-key": api_key,
        "Content-Type": "application/json",
        "Idempotency-Key": idempotency_key,
    }
    endpoint = f"{base_url.rstrip('/')}/gateway/send-sms"

    try:
        response = (post or requests.post)(
            endpoint,
            headers=headers,
            json=payload,
            timeout=timeout,
        )
    except requests.RequestException:
        return SmsSendResult(UNKNOWN, "network_error")

    status_code = getattr(response, "status_code", None)
    if status_code == 429:
        return SmsSendResult(FAILED, "http_429")
    if status_code == 503:
        return SmsSendResult(FAILED, "http_503")
    if status_code in (408, 409) or (isinstance(status_code, int) and status_code >= 500):
        return SmsSendResult(UNKNOWN, f"http_{status_code}")
    if not isinstance(status_code, int) or status_code < 200 or status_code >= 300:
        code = f"http_{status_code}" if isinstance(status_code, int) else "invalid_http_response"
        return SmsSendResult(FAILED, code)

    try:
        body = response.json()
        data = body.get("data") if isinstance(body, dict) else None
    except (ValueError, AttributeError):
        return SmsSendResult(UNKNOWN, "invalid_api_response")

    if not isinstance(data, dict) or data.get("success") is not True:
        return SmsSendResult(UNKNOWN, "invalid_api_response")
    batch_id = data.get("smsBatchId")
    if not isinstance(batch_id, str) or not batch_id.strip():
        return SmsSendResult(UNKNOWN, "invalid_api_response")
    return SmsSendResult(QUEUED, batch_id=batch_id)
