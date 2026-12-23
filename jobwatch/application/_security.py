"""Pure(ish) crypto/token helpers shared by the auth use cases.

Stdlib + domain Protocol typing only — no db/network/framework imports, so
this module stays safe for every use case to depend on. `create_session`
and `new_email_token` take their repo as a parameter rather than storing
it, so they're reusable one-liners for any use case that needs "start a
session for this user" / "issue a confirm-or-reset token" without every
use case re-deriving the hash/expiry bookkeeping.

jobwatch/auth.py re-exports the password/token-shape helpers (hash_password,
verify_password, needs_rehash, dummy_verify, check_invite, generate_user_id,
generate_ntfy_topic, new_action_token) so existing `auth.hash_password(...)`
call sites keep working unchanged; auth.py's own session/email-token/
rate-limit functions are untouched and still talk to db.py directly.
"""
import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError

from ..domain.repositories import EmailTokenRepo, SessionRepo

_ph = PasswordHasher()
# burn one hash so unknown-email logins take the same time as real ones
_DUMMY_HASH = _ph.hash("dummy-timing-pad")


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        _ph.verify(password_hash, password)
        return True
    except VerifyMismatchError:
        return False
    except Exception:
        return False


def needs_rehash(password_hash: str) -> bool:
    try:
        return _ph.check_needs_rehash(password_hash)
    except Exception:
        return False


def dummy_verify() -> None:
    try:
        _ph.verify(_DUMMY_HASH, "wrong")
    except VerifyMismatchError:
        pass


def check_invite(code: str, expected: str) -> bool:
    """Constant-time compare against the configured invite code. `expected`
    is injected by the caller (SignUp use case, from container.config) —
    this module never reads config/env itself."""
    return bool(expected) and secrets.compare_digest(code.strip(), expected)


def sha256(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def utc_in(**kw) -> str:
    """sqlite datetime('now') is UTC; keep comparisons in the same clock."""
    return (datetime.now(timezone.utc) + timedelta(**kw)).strftime("%Y-%m-%d %H:%M:%S")


def generate_raw_token() -> str:
    return secrets.token_urlsafe(32)


def create_session(sessions: SessionRepo, user_id: str, ttl_days: int) -> str:
    """Generate a session token and persist its hash; returns the raw
    (unhashed) value the caller sets as the cookie."""
    raw = generate_raw_token()
    sessions.create_session(sha256(raw), user_id, utc_in(days=ttl_days))
    return raw


def new_email_token(email_tokens: EmailTokenRepo, user_id: str, purpose: str) -> str:
    """Generate a confirm/reset token and persist its hash; returns the raw
    value the caller emails out. Confirm tokens live 24h, everything else 1h."""
    raw = generate_raw_token()
    hours = 24 if purpose == "confirm" else 1
    email_tokens.create_email_token(sha256(raw), user_id, purpose, utc_in(hours=hours))
    return raw


def generate_user_id() -> str:
    return secrets.token_hex(8)


def generate_ntfy_topic(user_id: str) -> str:
    return f"jw-{user_id}-{secrets.token_urlsafe(12)}"


def new_action_token(user_id: str) -> str:
    return f"{user_id}.{secrets.token_urlsafe(24)}"
