"""Bound property-research input before parsing and keep responses uncacheable."""

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_INTAKE_REQUEST_BYTES = 2 * 1024 * 1024
MAX_BUY_BOX_REQUEST_BYTES = 16 * 1024
MAX_EVIDENCE_REQUEST_BYTES = 16 * 1024
MAX_REVIEW_REQUEST_BYTES = 16 * 1024
_REVIEW_PREFIXES = ("/property-review", "/v1/property-review")
_EVIDENCE_PREFIXES = ("/property-evidence", "/v1/property-evidence")
_BUY_BOX_PATHS = {"/property-buy-box", "/v1/property-buy-box"}
_PATHS = {
    "/property-intake/preview",
    "/property-intake/commit",
    "/v1/property-intake/preview",
    "/v1/property-intake/commit",
}


class PropertyIntakeBodyLimitMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send):
        path = scope.get("path", "").rstrip("/")
        feature_path = any(
            path == prefix or path.startswith(prefix + "/")
            for prefix in (
                "/property-intake",
                "/v1/property-intake",
                "/property-buy-box",
                "/v1/property-buy-box",
                *_EVIDENCE_PREFIXES,
                *_REVIEW_PREFIXES,
                "/property-brief",
                "/v1/property-brief",
            )
        )
        if scope["type"] != "http" or not feature_path:
            await self.app(scope, receive, send)
            return

        original_send = send

        async def private_send(message: Message):
            if message["type"] == "http.response.start":
                message = dict(message)
                message["headers"] = [
                    (name, value)
                    for name, value in message.get("headers", [])
                    if name.lower() != b"cache-control"
                ] + [(b"cache-control", b"no-store")]
            await original_send(message)

        send = private_send
        is_csv_upload = scope.get("method") == "POST" and path in _PATHS
        is_buy_box_save = scope.get("method") == "PUT" and path in _BUY_BOX_PATHS
        is_evidence_write = scope.get("method") == "POST" and any(
            path.startswith(prefix + "/") for prefix in _EVIDENCE_PREFIXES
        )
        is_review_write = scope.get("method") == "PUT" and any(
            path.startswith(prefix + "/") for prefix in _REVIEW_PREFIXES
        )
        if (
            not is_csv_upload
            and not is_buy_box_save
            and not is_evidence_write
            and not is_review_write
        ):
            await self.app(scope, receive, send)
            return
        maximum = (
            MAX_REVIEW_REQUEST_BYTES
            if is_review_write
            else MAX_EVIDENCE_REQUEST_BYTES
            if is_evidence_write
            else MAX_BUY_BOX_REQUEST_BYTES
            if is_buy_box_save
            else MAX_INTAKE_REQUEST_BYTES
        )

        async def refuse():
            response = JSONResponse(
                {
                    "detail": "Property review request exceeds the 16 KiB limit"
                    if is_review_write
                    else "Property evidence request exceeds the 16 KiB limit"
                    if is_evidence_write
                    else "Property buy box request exceeds the 16 KiB limit"
                    if is_buy_box_save
                    else "Property intake request exceeds the 2 MiB limit"
                },
                status_code=413,
                headers={"Cache-Control": "no-store"},
            )
            await response(scope, receive, send)

        # This is an early refusal only; actual receive bytes are always counted.
        for name, value in scope.get("headers", []):
            if name.lower() == b"content-length":
                try:
                    oversized = int(value) > maximum
                except ValueError:
                    oversized = False
                if oversized:
                    await refuse()
                    return

        body = bytearray()
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] != "http.request":
                continue
            chunk = message.get("body", b"")
            if len(body) + len(chunk) > maximum:
                await refuse()
                return
            body.extend(chunk)
            if not message.get("more_body", False):
                break

        replayed = False

        async def bounded_receive() -> Message:
            nonlocal replayed
            if not replayed:
                replayed = True
                return {"type": "http.request", "body": bytes(body), "more_body": False}
            return await receive()

        await self.app(scope, bounded_receive, send)
