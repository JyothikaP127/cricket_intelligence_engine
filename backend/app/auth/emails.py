"""Account emails. The reset token goes in the URL fragment (``#token=``): browsers never send
fragments to servers, so the token stays out of web-server, proxy and analytics logs and out of
Referer headers."""

from email.message import EmailMessage
from html import escape

from app.auth.service import ResetLink
from app.core.config import Settings
from app.core.email import build_message


def reset_url(settings: Settings, token: str) -> str:
    return f"{settings.public_site_url}/reset-password#token={token}"


def password_reset_message(settings: Settings, link: ResetLink) -> EmailMessage:
    url = reset_url(settings, link.token)
    minutes = settings.password_reset_token_minutes
    text = (
        "Someone asked to reset the password of your Cricket Atlas account.\n\n"
        f"Open this link within {minutes} minutes to choose a new password:\n{url}\n\n"
        "The link works once. Resetting your password signs you out on every device.\n"
        "If you did not ask for this, ignore this email: your password stays the same.\n"
    )
    html = (
        "<p>Someone asked to reset the password of your Cricket Atlas account.</p>"
        f'<p><a href="{escape(url)}">Choose a new password</a> (valid for {minutes} minutes, '
        "usable once). Resetting your password signs you out on every device.</p>"
        "<p>If you did not ask for this, ignore this email: your password stays the same.</p>"
    )
    return build_message(settings, link.email, "Reset your Cricket Atlas password", text, html)
