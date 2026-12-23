"""Accept one submission from the site-wide feedback widget
(presentation/http/public_routes.py POST /api/feedback). Reachable logged
in or logged out — user_id/email are both optional; only `message` is
required. Length-caps message/email/page_path so a hostile client can't
stuff the feedback table (this text is only ever read by an admin, never
fed to an LLM, so there's no prompt-injection concern here — just a plain
size cap). `message_max_chars` is injected (config.FEEDBACK_MESSAGE_MAX_CHARS
at the wiring.py composition root) rather than imported here — application/
never reaches into container/infrastructure directly, see
tests/test_architecture.py."""
from dataclasses import dataclass

from ..domain.repositories import FeedbackRepo

_EMAIL_MAX_CHARS = 200
_PAGE_PATH_MAX_CHARS = 300


@dataclass
class SubmitFeedbackResult:
    ok: bool
    error: str = ""


class SubmitFeedback:
    def __init__(self, feedback: FeedbackRepo, message_max_chars: int = 4000):
        self._feedback = feedback
        self._message_max_chars = message_max_chars

    def execute(self, message: str, user_id: str | None = None,
               email: str | None = None,
               page_path: str | None = None) -> SubmitFeedbackResult:
        message = (message or "").strip()[:self._message_max_chars]
        if not message:
            return SubmitFeedbackResult(ok=False, error="message is required")
        email = (email or "").strip()[:_EMAIL_MAX_CHARS] or None
        page_path = (page_path or "").strip()[:_PAGE_PATH_MAX_CHARS] or None
        self._feedback.add(message, user_id=user_id, email=email,
                           page_path=page_path)
        return SubmitFeedbackResult(ok=True)
