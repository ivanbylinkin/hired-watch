"""Accounts (users table). See db.py facade + domain.repositories.UserRepo."""
from ...domain.entities import User
from ..db import conn


def create_user(user_id: str, email: str, password_hash: str, display_name: str,
                ntfy_topic: str, action_token: str):
    with conn() as c:
        c.execute(
            """INSERT INTO users (id, email, password_hash, display_name,
                                  ntfy_topic, action_token)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (user_id, email.lower(), password_hash, display_name,
             ntfy_topic, action_token))
        c.execute("INSERT INTO profiles (user_id) VALUES (?)", (user_id,))


def get_user_by_email(email: str) -> dict | None:
    with conn() as c:
        row = c.execute("SELECT * FROM users WHERE email=?",
                        (email.lower(),)).fetchone()
        return dict(row) if row else None


def get_user(user_id: str) -> dict | None:
    with conn() as c:
        row = c.execute("SELECT * FROM users WHERE id=?", (user_id,)).fetchone()
        return dict(row) if row else None


def confirm_email(user_id: str):
    with conn() as c:
        c.execute("UPDATE users SET email_confirmed_at=datetime('now') "
                  "WHERE id=? AND email_confirmed_at IS NULL", (user_id,))


def set_password_hash(user_id: str, password_hash: str):
    with conn() as c:
        c.execute("UPDATE users SET password_hash=? WHERE id=?",
                  (password_hash, user_id))


def set_ntfy_topic(user_id: str, topic: str):
    with conn() as c:
        c.execute("UPDATE users SET ntfy_topic=? WHERE id=?", (topic, user_id))


def set_action_token(user_id: str, token: str):
    with conn() as c:
        c.execute("UPDATE users SET action_token=? WHERE id=?", (token, user_id))


def get_openrouter_key(user_id: str) -> str | None:
    with conn() as c:
        row = c.execute("SELECT openrouter_key FROM users WHERE id=?",
                        (user_id,)).fetchone()
        return row["openrouter_key"] if row else None


def set_openrouter_key(user_id: str, key: str, key_hash: str):
    with conn() as c:
        c.execute("UPDATE users SET openrouter_key=?, openrouter_key_hash=? "
                  "WHERE id=?", (key, key_hash, user_id))


def get_openrouter_premium_key(user_id: str) -> str | None:
    with conn() as c:
        row = c.execute("SELECT openrouter_premium_key FROM users WHERE id=?",
                        (user_id,)).fetchone()
        return row["openrouter_premium_key"] if row else None


def set_openrouter_premium_key(user_id: str, key: str, key_hash: str):
    with conn() as c:
        c.execute("UPDATE users SET openrouter_premium_key=?, "
                  "openrouter_premium_key_hash=? WHERE id=?",
                  (key, key_hash, user_id))


def set_plan(user_id: str, plan: str, trial_ends_at: str | None,
            current_period_end: str | None):
    with conn() as c:
        c.execute("UPDATE users SET plan=?, trial_ends_at=?, "
                  "current_period_end=? WHERE id=?",
                  (plan, trial_ends_at, current_period_end, user_id))


def set_tier(user_id: str, tier: str):
    with conn() as c:
        c.execute("UPDATE users SET tier=? WHERE id=?", (tier, user_id))


def set_pending_tier(user_id: str, tier: str | None):
    with conn() as c:
        c.execute("UPDATE users SET pending_tier=? WHERE id=?", (tier, user_id))


def set_trial_used(user_id: str):
    with conn() as c:
        c.execute("UPDATE users SET trial_used=1 WHERE id=?", (user_id,))


def set_score_month_override(user_id: str, value: int | None):
    with conn() as c:
        c.execute("UPDATE users SET score_month_override=? WHERE id=?",
                  (value, user_id))


def link_stripe(user_id: str, customer_id: str, subscription_id: str):
    with conn() as c:
        c.execute("UPDATE users SET stripe_customer_id=?, "
                  "stripe_subscription_id=? WHERE id=?",
                  (customer_id, subscription_id, user_id))


def get_by_stripe_customer(customer_id: str) -> dict | None:
    with conn() as c:
        row = c.execute("SELECT * FROM users WHERE stripe_customer_id=?",
                        (customer_id,)).fetchone()
        return dict(row) if row else None


def set_admin(user_id: str, is_admin: bool):
    with conn() as c:
        c.execute("UPDATE users SET is_admin=? WHERE id=?",
                  (1 if is_admin else 0, user_id))


def set_tos_accepted(user_id: str):
    with conn() as c:
        c.execute("UPDATE users SET tos_accepted_at=datetime('now') "
                  "WHERE id=?", (user_id,))


def count_users() -> int:
    with conn() as c:
        row = c.execute("SELECT COUNT(*) AS n FROM users").fetchone()
        return row["n"]


def list_all() -> list[dict]:
    with conn() as c:
        return [dict(r) for r in
               c.execute("SELECT * FROM users ORDER BY created_at").fetchall()]


def set_active(user_id: str, active: bool):
    with conn() as c:
        c.execute("UPDATE users SET is_active=? WHERE id=?",
                  (1 if active else 0, user_id))


def delete(user_id: str):
    with conn() as c:
        c.execute("DELETE FROM users WHERE id=?", (user_id,))


def _to_user(row: dict) -> User:
    return User(
        id=row["id"], email=row["email"], password_hash=row["password_hash"],
        display_name=row["display_name"], created_at=row["created_at"],
        email_confirmed_at=row["email_confirmed_at"], ntfy_topic=row["ntfy_topic"],
        action_token=row["action_token"], is_active=row["is_active"],
        openrouter_key=row["openrouter_key"],
        openrouter_key_hash=row["openrouter_key_hash"],
        openrouter_premium_key=row["openrouter_premium_key"],
        openrouter_premium_key_hash=row["openrouter_premium_key_hash"],
        is_admin=row["is_admin"], stripe_customer_id=row["stripe_customer_id"],
        stripe_subscription_id=row["stripe_subscription_id"], plan=row["plan"],
        tier=row["tier"],
        trial_ends_at=row["trial_ends_at"],
        current_period_end=row["current_period_end"],
        pending_tier=row["pending_tier"],
        tos_accepted_at=row["tos_accepted_at"],
        trial_used=row["trial_used"],
        score_month_override=row["score_month_override"])


class SqliteUserRepo:
    """Implements domain.repositories.UserRepo against the users table."""

    def create_user(self, user_id: str, email: str, password_hash: str,
                    display_name: str, ntfy_topic: str, action_token: str) -> None:
        create_user(user_id, email, password_hash, display_name, ntfy_topic,
                    action_token)

    def get_user_by_email(self, email: str) -> User | None:
        row = get_user_by_email(email)
        return _to_user(row) if row else None

    def get_user(self, user_id: str) -> User | None:
        row = get_user(user_id)
        return _to_user(row) if row else None

    def confirm_email(self, user_id: str) -> None:
        confirm_email(user_id)

    def set_password_hash(self, user_id: str, password_hash: str) -> None:
        set_password_hash(user_id, password_hash)

    def set_ntfy_topic(self, user_id: str, topic: str) -> None:
        set_ntfy_topic(user_id, topic)

    def set_action_token(self, user_id: str, token: str) -> None:
        set_action_token(user_id, token)

    def get_openrouter_key(self, user_id: str) -> str | None:
        return get_openrouter_key(user_id)

    def set_openrouter_key(self, user_id: str, key: str, key_hash: str) -> None:
        set_openrouter_key(user_id, key, key_hash)

    def set_plan(self, user_id: str, plan: str, trial_ends_at: str | None,
                current_period_end: str | None) -> None:
        set_plan(user_id, plan, trial_ends_at, current_period_end)

    def set_tier(self, user_id: str, tier: str) -> None:
        set_tier(user_id, tier)

    def set_pending_tier(self, user_id: str, tier: str | None) -> None:
        set_pending_tier(user_id, tier)

    def set_trial_used(self, user_id: str) -> None:
        set_trial_used(user_id)

    def set_score_month_override(self, user_id: str, value: int | None) -> None:
        set_score_month_override(user_id, value)

    def link_stripe(self, user_id: str, customer_id: str,
                    subscription_id: str) -> None:
        link_stripe(user_id, customer_id, subscription_id)

    def get_by_stripe_customer(self, customer_id: str) -> User | None:
        row = get_by_stripe_customer(customer_id)
        return _to_user(row) if row else None

    def set_admin(self, user_id: str, is_admin: bool) -> None:
        set_admin(user_id, is_admin)

    def set_tos_accepted(self, user_id: str) -> None:
        set_tos_accepted(user_id)

    def count_users(self) -> int:
        return count_users()

    def list_all(self) -> list[User]:
        return [_to_user(r) for r in list_all()]

    def set_active(self, user_id: str, active: bool) -> None:
        set_active(user_id, active)

    def delete(self, user_id: str) -> None:
        delete(user_id)
