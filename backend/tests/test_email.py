"""Email backends and the email/reset settings rules (no database, no network)."""

import email
from email import policy
from pathlib import Path
from typing import ClassVar

import pytest
from pydantic import ValidationError

from app.auth.emails import password_reset_message, reset_url
from app.auth.service import ResetLink
from app.auth.tokens import utcnow
from app.core import email as email_module
from app.core.email import EmailUnavailable, send_email, send_quietly
from tests.conftest import make_settings

TOKEN = "tok_" + "A" * 40
PROD = {"app_env": "production", "database_url": "postgresql://u:p@db/x", "jwt_secret": "s" * 40}


def link() -> ResetLink:
    return ResetLink("fan@example.com", TOKEN, utcnow())


def test_reset_link_puts_the_token_in_the_fragment() -> None:
    settings = make_settings(public_site_url="https://atlas.example/")
    assert reset_url(settings, TOKEN) == f"https://atlas.example/reset-password#token={TOKEN}"


def test_file_backend_writes_an_eml_and_logs_no_content(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level("DEBUG")
    settings = make_settings(
        email_backend="file", email_from="Atlas <no-reply@example.test>", email_outbox_dir=tmp_path
    )
    send_email(settings, password_reset_message(settings, link()), "password_reset")
    [path] = list(tmp_path.glob("*.eml"))
    message = email.message_from_bytes(path.read_bytes(), policy=policy.default)
    assert message["To"] == "fan@example.com" and message["From"].addresses[0].username
    assert TOKEN in message.get_body(("plain",)).get_content()
    assert TOKEN in message.get_body(("html",)).get_content()
    assert all(TOKEN not in r.getMessage() for r in caplog.records)


def test_disabled_backend_refuses_and_quiet_sending_never_raises(
    caplog: pytest.LogCaptureFixture,
) -> None:
    settings = make_settings()
    assert settings.email_backend == "disabled"
    message = password_reset_message(settings, link())
    with pytest.raises(EmailUnavailable):
        send_email(settings, message, "password_reset")
    send_quietly(settings, message, "password_reset")
    assert "EmailUnavailable" in caplog.text and TOKEN not in caplog.text


class FakeSMTP:
    instances: ClassVar[list["FakeSMTP"]] = []

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port, self.calls = host, port, []
        FakeSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.calls.append("quit")

    def starttls(self, context=None):
        self.calls.append("starttls")

    def login(self, user, password):
        self.calls.append(("login", user, password))

    def send_message(self, message):
        self.calls.append(("send", message["To"]))


@pytest.mark.parametrize(("security", "factory"), [("starttls", "SMTP"), ("ssl", "SMTP_SSL")])
def test_smtp_backend_uses_tls_and_credentials(monkeypatch, security: str, factory: str) -> None:
    FakeSMTP.instances.clear()
    monkeypatch.setattr(email_module.smtplib, factory, FakeSMTP)
    settings = make_settings(
        email_backend="smtp",
        email_from="Atlas <no-reply@example.test>",
        smtp_host="smtp.example.test",
        smtp_port=465 if security == "ssl" else 587,
        smtp_security=security,
        smtp_username="apikey",
        smtp_password="not-a-real-secret",
    )
    send_email(settings, password_reset_message(settings, link()), "password_reset")
    [smtp] = FakeSMTP.instances
    assert smtp.host == "smtp.example.test"
    assert ("login", "apikey", "not-a-real-secret") in smtp.calls
    assert ("send", "fan@example.com") in smtp.calls
    assert ("starttls" in smtp.calls) == (security == "starttls")


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"email_backend": "file"}, "EMAIL_FROM is required"),
        ({"email_backend": "smtp", "email_from": "a@b.c"}, "requires SMTP_HOST"),
        ({**PROD, "email_backend": "file", "email_from": "a@b.c"}, "development only"),
        (
            {
                **PROD,
                "email_backend": "smtp",
                "email_from": "a@b.c",
                "smtp_host": "h",
                "smtp_username": "u",
                "smtp_password": "p",
            },
            "PUBLIC_SITE_URL must use https",
        ),
        ({"public_site_url": "javascript:alert(1)"}, "PUBLIC_SITE_URL must be"),
        ({"public_site_url": "https://a.example/x?y=1"}, "PUBLIC_SITE_URL must be"),
    ],
)
def test_email_settings_are_validated(overrides: dict, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        make_settings(**overrides)


def test_production_allows_reset_disabled_or_smtp_over_https() -> None:
    assert make_settings(**PROD).email_backend == "disabled"
    settings = make_settings(
        **PROD,
        email_backend="smtp",
        email_from="Atlas <no-reply@atlas.example>",
        smtp_host="smtp.example",
        smtp_username="u",
        smtp_password="p",
        public_site_url="https://atlas.example",
    )
    assert "p" not in repr(settings.smtp_password)
