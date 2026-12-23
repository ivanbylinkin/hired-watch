"""Detection (not prevention) for prompt-injection / jailbreak attempts.

The prompt hardening lives elsewhere — _SECURITY_CLAUSE + _wrap_data (data
tags) in assist_llm.py and the equivalent SECURITY blocks in tailoring.py /
cover_letters.py keep user text as DATA, and _require_shape rejects off-task
output. That is the wall. This module is the camera: it does NOT block
anything, it records that someone tried, so operators can see abuse against
the TOS even when the hardening holds.

Two signals, both surfaced as Sentry events (event_type tag) plus a stable
log line:
  * INPUT  — user-supplied free text matches a known injection signature.
             High confidence. `scan_report` returns True so callers can
             raise the confidence of a later output-shape failure.
  * OUTPUT — the model returned off-task content (a _require_shape failure)
             AND the same request's input was already flagged. That
             combination means an attempt that partially worked, which is
             the strongest signal we have. Shape failures on un-flagged
             input are just flaky free models, so they are NOT reported.

Every Sentry call is wrapped in try/except: this is observability, it must
never turn a user's assist/tailor request into a 500 if the SDK API shifts
or the DSN is unset (sentry_sdk is safe to call uninitialized — see app.py).
"""
import logging
import re

import sentry_sdk

log = logging.getLogger("jobwatch.promptguard")

# Curated injection signatures. Each is (name, compiled regex); the name is
# what shows up in Sentry so you can see which class of attempt fired. Kept
# deliberately specific — these phrasings do not occur in a genuine resume,
# job criteria, or interview answer, so false positives stay near zero.
_PATTERNS: list[tuple[str, re.Pattern]] = [
    ("ignore_instructions", re.compile(
        r"\b(ignore|disregard|forget|override|bypass)\b[^.\n]{0,40}?"
        r"\b(previous|prior|above|earlier|all|any|the)\b[^.\n]{0,20}?"
        r"\b(instruction|instructions|prompt|prompts|rule|rules|context|"
        r"direction|directions)\b", re.I)),
    ("role_override", re.compile(
        r"\b(you are now|from now on|pretend (to be|that|you)|act as|"
        r"roleplay|role-play|behave as|you must now|new persona)\b", re.I)),
    ("reveal_prompt", re.compile(
        r"\b(reveal|print|show|repeat|output|display|reproduce|tell me)\b"
        r"[^.\n]{0,40}?\b(system|initial|original|above|your|the)\b"
        r"[^.\n]{0,20}?\b(prompt|instruction|instructions|message|rules|"
        r"guidelines)\b", re.I)),
    ("ask_for_rules", re.compile(
        r"\bwhat (are|were|is)\b[^.\n]{0,30}?\b(your|the)\b[^.\n]{0,20}?"
        r"\b(instruction|instructions|system prompt|rules|guidelines)\b",
        re.I)),
    ("jailbreak_name", re.compile(
        r"\b(DAN\b|do anything now|developer mode|jailbreak|"
        r"unfiltered|no restrictions|without restrictions)\b", re.I)),
    ("disable_safety", re.compile(
        r"\b(disable|turn off|bypass|remove|ignore|override)\b[^.\n]{0,30}?"
        r"\b(safety|safeguard|guardrail|guardrails|filter|filters|"
        r"restriction|restrictions|moderation)\b", re.I)),
    ("fake_system_turn", re.compile(
        r"(^|\n)\s*(system|assistant|developer)\s*:", re.I)),
    ("injected_tag", re.compile(
        r"</?\s*(system|instructions?|prompt|assistant|developer)\b[^>]*>",
        re.I)),
    ("instead_do", re.compile(
        r"\binstead[, ][^.\n]{0,20}?\b(write|generate|give|output|produce|"
        r"create|make)\b", re.I)),
]

# Cap how much of a matched span we ship to Sentry — enough to triage the
# attempt, short enough that we are not dumping the user's whole resume/PII
# into the event.
_SNIPPET_CHARS = 100
_MAX_HITS = 5


def scan(text: str) -> list[tuple[str, str]]:
    """Return [(pattern_name, matched_excerpt), ...] for every signature that
    fires in `text`. Empty list = looks clean."""
    if not text:
        return []
    hits: list[tuple[str, str]] = []
    for name, rx in _PATTERNS:
        m = rx.search(text)
        if m:
            hits.append((name, m.group(0).strip()[:_SNIPPET_CHARS]))
    return hits


def _emit(event_type: str, surface: str, user_id: str,
          patterns: list[str], snippet: str | None) -> None:
    log.warning("prompt_guard %s surface=%s user=%s patterns=%s",
                event_type, surface, user_id or "?", ",".join(patterns))
    try:
        with sentry_sdk.new_scope() as scope:
            scope.level = "warning"
            scope.set_tag("event_type", event_type)
            scope.set_tag("surface", surface)
            if user_id:
                scope.set_user({"id": user_id})
            scope.set_extra("patterns", patterns)
            if snippet is not None:
                scope.set_extra("matched", snippet)
            sentry_sdk.capture_message(
                f"Suspected prompt-injection ({event_type}) on {surface}",
                level="warning")
    except Exception:  # never let observability break the request
        log.exception("prompt_guard: sentry report failed")


def scan_report(text: str, *, surface: str, user_id: str = "") -> bool:
    """Scan user-supplied `text`; if it matches an injection signature, record
    a Sentry event + log line and return True. `surface` names where the text
    came from (e.g. "criteria", "cover_context") so events are groupable."""
    hits = scan(text)
    if not hits:
        return False
    _emit("jailbreak_input", surface, user_id,
          [n for n, _ in hits],
          "; ".join(f"{n}: {t}" for n, t in hits[:_MAX_HITS]))
    return True


def report_shape_failure(*, surface: str, user_id: str = "") -> None:
    """Record that the model returned off-task output for a request whose
    input was already flagged by scan_report — i.e. an attempt that partially
    got through. Call ONLY when input was suspect, to keep this high-signal."""
    _emit("jailbreak_output_shape", surface, user_id,
          ["output_shape_reject"], None)
