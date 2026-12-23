"""Explain, for one user, exactly why the scheduled poll cycle does or does not
poll them — the ground truth behind the admin panel's cadence column.

    python -m scripts.diagnose_poll someone@example.com

Reads the live backend (SQLite or Postgres, per config.USE_LEGACY_DB) through
the same repos the scheduler uses, so its verdict matches RunPollCycle's actual
decision. Prints:
  - the raw profile gates (is_active, confirmed, profile.active, searches,
    criteria) that ProfileRepo.list_pollable_profiles filters on;
  - whether the user is in list_pollable_profiles right now (the authoritative
    "will the cycle even consider them" answer), and whether a skip window is
    active;
  - the per-tier cadence (poll_bounds -> interval_minutes) and the due-gate
    computation (last_poll_at, elapsed, interval, due?) exactly as
    RunPollCycle._is_due runs it — including the naive-local clock it uses, so a
    timezone skew vs. the admin panel's UTC display shows up here.

Read-only: touches no state, safe to run against prod.
"""
import sys
from datetime import datetime

from jobwatch.application.poll_cadence import poll_bounds
from jobwatch.container import wiring
from jobwatch.domain import poll_schedule, poll_skip


def _is_due_verbose(prof) -> None:
    last = prof.last_poll_at
    min_pd, max_pd = poll_bounds(
        wiring.get_entitlement, prof.user_id,
        wiring.config.POLL_MIN_PER_DAY, wiring.config.POLL_MAX_PER_DAY)
    interval = poll_schedule.interval_minutes(
        prof.searches(), wiring.config.POLL_TARGET_JOBS_PER_DAY,
        min_pd, max_pd, wiring.config.JOBS_PER_POLL_CAP)
    print(f"  cadence bounds (entitlement): {min_pd}..{max_pd}/day")
    print(f"  interval_minutes            : {interval}")
    print(f"  last_poll_at (stored)       : {last!r}")
    if not last:
        print("  due? -> YES (never polled)")
        return
    try:
        elapsed = (datetime.now() - datetime.fromisoformat(last)).total_seconds() / 60
    except (ValueError, TypeError) as e:
        print(f"  last_poll_at UNPARSEABLE ({e}) -> due? YES (fail-open)")
        return
    print(f"  datetime.now() (naive-local): {datetime.now().isoformat(timespec='seconds')}")
    print(f"  elapsed_min since last poll : {elapsed:.1f}")
    print(f"  due? -> {'YES' if elapsed >= interval else 'NO'} "
          f"(elapsed {elapsed:.1f} {'>=' if elapsed >= interval else '<'} interval {interval})")


def main(email: str) -> int:
    user = wiring.users.get_user_by_email(email)
    if not user:
        print(f"no user with email {email!r}")
        return 1
    print(f"user_id      : {user.id}")
    print(f"is_active    : {user.is_active}")
    print(f"confirmed_at : {user.email_confirmed_at!r}")
    print(f"plan/tier    : {user.plan} / {getattr(user, 'tier', None)}")

    prof = wiring.profiles.get_profile(user.id)
    if prof is None:
        print("NO PROFILE ROW -> never pollable")
        return 0
    print(f"profile.active : {prof.active}")
    print(f"criteria       : {prof.criteria!r}")
    print(f"searches_json  : {prof.searches_json!r}  ({len(prof.searches())} search(es))")
    print(f"poll_skip_until: {prof.poll_skip_until!r}")

    eligible = {p.user_id for p in wiring.profiles.list_pollable_profiles(include_skipped=True)}
    scheduled = {p.user_id for p in wiring.profiles.list_pollable_profiles()}
    print("\n--- list_pollable_profiles membership ---")
    print(f"  in eligible set (ignoring skip): {user.id in eligible}")
    print(f"  in scheduled set (skip applied): {user.id in scheduled}")
    if prof.poll_skip_until:
        print(f"  skip active now?               : "
              f"{poll_skip.is_skipped(prof.poll_skip_until, datetime.now())}")

    print("\n--- due-gate (RunPollCycle._is_due) ---")
    _is_due_verbose(prof)

    print("\nVERDICT:")
    if user.id not in eligible:
        print("  EXCLUDED by list_pollable_profiles' hard filter — check the raw")
        print("  gates above (is_active / confirmed / profile.active / searches /")
        print("  criteria). The cycle never considers this user.")
    elif user.id not in scheduled:
        print("  Eligible but in an ACTIVE SKIP WINDOW — dropped until it lapses.")
    else:
        print("  Pollable. If also 'due? YES' above and still not polling, the")
        print("  cycle itself is the suspect (stuck cycle-state / held per-user")
        print("  lock / hung poll thread) — check worker logs for this user_id and")
        print("  the 'cycle' row in poll_state.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print(__doc__)
        sys.exit(2)
    sys.exit(main(sys.argv[1]))
