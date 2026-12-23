"""Application layer: one class per use case, each with a single public
method `execute(cmd) -> Result`. Dependencies (repos/gateways, config
values) are injected via `__init__`, typed as domain Protocols — nothing
here builds its own dependencies, imports FastAPI, or reaches into
jobwatch.infrastructure/jobwatch.container directly. The composition root
(jobwatch/container/wiring.py) builds the real adapter instances and wires
config values in; the presentation layer (app.py, for now) only ever calls
`wiring.<use_case>.execute(cmd)`.

`_dto.py` holds the Command/Result dataclasses every use case exchanges
with its caller. `_security.py` holds pure password-hash/token helpers
(stdlib + domain Protocol typing only) shared across the auth use cases.
Both are private (leading underscore) — import the Command/Result names
and use-case classes from this package, not the submodules directly.
"""
from ._dto import (CancelPlanCommand, CancelPlanResult,
                   ChangePasswordCommand, ChangePasswordResult,
                   ChangePlanCommand, ChangePlanResult,
                   ConfirmEmailCommand, ConfirmEmailResult,
                   DeleteAccountCommand, DeleteAccountResult,
                   ExportAccountCommand, ExportAccountResult,
                   GetDashboardCommand, GetDashboardResult,
                   HandleStripeEventCommand, HandleStripeEventResult,
                   ImportResumeCommand, ImportResumeResult,
                   ImproveCriteriaCommand, ImproveCriteriaResult,
                   ImproveResumeCommand, ImproveResumeResult,
                   InviteFromWaitlistCommand, InviteFromWaitlistResult,
                   InterviewCriteriaCommand, InterviewCriteriaResult,
                   InterviewResumeCommand, InterviewResumeResult,
                   InterviewSearchesCommand, InterviewSearchesResult,
                   JoinWaitlistCommand, JoinWaitlistResult,
                   LogInCommand, LogInResult, LogOutCommand, LogOutResult,
                   RequestPasswordResetCommand, RequestPasswordResetResult,
                   RerenderDocumentCommand, RerenderDocumentResult,
                   RevertChangeCommand, RevertChangeResult,
                   ResendConfirmationCommand, ResendConfirmationResult,
                   ResetPasswordCommand, ResetPasswordResult,
                   SaveProfileCommand, SaveProfileResult,
                   SaveResumeCommand, SaveResumeResult, SignUpCommand,
                   SignUpResult, StartCheckoutCommand, StartCheckoutResult)
from .cancel_plan import CancelPlan
from .change_password import ChangePassword
from .change_plan import ChangePlan
from .comp_user import CompUser
from .confirm_email import ConfirmEmail
from .delete_account import DeleteAccount
from .evaluate_found_job import EvaluateFoundJob, EvaluateResult
from .export_account import ExportAccount
from .generate_cover_letter import GenerateCoverLetter
from .get_dashboard import GetDashboard
from .get_entitlement import GetEntitlement
from .get_status import GetStatus
from .get_usage_summary import GetUsageSummary, MonthUsage, UsageSummary
from .handle_stripe_event import HandleStripeEvent
from .health_check import HealthCheck
from .import_resume import ImportResume
from .improve_criteria import ImproveCriteria
from .improve_resume import ImproveResume
from .interview_criteria import InterviewCriteria
from .interview_resume import InterviewResume
from .interview_searches import InterviewSearches
from .invite_from_waitlist import InviteFromWaitlist
from .join_waitlist import JoinWaitlist
from .list_users_admin import ListUsersAdmin, UserRow, UserStats
from .log_in import LogIn
from .notify_all_users import NotifyAllUsers, NotifyAllUsersResult
from .log_out import LogOut
from .poll_user import PollUser
from .poll_user_now import PollUserNow
from .preview_engagement_nudge import NudgePreviewResult, PreviewEngagementNudge
from .regenerate_action_token import RegenerateActionToken
from .regenerate_topic import RegenerateTopic
from .request_password_reset import RequestPasswordReset
from .rerender_document import RerenderDocument
from .resend_confirmation import ResendConfirmation
from .revert_change import RevertChange
from .reset_password import ResetPassword
from .run_poll_cycle import RunPollCycle
from .save_profile import SaveProfile
from .save_resume import SaveResume
from .search_locations import SearchLocations
from .send_daily_digests import SendDailyDigests, SendDailyDigestsResult
from .send_engagement_nudges import (ONBOARDING_NUDGE_COPY,
                                     ONBOARDING_STALL_REASONS,
                                     SendEngagementNudges,
                                     SendEngagementNudgesResult,
                                     onboarding_nudge_key,
                                     onboarding_optout_key,
                                     waitlist_nudge_key, waitlist_optout_key)
from .send_weekly_signup_digest import (SendWeeklySignupDigest,
                                        SendWeeklySignupDigestResult)
from .send_test_notification import SendTestNotification
from .submit_feedback import SubmitFeedback, SubmitFeedbackResult
from .set_score_limit import SetScoreLimit
from .set_user_active import SetUserActive
from .sign_up import SignUp
from .start_checkout import StartCheckout
from .skip_poll import SkipPoll
from .tailor_resume import TailorResume

__all__ = [
    "SignUp", "SignUpCommand", "SignUpResult",
    "JoinWaitlist", "JoinWaitlistCommand", "JoinWaitlistResult",
    "InviteFromWaitlist", "InviteFromWaitlistCommand", "InviteFromWaitlistResult",
    "ConfirmEmail", "ConfirmEmailCommand", "ConfirmEmailResult",
    "ResendConfirmation", "ResendConfirmationCommand", "ResendConfirmationResult",
    "LogIn", "LogInCommand", "LogInResult",
    "LogOut", "LogOutCommand", "LogOutResult",
    "RequestPasswordReset", "RequestPasswordResetCommand", "RequestPasswordResetResult",
    "ResetPassword", "ResetPasswordCommand", "ResetPasswordResult",
    "ChangePassword", "ChangePasswordCommand", "ChangePasswordResult",
    "DeleteAccount", "DeleteAccountCommand", "DeleteAccountResult",
    "ExportAccount", "ExportAccountCommand", "ExportAccountResult",
    "SaveProfile", "SaveProfileCommand", "SaveProfileResult",
    "SaveResume", "SaveResumeCommand", "SaveResumeResult",
    "ImportResume", "ImportResumeCommand", "ImportResumeResult",
    "ImproveCriteria", "ImproveCriteriaCommand", "ImproveCriteriaResult",
    "InterviewCriteria", "InterviewCriteriaCommand", "InterviewCriteriaResult",
    "ImproveResume", "ImproveResumeCommand", "ImproveResumeResult",
    "InterviewResume", "InterviewResumeCommand", "InterviewResumeResult",
    "InterviewSearches", "InterviewSearchesCommand", "InterviewSearchesResult",
    "PollUser", "RunPollCycle", "PollUserNow", "GetStatus",
    "SkipPoll",
    "SearchLocations",
    "TailorResume", "GenerateCoverLetter",
    "EvaluateFoundJob", "EvaluateResult",
    "GetDashboard", "GetDashboardCommand", "GetDashboardResult",
    "GetEntitlement", "GetUsageSummary", "MonthUsage",
    "UsageSummary", "HealthCheck",
    "RerenderDocument", "RerenderDocumentCommand", "RerenderDocumentResult",
    "SendTestNotification", "RegenerateTopic", "RegenerateActionToken",
    "SendDailyDigests", "SendDailyDigestsResult",
    "SendEngagementNudges", "SendEngagementNudgesResult",
    "ONBOARDING_STALL_REASONS", "ONBOARDING_NUDGE_COPY",
    "waitlist_nudge_key", "waitlist_optout_key",
    "onboarding_nudge_key", "onboarding_optout_key",
    "PreviewEngagementNudge", "NudgePreviewResult",
    "SendWeeklySignupDigest", "SendWeeklySignupDigestResult",
    "SubmitFeedback", "SubmitFeedbackResult",
    "StartCheckout", "StartCheckoutCommand", "StartCheckoutResult",
    "ChangePlan", "ChangePlanCommand", "ChangePlanResult",
    "CancelPlan", "CancelPlanCommand", "CancelPlanResult",
    "RevertChange", "RevertChangeCommand", "RevertChangeResult",
    "HandleStripeEvent", "HandleStripeEventCommand", "HandleStripeEventResult",
    "ListUsersAdmin", "UserRow", "UserStats", "SetUserActive", "CompUser",
    "SetScoreLimit",
    "NotifyAllUsers", "NotifyAllUsersResult",
]
