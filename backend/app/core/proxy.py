"""Only accept API traffic that came through the trusted frontend proxy (when configured).

With ``TRUSTED_PROXY_SECRET`` set, every request under ``/api`` must carry
``X-Origin-Secret: <secret>`` (compared in constant time). The frontend's proxy adds it to every
request it forwards; browsers and other clients calling the API host directly get 403. Health
checks (``/health``, ``/health/ready``) stay open for the hosting platform.
"""

import hmac

from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.errors import error_body_json

ORIGIN_SECRET_HEADER = "x-origin-secret"  # noqa: S105 - a header name, not a secret


class TrustedProxyMiddleware:
    def __init__(self, app: ASGIApp, secret: str) -> None:
        self.app = app
        self.secret = secret.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or not scope["path"].startswith("/api"):
            await self.app(scope, receive, send)
            return
        supplied = b""
        for name, value in scope["headers"]:
            if name == ORIGIN_SECRET_HEADER.encode():
                supplied = value
                break
        if hmac.compare_digest(supplied, self.secret):
            scope.setdefault("state", {})["via_trusted_proxy"] = True
            await self.app(scope, receive, send)
            return
        body = error_body_json(
            scope,
            "direct_access_forbidden",
            "Use the website address; the API is only served through it.",
        )
        await send(
            {
                "type": "http.response.start",
                "status": 403,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
