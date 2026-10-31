"""Outgoing email (password-reset links).

Backends, chosen with ``EMAIL_BACKEND``:

- ``disabled``: nothing is sent; features that need email answer 503 ``email_unavailable``.
- ``file``: development only. Each message is written as an ``.eml`` file to
  ``EMAIL_OUTBOX_DIR`` (gitignored ``data/processed/outbox``) so the flow can be tested without
  an email provider.
- ``smtp``: any provider's SMTP relay (TLS required: STARTTLS or implicit SSL).

Message bodies contain single-use secrets, so they are never logged; log lines name only the
message kind and a request-independent message ID.
"""

import logging
import smtplib
import ssl
import uuid
from datetime import UTC, datetime
from email.message import EmailMessage
from email.utils import format_datetime, make_msgid

from app.core.config import Settings

logger = logging.getLogger(__name__)


class EmailUnavailable(Exception):
    """Email delivery is not configured (EMAIL_BACKEND=disabled)."""


def email_enabled(settings: Settings) -> bool:
    return settings.email_backend != "disabled"


def build_message(settings: Settings, to: str, subject: str, text: str, html: str) -> EmailMessage:
    message = EmailMessage()
    message["From"] = settings.email_from or "Cricket Atlas <no-reply@localhost>"
    message["To"] = to
    message["Subject"] = subject
    message["Date"] = format_datetime(datetime.now(UTC))
    message["Message-ID"] = make_msgid(domain="cricket-atlas.local")
    message.set_content(text)
    message.add_alternative(html, subtype="html")
    return message


def send_email(settings: Settings, message: EmailMessage, kind: str) -> None:
    """Deliver ``message``. Raises on failure; callers decide whether to surface it."""
    backend = settings.email_backend
    if backend == "disabled":
        raise EmailUnavailable("email delivery is not configured")
    if backend == "file":
        directory = settings.email_outbox_dir
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / f"{datetime.now(UTC):%Y%m%dT%H%M%S}-{kind}-{uuid.uuid4().hex[:8]}.eml"
        path.write_bytes(bytes(message))
        logger.info("Wrote %s email to the development outbox (%s)", kind, path.name)
        return
    context = ssl.create_default_context()
    password = settings.smtp_password.get_secret_value() if settings.smtp_password else ""
    if settings.smtp_security == "ssl":
        server: smtplib.SMTP = smtplib.SMTP_SSL(
            settings.smtp_host or "",
            settings.smtp_port,
            timeout=settings.smtp_timeout_seconds,
            context=context,
        )
    else:
        server = smtplib.SMTP(
            settings.smtp_host or "", settings.smtp_port, timeout=settings.smtp_timeout_seconds
        )
    with server:
        if settings.smtp_security == "starttls":
            server.starttls(context=context)
        server.login(settings.smtp_username or "", password)
        server.send_message(message)
    logger.info("Sent %s email %s via SMTP", kind, message["Message-ID"])


def send_quietly(settings: Settings, message: EmailMessage, kind: str) -> None:
    """For background tasks: delivery problems are logged (without content), never raised."""
    try:
        send_email(settings, message, kind)
    except Exception as exc:
        logger.error("Could not send %s email: %s", kind, type(exc).__name__)
