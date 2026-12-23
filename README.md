# Hired Watch

> **Project status:** no longer actively developed. The hosted service is
> shutting down and the code is released under the [MIT license](LICENSE) for
> anyone to run or fork. Issues and pull requests may not get a response.

Self-hosted, invite-only job search agent (the Python package is `jobwatch`). Each user gets an account with
their own search criteria, master resume, and notification channel. The
server scrapes LinkedIn + Indeed (public endpoints, no account login),
scores each new posting against the user's criteria with an LLM, and pushes
high-scoring jobs to their phone via ntfy. A **Tailor resume** button in the
notification triggers an LLM to produce a job-specific one-page PDF,
delivered back as a second notification.

```
JobSpy (LinkedIn+Indeed) → SQLite dedupe (per user) → LLM scoring
    → ntfy push [Open posting] [Tailor resume]
        → webhook → LLM curates the user's master resume → pandoc+weasyprint PDF
            → ntfy push with PDF attached + apply link
```

Applying itself stays manual by design: automating submissions through a
logged-in LinkedIn session is a fast path to an account ban.

## Accounts

- **Signup mode** (`SIGNUP_MODE`, default `invite`): household deployments
  keep signup **invite-only** — creating an account requires the invite code
  (the `WEBHOOK_TOKEN` env var). Set `SIGNUP_MODE=open` for a public launch:
  the invite code is dropped from the form entirely (`BETA_USER_CAP`/waitlist
  still apply if set — see "Launch" below), and the layered abuse defenses
  below switch on.
- **Abuse defense**, `SIGNUP_MODE=open` only unless noted:
  - *Disposable-email blocklist* — signup and waitlist-join reject addresses
    on a well-known throwaway-domain list (the `disposable-email-domains`
    pip package) with a generic "please use a permanent email address"
    message.
  - *Durable daily caps* — `SIGNUPS_PER_IP_PER_DAY` (signups per client IP,
    open mode only) and `EMAILS_PER_ADDRESS_PER_DAY` (confirmation-resend +
    password-reset emails per target address, **both** signup modes — this
    one is Resend cost/reputation protection, not just abuse). These are
    backed by a `rate_events` sqlite table, so — unlike the in-memory
    per-IP burst limiter in `presentation/http/_auth.py` (10 requests/60s,
    which still applies to every auth POST and resets on restart / doesn't
    share state across workers) — a daily cap actually holds for the whole
    day even across a restart or a multi-worker deploy.
  - *Cloudflare Turnstile* (`TURNSTILE_SITE_KEY`/`TURNSTILE_SECRET_KEY`,
    empty = disabled, both modes) — a bot-check widget on signup,
    resend-confirmation, and forgot-password. Verification fails **open**
    (request allowed) on a network error talking to Cloudflare — availability
    for real users wins over strictness against bots, given it's one layer
    among several here, not the only one.
  - **ToS consent** (`SIGNUP_MODE=open` only) — signup requires a "Terms of
    Service and Privacy Policy" checkbox; acceptance is timestamped on the
    account (`users.tos_accepted_at`). `/terms` and `/privacy`
    (`presentation/html/legal_ui.py`) are real pages — fill in
    `{{OPERATOR_NAME}}`, `{{CONTACT_EMAIL}}`, `{{JURISDICTION}}`, and
    `{{HOSTING_PROVIDER}}` there before launch.
- Email confirmation and password reset go through
  [Resend](https://resend.com) (`RESEND_API_KEY` + `EMAIL_FROM` on a
  verified domain). Verifying the domain in Resend needs SPF + DKIM + a
  DMARC TXT record (`_dmarc.<domain>`, e.g. `v=DMARC1; p=none;`) — Google/
  Yahoo/Microsoft soft-reject or spam-bin mail from domains missing DMARC.
- Each user configures searches, scoring criteria, resume, and notifications
  at `/settings`. Nothing is shared between accounts; jobs are deduped
  per-user, so two people can match the same posting.
- If Resend is down and someone is locked out, set `EMAIL_DEBUG=1` and the
  confirmation/reset links are also written to the app logs.
- **Account deletion & export** (Settings → Account → Danger zone):
  `POST /api/account/delete` (password re-entry required, in-memory rate
  limited) permanently deletes the account — every row referencing the
  user (profile, jobs, tailor history, usage, sessions, email tokens,
  waitlist entry, poll-state rows) and every tailored file on disk, plus
  best-effort external cleanup: the Stripe subscription and customer are
  cancelled/deleted (when billing is on and linked) and the user's
  per-user OpenRouter key is revoked. External-cleanup failures are logged
  and never block the local deletion. `GET /api/account/export` downloads
  a zip (`data.json` + every tailored PDF/DOCX still on disk) with
  password hashes, OpenRouter keys, and action tokens stripped; capped at
  2 exports/day.
- **Admin panel** (`ADMIN_EMAILS`): comma-separated list of email addresses
  seeded as admins (`is_admin=1`) at every boot, once each address has an
  existing, confirmed account — signup/confirm still happens the normal
  way first. Admins get `/admin` (not linked from anywhere in the UI — a
  non-admin, or anyone not logged in as one, gets a plain 404, not a 403,
  so the panel's existence isn't advertised): a user table (email, name,
  plan, trial end, active/admin status, today's tailor/cover/score usage,
  last poll status, OpenRouter month-to-date spend when the per-user
  credit-cap feature is on) with disable/enable/comp/delete actions, and a
  waitlist table (invite/re-invite/remove). Disable kills the target's
  live sessions immediately, not just future logins; comp sets
  `plan=comped` directly (no Stripe involved); delete reuses the same
  cascade as self-service account deletion, with the password check
  skipped (an admin can't be expected to know the user's password). An
  admin can't disable or delete their own account through this panel.
  Also from `/admin`: **beta mode** (`POST /admin/beta`) <!-- updated by /doc-it -->
  — a toggle backed by the `poll_state` KV key `beta_mode`, read live by
  `presentation/http/_shared.beta_active_now()`. While active every user is
  comped to Premium for the pricing page and entitlement checks; turning it
  off (or letting an optional end date pass) reverts automatically, no
  redeploy needed. A user-blast announcement tool (`POST /admin/announce`)
  and a waitlist invite-wave scheduler (`POST /admin/waitlist/wave`) live
  here too.

## Try it locally

Needs Docker and an [OpenRouter](https://openrouter.ai/keys) key. This uses
SQLite, and prints email confirmation links to the log instead of sending them:

```sh
docker build -t hired-watch .
docker run --rm -p 8080:8080 -v jobwatch-data:/data \
  -e APP_BASE_URL=http://localhost:8080 \
  -e WEBHOOK_TOKEN=pick-an-invite-code \
  -e EMAIL_DEBUG=1 \
  -e NTFY_URL=https://ntfy.sh \
  -e OPENROUTER_API_KEY=sk-or-... \
  -e TAILOR_BACKEND=openrouter \
  -e TAILOR_MODEL=moonshotai/kimi-k2 \
  -e UVICORN_WORKERS=1 \
  hired-watch
```

Open <http://localhost:8080/signup>, use your invite code, then open the
confirmation link from the log.

**Before you run this for other people:** `/terms` and `/privacy`
(`jobwatch/presentation/html/legal_ui.py`) name the original operator and its
providers. Replace that text with your own.

## Setup

These steps use [Coolify](https://coolify.io), which the original deployment
ran on. To use `docker-compose.yml` with plain Docker, first run
`docker network create coolify`, and put a reverse proxy in front of port 8080.

### 1. Put the code on GitHub

Fork or push this repo to GitHub. In Coolify: add your GitHub
account as a Source, create a new resource → your repo → build pack
**Docker Compose**. Enable the webhook for auto-redeploy on push.

### 2. Environment variables — set them in Coolify, not a file

There is no `.env` in the repo; `docker-compose.yml` reads everything from
the environment, which Coolify injects. Add each variable from
`.env.example` in the resource's **Environment Variables** tab. Required:
`APP_BASE_URL` (or the legacy `WEBHOOK_BASE_URL`), `WEBHOOK_TOKEN` (the
invite code), `NTFY_URL`, `NTFY_TOKEN`, `RESEND_API_KEY`, `EMAIL_FROM`,
plus `OPENROUTER_API_KEY` (scoring, resume import, onboarding assist) and
`ANTHROPIC_API_KEY` (tailoring, metered — the default `TAILOR_BACKEND`).
`CLAUDE_CODE_OAUTH_TOKEN` is only needed if you switch `SCORER_BACKEND` to
`claude-code`; see "Running cheap" below.

Set the resource's domain (e.g. `jobwatch.yourdomain.com`) in Coolify so it
routes to port 8080 — that domain is your `APP_BASE_URL`.

#### Full reference

Every variable the app reads (all of them live in
`jobwatch/container/config.py`, the single place `os.environ` is touched):

**Core / required**

| Variable | Default | Purpose |
|---|---|---|
| `APP_BASE_URL` | — (falls back to `WEBHOOK_BASE_URL`) | Public URL of the app; https is forced if the scheme is missing. Also drives secure-cookie mode. |
| `SUNSET_DATE` | unset | Last day of service (`YYYY-MM-DD`, UTC), for shutting an instance down. Once set, signups and checkout close and every page announces the date; after it passes, polling and AI features stop while sign-in, export and account deletion keep working. |
| `SOURCE_URL` | this repo | Where the public pages' GitHub links point. Set it to your fork if you publish one. |
| `WEBHOOK_TOKEN` | — | Invite code for signup, and legacy fallback Bearer token for the `POST /poll` ops hatch when `POLL_OPS_TOKEN` is unset. |
| `POLL_OPS_TOKEN` | — (falls back to `WEBHOOK_TOKEN`) | Bearer token for the `POST /poll` ops hatch. Set this and stop reusing the invite code for ops access. |
| `SENTRY_DSN` | unset | Sentry error tracking (traces off, errors only). Empty = disabled. |
| `SENTRY_ENVIRONMENT` | `development` | Deployment tag (`production`/`staging`/...) so Sentry can filter/alert per environment instead of one undifferentiated stream. <!-- updated by /doc-it --> Set this in prod — the default is a dev tag. |
| `SENTRY_RELEASE` | unset (falls back to `RENDER_GIT_COMMIT`) | Ties each error to the exact deploy. Set explicitly if not on Render. |
| `NTFY_URL` | `https://ntfy.sh` | ntfy server the app publishes to. |
| `NTFY_TOKEN` | unset | Publish token for a write-locked self-hosted ntfy. |
| `NTFY_PUBLIC_URL` | unset | Phone-reachable ntfy URL, if it differs from `NTFY_URL`. |
| `RESEND_API_KEY` | — | Resend key for confirmation/reset emails. |
| `EMAIL_FROM` | — | From address on a Resend-verified domain. |
| `EMAIL_DEBUG` | unset | `1` = also write confirmation/reset links to the app log. |
| `OPENROUTER_API_KEY` | — | Shared OpenRouter key: scoring, resume import, assist, and tailoring when `TAILOR_BACKEND=openrouter`. |
| `ANTHROPIC_API_KEY` | unset | Read by the Anthropic SDK for `TAILOR_BACKEND=anthropic` (the default) and `SCORER_BACKEND=anthropic`. |
| `CLAUDE_CODE_OAUTH_TOKEN` | unset | Only for `SCORER_BACKEND=claude-code`; when set, the subprocess drops `ANTHROPIC_API_KEY` so billing stays on the subscription. |

**Launch**

| Variable | Default | Purpose |
|---|---|---|
| `BETA_USER_CAP` | `0` | Public-beta account cap. `0` = off (signup unchanged). `>0`: once that many accounts exist, `/signup` switches to waitlist capture and new signups need a single-use invite token, issued per-address via `POST /ops/waitlist/invite` (Bearer `POLL_OPS_TOKEN`). |
| `SIGNUP_MODE` | `invite` | `invite` (default): today's behavior — `WEBHOOK_TOKEN` required, no ToS checkbox, no disposable-email check. `open`: public self-serve signup — invite code dropped (`BETA_USER_CAP`/waitlist above still apply), disposable-email addresses rejected, ToS checkbox required, `SIGNUPS_PER_IP_PER_DAY` enforced. |
| `SIGNUPS_PER_IP_PER_DAY` | `3` | Durable per-client-IP daily signup cap (`SIGNUP_MODE=open` only). |
| `EMAILS_PER_ADDRESS_PER_DAY` | `5` | Durable per-target-address daily cap on confirmation-resend + password-reset emails (both signup modes — Resend cost/reputation). |
| `TURNSTILE_SITE_KEY` | unset | Cloudflare Turnstile site key. Empty (default) = the widget isn't rendered and no verification call is made — both signup modes. |
| `TURNSTILE_SECRET_KEY` | unset | Cloudflare Turnstile secret key, paired with `TURNSTILE_SITE_KEY`. Verification fails **open** (request allowed) on a network error reaching Cloudflare. |
| `ADMIN_EMAILS` | unset | Comma-separated addresses seeded as admins (`is_admin=1`) at every boot, once each already has a confirmed account. Admins get `/admin` — see "Accounts" above. |

**Billing**

| Variable | Default | Purpose |
|---|---|---|
| `STRIPE_SECRET_KEY` | unset | Stripe secret API key. Empty = billing off entirely (`BILLING_ENABLED` derives from this — checkout/portal return `billing_disabled`, gating is a later step). |
| `STRIPE_WEBHOOK_SECRET` | unset | Signing secret for the `POST /billing/webhook` endpoint (from the Stripe Dashboard's webhook config, or `stripe listen` locally). |
<!-- updated by /doc-it -->
| `STRIPE_PRICE_ID_BASIC` | unset | Stripe Price for the **Basic** tier — used by `POST /billing/checkout` and tier switches. |
| `STRIPE_PRICE_ID_PREMIUM` | unset | Stripe Price for the **Premium** tier. The price on an incoming subscription webhook is reverse-mapped back to its tier (see `container/config.py`'s `STRIPE_PRICE_TO_TIER`). |
| `TRIAL_DAYS` | `7` | Trial length passed to Stripe Checkout on subscription creation. |
| `PLAN_PRICE_BASIC_DISPLAY` | `$3` | Display-only price copy shown on the pricing page / plan cards. Not authoritative — keep in sync with the Stripe price by hand. |
| `PLAN_PRICE_PREMIUM_DISPLAY` | `$9` | Display-only Premium price copy (same caveat). |
| `PLAN_PRICE_PERIOD` | `month` | Display-only billing period word rendered next to the price. |
| `PLAN_PRICE_BASIC` / `PLAN_PRICE_PREMIUM` | `3` / `9` | Numeric (not display-string) monthly price per paid tier — feeds the admin panel's revenue/margin math (`application/list_users_admin.py`). Keep in sync with the Stripe prices and the `*_DISPLAY` copy above, by hand. |

**App & storage**

| Variable | Default | Purpose |
|---|---|---|
| `JOBWATCH_DB` | `/data/jobwatch.db` | SQLite database path (the default backend). |
| `USE_LEGACY_DB` | `true` | Database backend switch. `true` = SQLite (default). Set to `false` (plus `DATABASE_URL`) to run on Postgres. Reversible — SQLite data is never touched, so flipping back is an instant rollback. See `infrastructure/db.py`. |
| `DATABASE_URL` | unset | Postgres DSN (e.g. `postgresql://user:pass@host:5432/jobwatch`), used only when `USE_LEGACY_DB=false`. Point it at the Coolify Postgres resource over the shared `coolify` network. |
| `PG_POOL_MIN_SIZE` / `PG_POOL_MAX_SIZE` | `1` / `10` | Postgres connection pool bounds, **per process**. The real ceiling is `UVICORN_WORKERS × PG_POOL_MAX_SIZE` (+ the worker container's own pool) — keep that under the Postgres server's `max_connections` (Coolify default 100). |
| `TAILOR_OUTPUT_DIR` | `/data/tailored` | Where tailored md/pdf/docx render (filesystem cache/store — see `DOC_STORE_BACKEND` below for whether this dir or R2 is the durable copy). |
| `DOC_STORE_BACKEND` | `local` | `local` = `TAILOR_OUTPUT_DIR` on the volume is the durable store (pre-R2 behavior). `r2` = Cloudflare R2 is the source of truth and the local dir becomes an ephemeral render/serve cache — a host migration no longer strands tailored files. |
| `R2_BUCKET` / `R2_ENDPOINT_URL` / `R2_ACCESS_KEY_ID` / `R2_SECRET_ACCESS_KEY` | unset | Cloudflare R2 (S3-compatible) credentials, read only when `DOC_STORE_BACKEND=r2`. Endpoint is the R2 S3 API URL (`https://<accountid>.r2.cloudflarestorage.com`). |
| `R2_PREFIX` | `tailored/` | Key prefix inside the bucket, so one bucket can hold other things too. |
| `OPENROUTER_TIMEOUT_S` | `80` | Wall-clock ceiling for one OpenRouter call (read timeout + retries + backoff, combined). Runs inline in HTTP requests (assist/resume-convert/profile tools), kept under Cloudflare's ~100s edge cap so a slow model returns a clean error instead of a branded 504. |
| `REQUEST_TIMEOUT_S` | `92` | Hard ceiling on any single HTTP request before the app itself returns 504, just under the Cloudflare edge cap. `0` disables the guard. |
| `SESSION_TTL_DAYS` | `30` | Login session lifetime. |
| `POLL_MINUTES` | `120` | Base scheduler tick. Cadence is now **per-user**: the cycle wakes every `POLL_MINUTES`, but each user is only polled once their own computed interval has elapsed. This is the *finest* cadence any user can get — must be ≤ `1440 / POLL_MAX_PER_DAY`. |
| `POLL_TARGET_JOBS_PER_DAY` | `600` <!-- updated by /doc-it --> | Per-user dynamic-cadence target: poll more often for narrow searches, tapering as the user adds terms. Best-effort (surfaces new postings sooner), not a volume guarantee. See `domain/poll_schedule.py`. |
| `POLL_MIN_PER_DAY` | `2` | Cadence floor — never poll a user fewer than this many times/day. |
| `POLL_MAX_PER_DAY` | `12` | Cadence ceiling — never more than this many times/day. |
| `ENTITLEMENT_CACHE_TTL_SECONDS` | `900` | <!-- updated by /doc-it -->Per-user entitlement cache TTL. Billing-on, the poll due-gate resolves each user's tier every tick (a DB read per user per wake); this caches it to one read per user per TTL. Plan/tier writes invalidate immediately, so the TTL is only a backstop. `0` disables; billing-off ignores it. See `application/get_entitlement.py`. |
| `DIGEST_HOUR_UTC` | `13` | UTC hour (0–23) the daily email digest of new matches goes out. `-1` disables the digest entirely. |
| `WEEKLY_SIGNUPS_HOUR_UTC` | `14` | UTC hour (0–23) the weekly operator email of new beta signups + feedback goes out, every Monday, to every address in `ADMIN_EMAILS`. Skipped (no email) on a week with nothing new. `-1` disables it. |
| `FEEDBACK_PER_IP_PER_DAY` | `20` | Durable daily per-IP cap on feedback-widget submissions (`POST /api/feedback`, reachable logged out). |
| `FEEDBACK_MESSAGE_MAX_CHARS` | `4000` | Max length of one feedback submission's message. |
| `JOBWATCH_DISABLE_SCHEDULER` | unset | Truthy = don't start APScheduler (tests/tooling — covers the poll loop, the digest cron, and the weekly signups cron). |
| `LOCATION_AUTOCOMPLETE` | `true` | Location-search typeahead (needs no API key). Set `false` to keep a deployment fully self-contained (no outbound Photon calls). |
| `PHOTON_URL` | `https://photon.komoot.io/api/` | Photon geocoder endpoint backing location autocomplete. Point at a self-hosted Photon to avoid the public instance. |

**Ops / backups (all optional — read only by the `backup` compose profile's sidecars, never by the app itself)**

| Variable | Default | Purpose |
|---|---|---|
| `COMPOSE_PROFILES` | unset | Compose profiles to activate. `backup` = the `rclone` sidecar (daily `/data/tailored` sync). `worker` = the scheduler/poll worker container (Postgres cutover). `migrate` = the one-shot self-verifying SQLite→Postgres migration. Unset = single web container on SQLite (today's default). |
| `RCLONE_REMOTE` | unset | rclone destination for the daily `/data/tailored` sync, e.g. `backup:my-bucket/jobwatch-tailored`. Define the remote itself via rclone's env pattern `RCLONE_CONFIG_<REMOTE>_<KEY>` (e.g. `RCLONE_CONFIG_BACKUP_TYPE=s3`, `..._ACCESS_KEY_ID`, `..._SECRET_ACCESS_KEY`, `..._ENDPOINT`) — no rclone.conf file needed; see docker-compose.yml comments. |

> **Database backups:** on SQLite, the DB is the `jobwatch.db` file on the `/data` volume — back the volume up. On Postgres, use the Coolify Postgres resource's built-in scheduled backups (`pg_dump` → S3). The old litestream sidecar (continuous SQLite→S3 replication) was removed with the Postgres move. The `rclone` sidecar (tailored-docs backup) is unaffected — those files live on the volume regardless of backend.

<!-- updated by /doc-it -->
**Quotas (per user, per calendar month — tiered)**

The old flat per-day caps were replaced by **per-tier monthly** caps, metered
by `infrastructure/sqlite/usage.py:bump_usage_monthly` and folded into the tier
limit dicts in `container/wiring.py`. `SCORE_DAILY_LIMIT` is the one survivor —
a per-user *daily* safety cap that still sits under the monthly score caps.

| Variable | Default | Purpose |
|---|---|---|
| `FREE_SCORE_MONTHLY` | `1000` | Monthly job-evaluation (scoring) cap for the **Free** tier — the headline plan limit. |
| `BASIC_SCORE_MONTHLY` | `30000` | Monthly scoring cap for **Basic**. |
| `PREMIUM_SCORE_MONTHLY` | `50000` | Monthly scoring cap for **Premium**. |
| `TAILOR_MONTHLY_BASIC` | `10` | **Shared** monthly document budget for Basic — tailored resume PDFs *and* cover letters both draw from this one counter (cover is a separate capability flag, not its own count). |
| `TAILOR_MONTHLY_PREMIUM` | `150` | Shared monthly document budget for Premium. |
| `IMPROVE_MONTHLY_PREMIUM` | `100` | "Improve With AI" (improve existing criteria/resume) calls — Premium only. |
| `ONBOARD_MONTHLY` | `30` | Onboarding (interview→draft) calls. Flat across all tiers — an anti-abuse hard stop, not a differentiator. |
| `UPLOAD_MONTHLY` | `30` | Resume uploads (LLM PDF/DOCX→Markdown conversion). Flat across all tiers. |
| `SCORE_DAILY_LIMIT` | `3000` | Per-user *daily* scoring safety cap, checked under the monthly caps above; over-cap jobs stay unscored and retry next cycle/day. |

These caps meter *jobs scored*, not raw LLM calls — unaffected by whether
the optional scoring cascade below is on (1 or 2 calls per job) or off (1
call per job); the real dollar backstop for the cascade case is
`USER_EVAL_CREDIT_LIMIT` further down.

**Poller & scraping**

| Variable | Default | Purpose |
|---|---|---|
| `JOBS_PER_POLL_CAP` | `250` | Soft cap per poll on new jobs scraped and jobs scored; overflow resumes next cycle. |
| `POLL_CONCURRENCY` | `10` | Users polled in parallel. |
| `JOBSPY_SITES` | `linkedin,indeed` | JobSpy boards (zip_recruiter/glassdoor/google are off by default — see comments in `infrastructure/jobspy_source.py`). |
| `SCRAPE_CONCURRENCY` | `5` | Concurrent real scrape/API requests (JobSpy + Adzuna share this cap). |
| `SCRAPE_MAX_PAGES` | `3` | Max result pages fetched per search per source. |
| `REDIS_URL` | unset | Enables the shared scrape-result cache. |
| `SCRAPE_CACHE_TTL_SECONDS` | `86400` | Scrape-cache TTL. |
| `ADZUNA_APP_ID` / `ADZUNA_APP_KEY` | unset | [Adzuna](https://developer.adzuna.com) API credentials — see "Job sources" above. Unset = Adzuna off entirely, JobSpy-only (today's behavior). |
| `JOB_SOURCES` | `adzuna,jobspy` if Adzuna keys are set, else `jobspy` | Comma list, in priority/merge order. |
| `SCRAPE_BREAKER_THRESHOLD` | `3` | Consecutive failures before a source's circuit breaker opens. |
| `SCRAPE_BREAKER_COOLDOWN_MIN` | `60` | Minutes a tripped source is skipped before being retried. |

**Scoring**

| Variable | Default | Purpose |
|---|---|---|
| `SCORER_BACKEND` | `openrouter` | `openrouter` \| `anthropic` \| `claude-code`. |
| `OPENROUTER_MODEL` | `google/gemma-4-26b-a4b-it` | Scoring model — every job gets one pass through it. |
| `SCORER_FALLBACK_MODEL` (was `SCORER_FREE_MODEL`, still read as a deprecated alias) | `meta-llama/llama-3.3-70b-instruct` | Kept for naming symmetry with the other `*_FALLBACK_MODEL` vars; unused today — scoring no longer falls back to the shared key at all (see "Credit caps" below). |
| `ANTHROPIC_SCORER_MODEL` | `claude-haiku-4-5` | Model for `SCORER_BACKEND=anthropic`. |
| `CLAUDE_BIN` | `claude` | CLI binary for `SCORER_BACKEND=claude-code`. |
| `SCORER_MAX_TOKENS` | `1500` | Output-token ceiling per scoring call. |
| `SCORER_RESUME_MAX_CHARS` | `6000` | Resume chars sent to the scorer (spend control). |
| `SCORER_DESC_MAX_CHARS` | `8000` | Job-description chars sent (spend control). |
| `SHARED_KEY_RATE_LIMIT_PER_MIN` | `20` | Global request/min limiter on the shared OpenRouter key. |
| `OPENROUTER_CACHE_ENABLED` | unset | Truthy (`1`/`true`/`yes`/`on`) enables OpenRouter prompt caching on eligible calls. |

**Tailoring, assist, resume import**

| Variable | Default | Purpose |
|---|---|---|
| `TAILOR_BACKEND` | `anthropic` | `anthropic` \| `openrouter`. |
| `TAILOR_MODEL` | `claude-opus-4-8` (anthropic) / `moonshotai/kimi-k2` (openrouter) | Tailoring model. |
| `TAILOR_FALLBACK_MODEL` (was `TAILOR_FREE_MODEL`, still read as a deprecated alias) | `meta-llama/llama-3.3-70b-instruct` | Credit-cap fallback (openrouter backend only) — a real paid, ZDR-verified model on the shared key, capped by `FALLBACK_DAILY_LIMIT`. |
| `ASSIST_MODEL` | `google/gemma-4-26b-a4b-it` | Onboarding-assist model. |
| `ASSIST_FALLBACK_MODEL` (was `ASSIST_FREE_MODEL`, still read as a deprecated alias) | `meta-llama/llama-3.3-70b-instruct` | Credit-cap fallback for assist, same terms as `TAILOR_FALLBACK_MODEL`. |
| `RESUME_CONVERT_MODEL` | `meta-llama/llama-3.3-70b-instruct` | PDF/DOCX→Markdown conversion model — both the primary call and its own credit-cap fallback. |

**Per-user spending caps (optional — see below)**

| Variable | Default | Purpose |
|---|---|---|
| `OPENROUTER_MANAGEMENT_KEY` | unset | Enables auto-provisioned, capped per-user OpenRouter keys. |
| `USER_EVAL_CREDIT_LIMIT` | `3.00` | Dollar backstop per user/month for the **evaluation** (scoring) workload — its own scoped key so a burned extras budget never starves scoring. Sits *above* the monthly count caps (the real limiter). |
| `USER_PREMIUM_CREDIT_LIMIT` | `5.00` (falls back to `USER_MONTHLY_CREDIT_LIMIT`) | Dollar backstop per user/month for the **extras** (tailoring/cover/assist/import) workload, on a separate scoped key. |
| `USER_MONTHLY_CREDIT_LIMIT` | `5.00` | Legacy single cap — now only a back-compat default for the two split caps above when they're unset. |
| `FALLBACK_DAILY_LIMIT` | `5` | Per-user daily cap on shared-key fallback generations (tailor/cover/assist/resume-convert) once their own key 402s — the fallback model is a paid model on the shared key, so this bounds that cost. Past this, those actions raise a clear "budget reached" message instead of falling back again. |

### 3. ntfy server: lock down publishing, keep topics readable

Each account gets a private, unguessable topic like
`jw-1a2b3c4d5e6f7a8b-XxYyZz012345`. The trust model: **only the app can
publish** (write-locked behind a token), and **reading requires knowing the
topic string** — same model as ntfy.sh, minus its public rate limits.
Users never log in to ntfy; the in-app Notifications tab walks them through
subscribing.

On the ntfy service (Coolify), set in its config/env:

```
auth-file: /var/lib/ntfy/auth.db          # NTFY_AUTH_FILE
auth-default-access: deny-all             # NTFY_AUTH_DEFAULT_ACCESS
behind-proxy: true                        # NTFY_BEHIND_PROXY
```

Then once, in a shell on the ntfy container:

```bash
ntfy user add --role=user jobwatch-publisher   # prompts for a password
ntfy access jobwatch-publisher "jw-*" write-only
ntfy token add jobwatch-publisher              # → NTFY_TOKEN in Coolify
ntfy access everyone "jw-*" read-only          # anonymous read on jw-* topics
```

If your ntfy URL differs between the server and phones (internal vs public),
set `NTFY_PUBLIC_URL` to the phone-reachable one; the setup guide shows it.

### 4. First run

Open the app URL → **Create account** (invite code = `WEBHOOK_TOKEN`) →
confirm via the email → lands on **/welcome**, a three-step setup guide
(searches → criteria → resume, all optional to fill by hand). At any point
"I'll do this later" drops straight into Settings, and `/welcome` itself is
always reachable again — it pre-fills from whatever's already saved.

1. **Criteria** — add searches and paste your fit criteria. Not sure what to
   write? Answer a handful of plain-language questions and an LLM drafts it
   for you, or start from one of the built-in examples, or paste rough notes
   and hit **Improve with AI** to have it restructured.
2. **Resume** — upload a PDF/DOCX (an LLM converts it to Markdown), answer a
   few questions to draft one from scratch, or paste Markdown directly.
3. **Notifications** — follow the ntfy steps, then hit *Send test
   notification*.

Users who never get a test notification through aren't left in the dark: a
**daily email digest** of new matches above their notify threshold goes out
once a day (at `DIGEST_HOUR_UTC`; capped at 20 rows, dashboard link for the
rest). The default mode is *Auto* — the digest emails only accounts that
never confirmed a successful ntfy test, so nothing changes for users whose
push notifications work. Settings → Notifications can force it *On*
(digest alongside push) or *Off* (never email matches).

Settings → Criteria/Resume carry the same AI-assist tools (interview,
"Improve with AI", examples, a "what makes good criteria?" panel) for anyone
who skips the wizard or wants to revise later. None of it auto-saves — every
draft lands in the form for review, and only the existing Save button writes
it.

The poll loop runs every `POLL_MINUTES` and can be paused/triggered from the
dashboard. Ops escape hatch without a browser session:

```bash
curl -X POST -H "Authorization: Bearer $WEBHOOK_TOKEN" \
     https://jobwatch.yourdomain.com/poll
```

## Dashboard

The root URL (after login) lists every scored posting for **your** account:
fit %, the model's rationale, the effort/lifestyle estimate, posting age,
when jobwatch found it, and download links for tailored resumes. A toggle
switches between notified-level matches (≥70%) and everything scored — the
latter is the view for tuning criteria or thresholds.

The effort line is defined by your *Effort prompt* in Settings — e.g.
estimate hours/week and grind-vs-chill, or focused hours/day, flexibility,
stress, and kid-compatibility. Rough guesses from posting language, not
ground truth.

## Feedback

A small "Feedback" button rides along on every page (logged in or not —
injected once in `presentation/html/templates.py`'s `page()` shell), for
beta testers to flag bugs or ideas without leaving the page. Submissions
land in the `feedback` table, show up in `/admin`'s Feedback tab, and get
rolled into the weekly signups email (see below). Rate-limited the same way
signup is (burst limiter + `FEEDBACK_PER_IP_PER_DAY` durable per-IP daily
cap) since it's reachable while logged out; message length is capped at
`FEEDBACK_MESSAGE_MAX_CHARS`.

## Job sources

jobwatch searches [Adzuna](https://developer.adzuna.com)'s job-search API as
the primary source when `ADZUNA_APP_ID`/`ADZUNA_APP_KEY` are set — free tier,
~250 calls/day, no scraping fragility. LinkedIn/Indeed via JobSpy (`SITES`
above) is now a **best-effort supplement**: it fills in whatever Adzuna
didn't already cover for a search, and a `JobSpy` outage or block never
blocks Adzuna results from landing. Leave the Adzuna keys unset and jobwatch
behaves exactly as before — JobSpy only, no signup required.

- Get keys at <https://developer.adzuna.com/> (free signup, instant
  approval) — `ADZUNA_APP_ID` and `ADZUNA_APP_KEY`.
- `JOB_SOURCES` controls which sources run and in what order (results are
  merged in this order, so the first source to fill a search's
  `results_wanted` budget short-circuits the rest). Defaults to
  `adzuna,jobspy` once both Adzuna keys are set, `jobspy` alone otherwise —
  set it explicitly only to reorder or drop a source.
- Each source is US-only for now (Adzuna's API path hardcodes the `/us/`
  country segment); international support is a later addition.
- **Circuit breaker**: a source that fails `SCRAPE_BREAKER_THRESHOLD`
  searches in a row is skipped entirely for `SCRAPE_BREAKER_COOLDOWN_MIN`
  minutes rather than eating a timeout on every subsequent search — a
  success (from any source) resets its counter.
- **Cross-source dedupe**: the same real posting surfacing from two
  different sources (different ids, so the usual seen-job check can't catch
  it) is deduped by a `company+title+city` fingerprint — whichever source
  is listed first in `JOB_SOURCES` wins, and a later duplicate within 14
  days is silently skipped rather than shown twice.

## Running cheap (or free)

The two AI workloads have very different volumes, so they use different auth:

| Workload | Volume | Backend | Cost |
|---|---|---|---|
| Scoring | every new posting (~50–150/day/user) | OpenRouter, free-tier model (`:free` suffix) | $0 |
| Scoring | same | OpenRouter, every job scored by `OPENROUTER_MODEL` (no triage prefilter) | ~$0.50–2/mo |
| Scoring | same | Optional two-tier cascade — `SCORER_TRIAGE_MODEL` rejects the obviously-bad jobs cheaply, `SCORER_ESCALATION_MODEL` scores the rest for real | cuts the single-pass cost roughly in proportion to your reject rate; off by default, see the cascade note above the quota table |
| Scoring | same | `SCORER_BACKEND=claude-code` (subscription) | $0, but slow + shares your quota window |
| Tailoring | only when someone taps the button, capped monthly per tier (`TAILOR_MONTHLY_BASIC`/`TAILOR_MONTHLY_PREMIUM`) | `TAILOR_BACKEND=anthropic` (default, metered `ANTHROPIC_API_KEY`) or `openrouter` | metered — a handful of calls/day, cheap but not free |
| Resume import | once per upload, capped at `UPLOAD_MONTHLY` | OpenRouter free model (`RESUME_CONVERT_MODEL`) | $0 |
| Onboarding assist | only when someone uses it, capped at `ONBOARD_MONTHLY` | OpenRouter, `ASSIST_MODEL` (defaults to Gemini Flash) | ~$0/mo at this volume |

**Recommended: OpenRouter free model for scoring = $0/month for the
high-volume workload.** Tailoring is low-volume (a button tap, not a
per-posting scan) but always metered — there's no subscription-token path
for it. `SCORER_BACKEND=claude-code` is the only place a Claude subscription
token (`CLAUDE_CODE_OAUTH_TOKEN`) applies; it runs headless `claude -p` under
your existing subscription for scoring specifically, at the cost of being
slower and sharing your subscription's quota window. If the free scoring
model gets rate-limited or scores sloppily, switch `OPENROUTER_MODEL` to
Gemini Flash for pocket change instead.

To get the subscription token for `SCORER_BACKEND=claude-code`: on your Mac
(where Claude Code is already logged in), run `claude setup-token`, and
paste the result into `CLAUDE_CODE_OAUTH_TOKEN` in Coolify. Tokens expire
after roughly a year; regenerate if scoring starts failing with auth errors.

## Security model (quick tour)

- Passwords: argon2id. Sessions: 32-byte random cookies, sha256-hashed at
  rest, `HttpOnly` + `SameSite=Lax`, 30-day TTL.
- Email confirmation/reset tokens: 32-byte, sha256-hashed, single-use,
  24h/1h expiry. Signup/login/forgot responses don't reveal whether an
  email has an account.
- The buttons inside ntfy notifications carry a per-user **action token**
  scoped to exactly two things: trigger tailoring and fetch tailored PDFs.
  It lives in phone notification history — if a phone is lost, regenerate
  it in Settings → Account and old buttons die.
- Topic leaked? Settings → Notifications → *Regenerate topic* (devices must
  re-subscribe).

### LLM abuse containment

User-supplied text (criteria, effort prompt, resume, and now the onboarding
assist inputs) flows into LLM prompts, so a hostile user could try prompt
injection to run arbitrary generations on the shared API keys. Injection
can't be fully prevented, so the design makes it not worth doing:

- **Quotas**: per-user monthly, tiered caps — the shared tailor/cover budget
  (`TAILOR_MONTHLY_BASIC` 10 / `TAILOR_MONTHLY_PREMIUM` 150, the expensive
  model), scoring (`FREE_SCORE_MONTHLY` 1000 / `BASIC_SCORE_MONTHLY` 30000 /
  `PREMIUM_SCORE_MONTHLY` 50000; over-cap jobs stay unscored and retry), resume
  import (`UPLOAD_MONTHLY` 30) and onboarding assist (`ONBOARD_MONTHLY` 30, flat
  across tiers). A per-user daily `SCORE_DAILY_LIMIT` safety cap sits underneath.
  Max 100 searches/profile.
- **Input caps**: criteria ≤ 8k chars, effort prompt ≤ 2k, resume ≤ 50k —
  bounds tokens per call. Interview answers are validated server-side against
  a fixed allowlist of question ids before they ever reach a prompt; unknown
  keys are dropped and each answer is length-capped.
- **Narrow outputs**: the scorer emits fixed JSON, rationale truncated to
  300 chars, `max_tokens` 1500 — useless as a free-inference channel. Tailor
  output only ever returns to the requesting user, capped at 10/day. Assist
  results are never auto-saved — they land back in the form for the user to
  review, and the existing save endpoints re-validate length caps regardless.
- **Hardened prompts**: user text and job descriptions (untrusted third-party
  content!) are wrapped in data tags with explicit ignore-embedded-instructions
  rules; the assist prompts (`jobwatch/infrastructure/assist_llm.py`)
  additionally neutralize literal tag characters inside user text so it
  can't fake a tag close and smuggle in fresh instructions. A speed bump,
  not a wall — the quotas are the real defense.
- **Detection, not prevention** (`infrastructure/prompt_guard.py`) <!-- updated by /doc-it -->:
  a curated regex bank flags known injection/jailbreak phrasing in
  user-supplied text (criteria, effort prompt, resume, assist inputs) and
  reports a Sentry event (`event_type` tag `jailbreak_input`) plus a log
  line — it never blocks the request. If the model's output *also* fails
  the `_require_shape` check on already-flagged input, a second, stronger
  event (`jailbreak_output_shape`) is reported — the combination that means
  an attempt partially got through. This is the camera watching the wall
  above, not the wall itself.

**If you open signups beyond your household**: set an `ANTHROPIC_API_KEY`
spend limit in the Anthropic console (tailoring is metered by default, so
this key already exists — cap it) and a key-level credit limit for
`OPENROUTER_API_KEY` at https://openrouter.ai/keys. If you've also opted
into `SCORER_BACKEND=claude-code` for scoring, drop
`CLAUDE_CODE_OAUTH_TOKEN` back to the metered `openrouter`/`anthropic`
scorer instead — a personal subscription token shared with strangers is
both a terms-of-service problem and an unbounded quota drain.

### Per-user monthly spending caps (optional)

The quotas above cap *call counts*; this caps actual *dollars*, per user,
per calendar month — useful once more than one person shares the account.
It's off by default and, when on, fully invisible to end users (nobody
brings their own key).

Set `OPENROUTER_MANAGEMENT_KEY` to a "Management API Key" you create once in
the [OpenRouter dashboard](https://openrouter.ai/settings/provisioning-keys)
(a one-time admin step, distinct from the regular `OPENROUTER_API_KEY` used
for actual completions — the management key can only create/inspect other
keys, never call a model itself). Once set, the app auto-provisions one
scoped, capped OpenRouter key per user the first time they trigger an
OpenRouter call — actually **two** scoped keys, split so the expensive extras
can't starve the cheap evaluation workload: `USER_EVAL_CREDIT_LIMIT` (default
`$3.00`) for scoring and `USER_PREMIUM_CREDIT_LIMIT` (default `$5.00`, falling
back to the legacy `USER_MONTHLY_CREDIT_LIMIT`) for tailoring/cover/assist/import
— both with OpenRouter's own automatic monthly reset, no cron job on our side.

Once a user's personal key hits its cap, OpenRouter rejects every further
request on that key with `402`.

**If your OpenRouter account has zero-data-retention (ZDR) enforced
account-wide** (Settings → Privacy — common for a business/team account),
this matters a lot: `:free` models generally have no ZDR-compliant provider
endpoint, so OpenRouter's router has nowhere allowed to send the request and
a free-tier fallback just 402s again ("no allowed providers") instead of
degrading. Verify any model you configure with the ZDR endpoint list —
public, no auth needed:

```
curl https://openrouter.ai/api/v1/endpoints/zdr | python3 -m json.tool
```

...and check your model's `model_id` shows up with at least one provider
endpoint (more than one is better — a single-provider model is a single
point of failure for that workload). `DEFAULT_FALLBACK_MODEL`
(`meta-llama/llama-3.3-70b-instruct`) was verified this way and had 11
independent ZDR provider endpoints as of 2026-07; re-check before changing
it, since OpenRouter's ZDR provider set shifts over time.

What happens on a 402 differs by workload:

- **Scoring** does not fall back at all. It raises immediately and that
  user's scoring simply stops until their cap resets next calendar month —
  their status shows "monthly LLM budget reached — scoring resumes on the
  1st", and unscored jobs stay `NULL` and retry every poll cycle (a 402
  probe is free, so this costs nothing while waiting).
- **Tailoring** (only when `TAILOR_BACKEND=openrouter`), **cover letters**,
  **onboarding assist**, and **resume import** *do* fall back — to the
  shared `OPENROUTER_API_KEY` plus a paid, ZDR-verified model
  (`TAILOR_FALLBACK_MODEL` / `ASSIST_FALLBACK_MODEL` /
  `RESUME_CONVERT_MODEL`; **not** a `:free` model anymore). Since that
  fallback now spends real shared-account money, it's rationed per user per
  day by `FALLBACK_DAILY_LIMIT` (default 5) — once that's also spent for the
  day, the action fails with a clear "monthly LLM budget reached" message
  instead of a further silent fallback attempt.

There's currently no in-app "usage remaining" indicator — check a user's
spend from the OpenRouter dashboard if needed (their key is named
`jobwatch-{user_id}`).

**Env var rename note**: `SCORER_FREE_MODEL` / `TAILOR_FREE_MODEL` /
`ASSIST_FREE_MODEL` were renamed to `SCORER_FALLBACK_MODEL` /
`TAILOR_FALLBACK_MODEL` / `ASSIST_FALLBACK_MODEL` (new defaults are the
ZDR-verified paid model above, not a `:free` model). The old names still
work as deprecated aliases — if both are set, the new name wins — but
should be migrated; they may be removed in a future release.

**Subscription-token guard**: if `CLAUDE_CODE_OAUTH_TOKEN` is set (see
`SCORER_BACKEND=claude-code` above) *and* billing is enabled (`STRIPE_SECRET_KEY`
set), the app logs a loud startup error — a personal Claude subscription
token must never serve paying users — but does not crash. Fix by switching
that workload back to a metered key before accepting payments.

## Tuning

- **Searches and criteria** live in Settings → Criteria. Search terms are
  deliberately broad — the scoring pass does the real filtering, so the
  criteria prose is the highest-leverage knob.
- **Too many/few notifications**: adjust the notify threshold (default 70),
  or `POLL_MINUTES`.
- **Master resume**: Settings → Resume. Keep it overstuffed — tailoring
  curates a subset per job. Tailored copies (md + pdf) accumulate in the
  `/data/tailored` volume.
- **Scoring cost**: ~1–2k tokens per job. The `hours_old: 24` scrape window
  keeps re-scanning bounded.
- **Usage**: Settings → Usage shows today's count against each daily quota
  (tailor/cover/upload/assist/score) plus, when the per-user OpenRouter
  credit cap is on, month-to-date spend against the `$5`/mo cap
  (`GET /api/usage` for the raw JSON). Hitting the monthly cap pauses
  scoring until it resets on the 1st; tailoring, cover letters, AI assist,
  and resume upload instead fall back to a cheaper budget model, capped at
  `FALLBACK_DAILY_LIMIT` generations/day.

## Ops: backups & restore

Two things are worth backing up: the **database** (accounts, profiles, jobs,
history) and `/data/tailored` (user-edited tailored documents — **not**
regenerable; the LLM won't produce the same output twice).

- **Database.** On **SQLite** (default) the db is `jobwatch.db` on the `/data`
  volume — back the volume up (Coolify volume backup, or snapshot the host).
  On **Postgres** use the Coolify Postgres resource's built-in scheduled
  backups (`pg_dump` → S3). (The old litestream SQLite-replication sidecar was
  removed with the Postgres move.)
- **Tailored files — rclone**: an opt-in daily `rclone sync /data/tailored →
  $RCLONE_REMOTE` loop, gated behind `COMPOSE_PROFILES=backup` (set it plus the
  `RCLONE_*` env vars and redeploy). Worst case loses one day of tailored docs,
  acceptable for this data. Unaffected by the backend choice — these files live
  on the volume either way.

**Restore.** SQLite: drop the backed-up `jobwatch.db` into an empty `/data`
before starting the app. Postgres: restore the `pg_dump` into the Postgres
resource. Either way, restore tailored files with `rclone sync $RCLONE_REMOTE
/data/tailored` (direction reversed). When to run it: volume/host loss, a
corrupt db (`/health` returning 503 `degraded`), or a botched migration.

### SQLite → Postgres cutover

Moving the DB to a dedicated Postgres container (own resources + backups, and
it lets the poll worker run as a separate container without two processes
sharing one SQLite file). Every step is reversible until the last:

1. Create a Postgres resource in Coolify; set `DATABASE_URL` on the app. The
   app still runs on SQLite (`USE_LEGACY_DB` still `true`) — zero change.
2. Run the self-verifying migration: `COMPOSE_PROFILES=migrate docker compose
   up db-migrate`. It copies SQLite → Postgres read-only and verifies every
   table (row counts + checksums), exiting non-zero on any mismatch. The app
   keeps serving on SQLite throughout. Do **not** proceed unless every table
   reports `PASS`.
3. Flip: set `USE_LEGACY_DB=false`, `JOBWATCH_DISABLE_SCHEDULER=1` (web),
   `COMPOSE_PROFILES=worker`, and redeploy. Now web serves and the `worker`
   container polls, both on Postgres.
4. **Rollback** (immediate post-flip only): set `USE_LEGACY_DB=true` and
   redeploy — the SQLite file is untouched and current up to the cutover.
   Writes made after the flip live only in Postgres, so this is for a fast
   revert, not a days-later one; watch the first hours closely.

**Run the restore drill once before launch**: restore to a scratch
directory, point a local `JOBWATCH_DB` at it, boot the app, and check
`/health` returns `{"status": "ok"}` and the dashboard renders. A backup
you've never restored is a hope, not a backup.

`/health` itself is a live probe, not a static string: every request does
a real `SELECT` + write to the db (`poll_state` key `health_probe`) and
returns 503 `{"status": "degraded"}` if that fails — point your uptime
monitor at it and it will catch a full disk, a locked/corrupt db, or a
missing volume, not just a dead process.

## Known sharp edges

- **LinkedIn scraping breaks periodically.** JobSpy hits public guest
  endpoints; LinkedIn changes them and rate-limits by IP. When it breaks,
  Indeed keeps working (most postings cross-list) — update `python-jobspy`.
  Persistent LinkedIn 429s → increase `POLL_MINUTES`.
- **Free-tier OpenRouter models** are rate-limited and occasionally return
  malformed output; the scorer tolerates prose-wrapped JSON and logs
  failures (job is stored, just not notified). Frequent `scoring error`
  logs → switch models.
- **One scheduler, per-user pause.** A single APScheduler loop drives every
  account's polling, but pause/resume on the dashboard is per-user
  (`ProfileRepo.set_poll_paused`) — pausing your own polling doesn't affect
  anyone else sharing the instance.
- **Legacy data**: on first boot after the multi-user upgrade, the old
  single-user `jobs`/`tailor_history` tables are renamed to `*_legacy` and
  never read again. Jobs repopulate within a day.

## Architecture

<!-- updated by /doc-it -->
> Deeper docs: [`docs/architecture.md`](docs/architecture.md) (runtime topology —
> processes, DB backends, poll cycle, cross-process state) and
> [`docs/python-modules.md`](docs/python-modules.md) (package map, use-case
> catalog, HTTP endpoints). Release history in [`CHANGELOG.md`](CHANGELOG.md).

`jobwatch/` is a layered ("clean") architecture: each layer depends only on
the layers below it, never sideways or up. The entry points
(`jobwatch/app.py`, `jobwatch/main.py`) sit outside the layers entirely —
they're the only code allowed to reach into every layer, since something has
to assemble the FastAPI app and start the scheduler.

| Layer | Contains | Depends on |
|---|---|---|
| `domain` | Entities (`Job`, `Profile`, `User`, ...), value objects, domain errors, and the repository/gateway **Protocols** every other layer implements or consumes. No FastAPI, no SQL, no HTTP. | nothing (stdlib + typing only) |
| `application` | Use cases — one class per user-visible action (`SignUp`, `TailorResume`, `RunPollCycle`, `GetDashboard`, ...), each taking its dependencies as constructor Protocol params. | `domain` |
| `infrastructure` | Adapters that implement domain Protocols against real systems: `sqlite/` (repos), `openrouter/` + `*_llm.py`/`tailoring.py` (LLM gateways), `resend_email.py`, `ntfy_notifier.py`, `pandoc_renderer.py` (PDF/DOCX), `jobspy_source.py`/`search_runner.py` (scraping), `apscheduler_runner.py`. | `domain`, `container.config` |
| `presentation` | FastAPI routers (`http/*_routes.py`) and HTML rendering (`html/*.py`) — the HTTP-facing shell. Routers resolve use cases through `container.wiring` rather than constructing them. | `application`, `domain`, `container` (both `config` and `wiring`) |
| `container` | The composition root: `config.py` (every `os.environ` read, in one place) and `wiring.py` (constructs every real adapter and wires them into use-case singletons — the one file that shows the whole object graph). | everything (that's the point) |

**The dependency rule**: an inner layer never imports an outer one. `domain`
imports nothing project-local. `application` imports only `domain` —
never an adapter, a router, or `container`. `infrastructure` imports
`domain` (the Protocols it implements) and `container.config` (settings),
never `application`/`presentation`/`container.wiring`. `presentation`
imports `application`, `domain`, and `container` (routers call
`wiring.<use_case>.execute(...)` since plain functions registered on an
`APIRouter` can't receive constructor-injected singletons the way
application-layer classes do — see `jobwatch/presentation/__init__.py`'s
docstring for why that's a deliberate exception, not a smell).

**How it's enforced**:
- `pyproject.toml`'s `[tool.importlinter]` contracts are the machine-checked
  version of the table above — two `layers` contracts for the two top-down
  branches (`presentation → application → domain`, and
  `infrastructure → domain`) plus three `forbidden` contracts that protect
  `container.wiring` from `domain`/`application`/`infrastructure` (import-
  linter has no "only X may import Y" contract type, so the rule is
  expressed as its inverse). Run via `make lint` or `.venv/bin/lint-imports`.
- `tests/test_architecture.py` is a second, independent AST-based check
  (predates import-linter in this repo, kept because it catches direct-
  import violations that a transitive dependency-graph tool like
  import-linter's `forbidden` contract can't cleanly express — e.g.
  "presentation must not import `jobwatch.infrastructure` directly," which
  would otherwise false-positive on the legitimate
  `presentation → wiring → infrastructure` chain).
- CI (`.github/workflows/ci.yml`) runs both `lint-imports` and `pytest` on
  every push/PR. `make check` runs the same two locally.

**Adding a feature** (new use case): does it need a new domain concept
(entity/value/error) or a new Protocol (repo/gateway) in `domain/`? Add
that first. Then write the use case in `application/` against the
Protocol(s), not a concrete adapter. Wire a real instance of it into
`container/wiring.py` (construct any new adapter there too, if the use case
needs one that doesn't exist yet). Finally add/extend a router in
`presentation/http/` that calls `wiring.<use_case>.execute(...)`.

**Swapping an implementation**:
- **New database**: implement the relevant `domain.repositories` Protocols
  in a new `infrastructure/<newdb>/` package (mirror `infrastructure/sqlite/`
  — one module per repo), then swap the imports/construction in
  `container/wiring.py`. Nothing in `application`/`presentation` changes.
- **New job source**: implement `domain.gateways.SearchRunner` /
  `JobSource` against the new board, then swap it in in `wiring.py` next to
  `JobBoardSearchRunner`.
- **New frontend**: `application` use cases already return plain DTOs
  (`application/_dto.py`) rather than HTML/JSON — a new frontend (a JSON
  API, a CLI, a different template engine) consumes those DTOs through its
  own `presentation/`-equivalent layer without touching `application` or
  below.

## License

[MIT](LICENSE). Bundled assets keep their own licenses: the fonts in
`static/fonts/` are under the SIL Open Font License, and TOAST UI Editor in
`static/toastui/` is MIT.
