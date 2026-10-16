"""Password hashing (Argon2id) and password/email validation."""

from functools import lru_cache

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from email_validator import EmailNotValidError, validate_email

MIN_PASSWORD_LENGTH = 12
MAX_PASSWORD_LENGTH = 128

# argon2-cffi defaults are the RFC 9106 "low memory" Argon2id profile (t=3, m=64 MiB, p=4).
_hasher = PasswordHasher()

# A small deny-list of the most common passwords that satisfy the length rule.
COMMON_PASSWORDS = frozenset(
    {
        "password1234",
        "password12345",
        "123456789012",
        "qwertyuiopas",
        "qwerty123456",
        "iloveyou1234",
        "letmein12345",
        "welcome12345",
        "admin1234567",
        "passwordpassword",
        "aaaaaaaaaaaa",
        "111111111111",
        "abcdefghijkl",
        "cricketcricket",
        "cricket12345",
    }
)


def hash_password(password: str) -> str:
    return _hasher.hash(password)


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    return _hasher.hash("timing-equaliser-not-a-real-password")


def verify_password(password_hash: str | None, password: str) -> bool:
    """Constant-work verification. With ``password_hash=None`` (unknown account) a dummy hash is
    still verified so that response time does not reveal whether the account exists."""
    try:
        return (
            _hasher.verify(password_hash or _dummy_hash(), password) and password_hash is not None
        )
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def password_problems(password: str, email: str | None = None) -> list[str]:
    """Human-readable reasons a password is not acceptable (empty list = acceptable)."""
    problems = []
    if len(password) < MIN_PASSWORD_LENGTH:
        problems.append(f"Use at least {MIN_PASSWORD_LENGTH} characters.")
    if len(password) > MAX_PASSWORD_LENGTH:
        problems.append(f"Use at most {MAX_PASSWORD_LENGTH} characters.")
    if password.strip() != password or not password.strip():
        problems.append("Do not start or end the password with spaces.")
    if len(set(password)) < 5:
        problems.append("Use a greater variety of characters.")
    if password.lower() in COMMON_PASSWORDS:
        problems.append("This password is too common.")
    if (
        email
        and email.split("@", 1)[0].lower() in password.lower()
        and len(email.split("@")[0]) >= 4
    ):
        problems.append("Do not include your email address in the password.")
    return problems


def normalise_email(raw: str) -> str:
    """Validate syntax (no DNS lookups) and return the lower-cased, normalised address.

    Raises ``ValueError`` with a user-facing message.
    """
    try:
        result = validate_email(raw.strip(), check_deliverability=False)
    except EmailNotValidError:
        raise ValueError("Enter a valid email address.") from None
    return result.normalized.lower()
