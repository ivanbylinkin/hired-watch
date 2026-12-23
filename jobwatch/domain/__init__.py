"""Domain layer: entities, value objects, domain errors, and Protocols for
persistence (repositories.py) and external services (gateways.py).

Pure addition — stdlib + typing only, no imports from jobwatch.* outside this
package. Nothing in the rest of the codebase imports this yet; sqlite repos
and use cases adopt these Protocols in later restructure steps.
"""
from .entities import (EmailToken, Job, Posting, Profile, Search, Session,
                       TailorHistoryEntry, UsageRecord, User, WaitlistEntry)
from .entitlements import (PLAN_ACTIVE, PLAN_CANCELED, PLAN_COMPED,
                          PLAN_NONE, PLAN_PAST_DUE, PLAN_TRIALING,
                          Entitlement, entitlement_for)
from .errors import (DomainError, InvalidInput, NotAuthenticated,
                     ProvisioningError, QuotaExceeded, RateLimited,
                     UserNotFound)
from .gateways import (AssistLLM, CreditManager, DocumentRenderer,
                       EmailPolicy, EmailSender, JobSource, Notifier,
                       ResumeConverter, ScoringLLM, ScrapeCache, TailoringLLM)
from .repositories import (EmailTokenRepo, JobRepo, PollStateRepo,
                           ProfileRepo, RateCounterRepo, SessionRepo,
                           StripeEventRepo, TailorHistoryRepo, UsageRepo,
                           UserRepo, WaitlistRepo)
from .values import Score

__all__ = [
    # entities
    "User", "Session", "EmailToken", "Profile", "Job", "UsageRecord",
    "TailorHistoryEntry", "Search", "Posting", "WaitlistEntry",
    # values
    "Score",
    # errors
    "DomainError", "QuotaExceeded", "NotAuthenticated", "UserNotFound",
    "RateLimited", "ProvisioningError", "InvalidInput",
    # repositories
    "UserRepo", "SessionRepo", "EmailTokenRepo", "ProfileRepo", "JobRepo",
    "UsageRepo", "TailorHistoryRepo", "PollStateRepo", "WaitlistRepo",
    "StripeEventRepo", "RateCounterRepo",
    # gateways
    "JobSource", "ScrapeCache", "Notifier", "EmailSender", "ScoringLLM",
    "TailoringLLM", "AssistLLM", "ResumeConverter", "DocumentRenderer",
    "CreditManager", "EmailPolicy",
    # entitlements
    "Entitlement", "entitlement_for", "PLAN_NONE", "PLAN_TRIALING",
    "PLAN_ACTIVE", "PLAN_PAST_DUE", "PLAN_CANCELED", "PLAN_COMPED",
]
