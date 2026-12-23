"""Static onboarding content + shared HTML/JS fragments used by both the
settings Criteria/Resume tabs and the /welcome wizard: example templates,
placeholder text, the "what makes good criteria?" help panel, the two
interview question sets, and the assist toolbar (Improve / interview / undo).

Kept in one module so settings_ui.py and wizard_ui.py render identical
behavior instead of drifting.
"""
import json

# --------------------------------------------------------------- templates

TEMPLATES = [
    {
        "id": "office_admin_generalist",
        "label": "Office / administrative / general professional",
        "criteria": """Candidate: [office manager / administrative assistant / \
coordinator / general professional], [N years] experience in [industry, or \
"a range of industries"].

HARD REQUIREMENTS (score 39 or below if violated):
- Remote, OR hybrid/onsite within [commute radius] of [Your City, ST].
- Full-time (or [part-time, if applicable]) W-2 employment — not \
commission-only or 1099 contract, unless the candidate wants that.
- [Core tools the candidate uses — e.g. Microsoft Office, Google Workspace, \
QuickBooks] must be listed or clearly implied by the posting's day-to-day \
tasks.

STRONG PREFERENCES (weigh heavily in score):
- Organizations known for [reasonable workload / clear processes / low \
turnover].
- A growth path toward [office manager / operations / project \
coordination], if the candidate wants advancement.
- [Industries you care about — e.g. healthcare, education, nonprofit, \
professional services].

DISQUALIFIERS:
- MLM, commission-only sales, or "be your own boss" postings.
- Roles requiring the candidate to buy their own equipment, training, or \
leads upfront.

COMPENSATION:
- Needs a base salary (or hourly-equivalent) floor of about $[X]. If comp \
is listed and clearly below that, cap fit at 55. If comp isn't listed, \
don't penalize.""",
        "effort_prompt": (
            "Estimate day-to-day workload: rough hours/week, whether the "
            "pace sounds steady or high-pressure, and how much of the role "
            "is repetitive admin work vs varied responsibilities. Format "
            "like: '~40 hrs/wk, steady pace, varied tasks'."
        ),
    },
    {
        "id": "senior_swe_remote",
        "label": "Senior software engineer, remote-flexible",
        "criteria": """Candidate: senior software/frontend engineer, N years experience. \
Comfortable with [your core stack — e.g. React/TypeScript], performance work, \
complex UI, 0-to-1 product builds.

HARD REQUIREMENTS (score 39 or below if violated):
- Fully remote, OR hybrid with at most 2 days/week onsite within about 1 hour \
of [Your City, ST].
- Mid-level to senior individual-contributor roles — not junior, not \
management-only.
- [Primary discipline] must be a primary responsibility, not incidental — \
e.g. frontend/UI work must be at least half the role.

STRONG PREFERENCES (weigh heavily in score):
- Mission-driven work in [industries you care about — healthcare, climate, \
education, etc.].
- Product-focused engineering, not growth-hacking or adtech.
- Startup or startup-like pace and team size.

DISQUALIFIERS:
- Engagement-optimization, gambling, or pure adtech products.
- Roles demanding a tech stack you don't have and don't want to learn on \
the job.

COMPENSATION:
- Needs a base salary floor of about $150k. If comp is listed and clearly \
below that, cap fit at 55. If comp isn't listed, don't penalize.""",
        "effort_prompt": (
            "Estimate workload and lifestyle for a senior engineer with N "
            "years of experience: rough hours/week, pace (grind vs "
            "sustainable), and alignment with mission-driven product work. "
            "Format like: '~45 hrs/wk, sustainable pace, good mission fit'."
        ),
    },
    {
        "id": "entry_level_remote",
        "label": "Remote-friendly, entry-level / career change",
        "criteria": """Candidate: seeking a fully remote role; background is outside \
traditional office work.

BACKGROUND (use this to judge whether the candidate qualifies):
- [X years] in [customer-facing / service work — e.g. retail, hospitality]: \
strong communication, working under pressure, handling logistics.
- [Other relevant experience — e.g. ran a small side business, volunteer \
leadership] showing self-management and organization.
No traditional office experience or specialized degree — roles asking for \
"customer service experience," "general work experience," or demonstrated \
organization/leadership are ones the candidate QUALIFIES for; don't treat \
those as disqualifying.

HARD REQUIREMENTS (score 39 or below if violated):
- 100% remote. No hybrid, no onsite.
- Entry-level or "no experience required," or roles where the candidate's \
background above satisfies the ask. Roles demanding a specific degree or \
3+ years of specialized experience are disqualified.
- Legitimate employment — aggressively score down anything resembling an \
MLM, commission-only sales, "be your own boss," or vague "earn from home" \
postings (score 0-25).

STRONG PREFERENCES:
- Flexible or asynchronous hours; part-time welcome.
- Roles where the candidate's background is an asset: customer support, \
scheduling/coordination, community management, data entry.
- W-2 with any benefits is a plus but not required.

DISQUALIFIERS:
- MLM, pyramid schemes, pay-to-start postings.""",
        "effort_prompt": (
            "Estimate day-to-day demands: roughly how many hours/day of "
            "focused attention, whether hours are flexible/async, and "
            "stress level (low/medium/high). Format like: '~4 hrs/day, "
            "flexible async, low stress'."
        ),
    },
    {
        "id": "career_changer_tech",
        "label": "Career-changer into tech (bootcamp / self-taught)",
        "criteria": """Candidate: transitioning into software engineering from a \
non-tech background via [bootcamp / self-study / a CS certificate], with \
[N months/years] of hands-on project experience.

BACKGROUND (use this to judge whether the candidate qualifies):
- Completed [bootcamp name or "an intensive self-directed program"] covering \
[e.g. JavaScript/React/Node, or Python/Django].
- Built [N] portfolio projects demonstrating full-stack ability — treat these \
the same as professional experience when judging fit for junior/associate roles.
- Prior career in [prior field] is a plus for domain-specific roles (e.g. \
fintech if prior career was in finance) but not required.

HARD REQUIREMENTS (score 39 or below if violated):
- Junior, associate, or "no prior tech experience required" engineering roles. \
Mid-level+ or senior roles requiring 3+ years of professional software \
experience are disqualified.
- Remote or hybrid (up to 3 days/week onsite) within [commute radius of Your \
City, ST].
- Willing to accept mentorship-heavy environments — roles explicitly noting \
"training provided" or "will mentor" should score higher, not lower.

STRONG PREFERENCES:
- Structured onboarding/mentorship program.
- Small-to-mid-size companies where a junior engineer gets broad exposure \
rather than one narrow ticket queue.

DISQUALIFIERS:
- Roles demanding a CS degree with no exceptions, or 3+ years of professional \
experience with no bootcamp-equivalent path.
- Unpaid or "equity only" internships.

COMPENSATION:
- Needs at least $X base salary. If listed and clearly below that, cap fit \
at 50; if unlisted, don't penalize.""",
        "effort_prompt": (
            "Estimate onboarding load for a junior engineer new to the "
            "industry: how much ramp-up/mentorship the role implies, "
            "expected hours/week, and whether the pace sounds sustainable "
            "for someone still building fundamentals. Format like: "
            "'~40 hrs/wk, structured onboarding, sustainable pace'."
        ),
    },
    {
        "id": "manager_lead",
        "label": "Engineering manager / team lead",
        "criteria": """Candidate: engineering manager / tech lead with [N years] \
managing or leading engineers, plus [M years] as an individual contributor \
before that. Comfortable with [people management, roadmap ownership, \
hiring, 1:1s] and still hands-on enough to unblock the team technically.

HARD REQUIREMENTS (score 39 or below if violated):
- People-management or tech-lead-manager roles with direct reports (at \
least [N] engineers). Pure individual-contributor roles with no management \
scope are disqualified — this candidate is not looking to step back to IC.
- Remote or hybrid within [commute radius of Your City, ST].
- Team size and scope roughly matching [N-M direct reports] — avoid roles \
that are a significant step down in scope (e.g. managing 1 person) or a \
significant step up (e.g. director-level, managing other managers) unless \
explicitly framed as a growth path.

STRONG PREFERENCES:
- Still expects some hands-on technical involvement (code review, \
architecture decisions), not pure people-ops.
- Company stage/size: [e.g. Series B-D startup, 50-500 engineers].
- Mission-driven or product area the candidate cares about: [industries].

DISQUALIFIERS:
- Roles that are individual-contributor with "lead" in the title but no \
actual reports or management scope (title inflation).
- Turnaround/crisis management situations with no stated support from above.

COMPENSATION:
- Needs a base salary floor of about $X. If listed and clearly below that, \
cap fit at 55; if unlisted, don't penalize.""",
        "effort_prompt": (
            "Estimate the management load: team size/scope implied by the "
            "posting, whether it sounds like a stable team or a rebuild/"
            "turnaround situation, and rough hours/week including people-"
            "management overhead. Format like: '~45 hrs/wk, stable team of "
            "6, moderate stress'."
        ),
    },
    {
        "id": "hybrid_onsite_ok",
        "label": "Hybrid/onsite-OK candidate (not remote-restricted)",
        "criteria": """Candidate: mid-to-senior [discipline] professional, N years \
experience, open to onsite or hybrid work — not restricted to fully remote \
roles. Based in or willing to relocate to [Your City, ST / region].

HARD REQUIREMENTS (score 39 or below if violated):
- Onsite, hybrid, or remote roles located in or within [commute radius] of \
[Your City, ST] — OR fully remote roles anywhere. Onsite/hybrid roles \
outside that radius with no relocation support are disqualified.
- Mid-level to senior IC roles in [primary discipline].
- If relocation is required, the posting must mention relocation \
assistance — otherwise treat as a hard requirement violation.

STRONG PREFERENCES:
- Hybrid schedules of 2-3 days/week onsite are preferred over 5 days \
onsite, but 5-days-onsite roles should still score reasonably if everything \
else fits well — don't penalize onsite as heavily as a remote-only \
candidate's criteria would.
- [Industries/company traits you care about].

DISQUALIFIERS:
- [Your standard disqualifiers — e.g. no MLM, no commission-only sales].

COMPENSATION:
- Needs a base salary floor of about $X, adjusted for cost of living if \
relocating. If comp is listed and clearly below that, cap fit at 55.""",
        "effort_prompt": (
            "Estimate day-to-day demands including commute/onsite "
            "expectations: days/week onsite, rough hours/week, and overall "
            "pace. Format like: '~42 hrs/wk, 3 days onsite, sustainable "
            "pace'."
        ),
    },
    {
        "id": "healthcare_clinical",
        "label": "Registered nurse / clinical, shift-based",
        "criteria": """Candidate: [RN / LPN / clinical role], [N years] experience, primarily \
[specialty — e.g. med-surg, ICU, ER].

HARD REQUIREMENTS (score 39 or below if violated):
- Onsite or hybrid within [commute radius] of [Your City, ST] — this is not a \
remote-eligible role for direct patient care; only score remote highly for \
case-management/telehealth-specific postings.
- Requires an active, unencumbered [state] RN license (or eligible for \
licensure by endorsement) — postings requiring a license the candidate \
doesn't hold are disqualified unless they explicitly sponsor licensure.
- Shift pattern must be [e.g. 3x12s, day shift only, no mandatory overtime] \
— postings requiring a shift outside this are disqualified.

STRONG PREFERENCES:
- [Specialty/unit] experience valued, e.g. ICU, ER, med-surg, L&D.
- Magnet-status or teaching hospitals, or systems known for [reasonable \
nurse-to-patient ratios / low turnover].
- Sign-on bonus or relocation assistance is a plus, not required.

DISQUALIFIERS:
- Per-diem-only or registry roles with no guaranteed hours, unless the \
candidate wants that.
- Roles with mandatory on-call beyond [N] nights/month.

COMPENSATION:
- Needs an hourly base of at least $[X]/hr, or annualized equivalent. If \
listed and clearly below that, cap fit at 50; if unlisted, don't penalize.""",
        "effort_prompt": (
            "Estimate shift demands: likely ratio/acuity for this unit, "
            "whether the schedule matches [3x12s / day shift], and overall "
            "physical/emotional load. Format like: '3x12 day shift, ICU "
            "acuity, high physical/emotional load'."
        ),
    },
    {
        "id": "sales_customer_success",
        "label": "Sales / account management / customer success",
        "criteria": """Candidate: [SDR / AE / customer success manager], [N years] closing or \
managing [SMB / mid-market / enterprise] accounts in [industry, e.g. SaaS].

HARD REQUIREMENTS (score 39 or below if violated):
- Base salary + variable (commission/bonus) comp structure — pure \
commission-only roles are disqualified.
- Remote, OR hybrid/onsite within [commute radius] of [Your City, ST].
- [Deal size / segment] roughly matching the candidate's experience — don't \
route enterprise-only roles at a candidate with SMB experience only, or the \
reverse, if that's a hard mismatch.

STRONG PREFERENCES:
- Warm/inbound-lead-heavy motion over 100% cold outbound, unless the \
candidate prefers outbound.
- [Industry/vertical] experience or interest.
- Established product with an existing customer base over pre-revenue/\
pre-PMF startups.

DISQUALIFIERS:
- MLM, timeshare, door-to-door, or any "unlimited earning potential" \
posting with no base salary.
- Roles requiring the candidate to buy their own leads, inventory, or \
training materials.

COMPENSATION:
- Needs an on-target-earnings (OTE) floor of about $[X], with at least $[Y] \
guaranteed base. If comp is listed and clearly below that, cap fit at 55; \
if unlisted, don't penalize.""",
        "effort_prompt": (
            "Estimate quota pressure and pace: rough deal cycle length, "
            "whether the role sounds quota-heavy/high-pressure or "
            "relationship-paced, and typical hours/week. Format like: '~45 "
            "hrs/wk, 30-day cycle, high quota pressure'."
        ),
    },
    {
        "id": "hourly_trades_logistics",
        "label": "Skilled trade / warehouse / logistics (hourly)",
        "criteria": """Candidate: [electrician / forklift operator / warehouse associate / CDL \
driver], [N years] experience, seeking onsite hourly work near [Your City, ST].

HARD REQUIREMENTS (score 39 or below if violated):
- Onsite, within [commute radius, e.g. 25 miles] of [Your City, ST] or [ZIP] \
— no remote/hybrid possible for this work.
- Shift is [1st / 2nd / 3rd shift, or "any shift OK"] — postings locked to a \
shift the candidate can't work are disqualified.
- [Certifications the candidate holds, e.g. forklift cert, CDL-A, OSHA 10] \
must satisfy what's required — don't disqualify for certs the candidate \
already has; do disqualify for certs they lack that the posting requires \
with no training offered.

STRONG PREFERENCES:
- Overtime available and paid at 1.5x, not "mandatory unpaid."
- Climate-controlled facility, or [specific physical-demand tolerance, e.g. \
no repeated lifting over 50 lbs].
- Weekly or bi-weekly pay.

DISQUALIFIERS:
- Roles requiring the candidate to pay for their own training, uniform, or \
equipment upfront.
- Temp-to-hire postings with no stated path or timeline to permanent, if \
the candidate wants permanent only.

COMPENSATION:
- Needs an hourly rate of at least $[X]/hr. If listed and clearly below \
that, cap fit at 50; if unlisted, don't penalize.""",
        "effort_prompt": (
            "Estimate physical demands and schedule: shift (1st/2nd/3rd), "
            "overtime expectations, and physical load (light/moderate/"
            "heavy lifting). Format like: '1st shift, occasional OT, "
            "moderate lifting'."
        ),
    },
    {
        "id": "marketing_creative",
        "label": "Marketing / content / creative",
        "criteria": """Candidate: [content marketer / copywriter / designer / social media \
manager], [N years] experience, portfolio available at [link].

HARD REQUIREMENTS (score 39 or below if violated):
- Remote, OR hybrid up to [N] days/week within [commute radius] of [Your \
City, ST].
- Individual-contributor creative/marketing role — not a pure \
people-management role, unless the candidate wants that.
- [Primary craft, e.g. writing/design/video] must be the main deliverable, \
not an incidental "wears many hats" catch-all with no creative focus.

STRONG PREFERENCES:
- In-house brand/product marketing over agency churn-and-burn, unless the \
candidate prefers agency variety.
- [Industries/company types the candidate cares about].
- Small, senior-heavy marketing team over a large committee-driven one.

DISQUALIFIERS:
- Roles paying in "exposure," revenue share only, or unpaid trial periods.
- Postings that are really sales/lead-gen roles mislabeled as marketing.

COMPENSATION:
- Needs a base salary floor of about $[X]. If comp is listed and clearly \
below that, cap fit at 55; if unlisted, don't penalize.""",
        "effort_prompt": (
            "Estimate creative workload and pace: rough output cadence "
            "(e.g. posts/articles/designs per week), whether it reads as "
            "high-volume/fast-turnaround or considered/slower, and hours/"
            "week. Format like: '~40 hrs/wk, 2-3 pieces/week, considered "
            "pace'."
        ),
    },
    {
        "id": "part_time_flexible",
        "label": "Part-time / flexible schedule / returning to work",
        "criteria": """Candidate: seeking part-time or flexible-schedule work, [N hrs/week \
target], returning to work after [a gap / caregiving / other reason — \
optional, only if relevant].

HARD REQUIREMENTS (score 39 or below if violated):
- Part-time (roughly [N-M] hours/week) or explicitly flexible/async hours \
— full-time-only postings with no part-time option are disqualified.
- Remote or hybrid, OR onsite only if within [commute radius] of [Your \
City, ST].
- No mandatory schedule outside [availability window, e.g. weekday daytime \
only] unless the posting is explicitly async.

STRONG PREFERENCES:
- Roles that name flexibility explicitly ("flexible hours," "set your own \
schedule," "async-friendly").
- [Prior experience/background] counts toward qualification — treat a gap \
in employment as neutral, not disqualifying.
- Benefits pro-rated for part-time is a plus, not required.

DISQUALIFIERS:
- Full-time-only roles with no stated part-time path.
- MLM, commission-only, or "flexible hours" postings that are actually \
unpaid or pay-to-start.

COMPENSATION:
- Needs an hourly-equivalent rate of at least $[X]/hr. If unlisted, don't \
penalize; if listed and clearly below that, cap fit at 50.""",
        "effort_prompt": (
            "Estimate whether the actual time commitment matches the "
            "stated part-time/flexible framing: implied hours/week, "
            "whether hours are truly flexible or fixed-shift-in-disguise, "
            "and overall pace. Format like: '~20 hrs/wk, genuinely "
            "flexible, low stress'."
        ),
    },
]

RESUME_TEMPLATES = [
    {
        "id": "example_swe_resume",
        "label": "Insert example resume (software engineer)",
        "markdown": """# Jordan Rivera
jordan.rivera@email.com · (555) 013-2847 · Austin, TX · linkedin.com/in/jordanrivera · github.com/jrivera

## Target role
Mid-level backend/full-stack software engineer, remote or hybrid.

## Experience

### Software Engineer — Northwind Analytics
*Austin, TX (hybrid, 2 days/week onsite) · March 2022 – Present*
- Built and maintained REST APIs (Python/FastAPI) serving ~2M requests/day for a B2B reporting dashboard.
- Led migration of a legacy monolith's billing module to a separate service, cutting deploy time from 40 min to 6 min.
- Wrote integration tests (pytest) that raised coverage on the billing module from 30% to 85%, catching two production-bound bugs before release.
- Mentored two new-grad hires through onboarding and their first on-call rotation.

### Junior Developer — BrightPath Software
*Remote · June 2020 – March 2022*
- Shipped customer-facing features in a Django + React app for a scheduling SaaS product used by ~1,200 small businesses.
- Owned the notifications pipeline (email/SMS via Twilio/SendGrid), reducing missed-appointment rate by 18%.
- Paired regularly with QA to reproduce and fix flaky end-to-end tests (Cypress).

## Skills
Python, JavaScript/TypeScript, SQL, FastAPI, Django, React, PostgreSQL, Redis, Docker, AWS (EC2, S3, RDS), Git, pytest, CI/CD (GitHub Actions)

## Education
B.S. Computer Science — University of Texas at Austin, 2020

## Projects
- **Habit tracker (side project):** Full-stack app (FastAPI + React + SQLite) with ~200 monthly active users; open source on GitHub.
- **Conference talk:** "Taming flaky E2E tests," local Python meetup, 2023.

## Extras
AWS Certified Developer – Associate. Volunteer mentor, local coding bootcamp alumni program.""",
    },
    {
        "id": "example_office_resume",
        "label": "Insert example resume (office / operations coordinator)",
        "markdown": """# Morgan Ellis
morgan.ellis@email.com · (555) 402-7761 · Columbus, OH · linkedin.com/in/morganellis

## Target role
Office manager / operations coordinator, hybrid or onsite.

## Experience

### Operations Coordinator — Bright Horizons Dental Group
*Columbus, OH (onsite) · August 2021 – Present*
- Manage day-to-day office operations for a 12-provider dental practice, including scheduling, vendor contracts, and supply ordering.
- Reduced patient no-show rate from 18% to 9% by redesigning the appointment-reminder workflow (text + email + call).
- Process biweekly payroll and benefits enrollment for 22 staff using Gusto and QuickBooks.
- Trained and onboarded 6 new front-desk hires over two years.

### Administrative Assistant — Heartland Property Management
*Remote · June 2019 – August 2021*
- Supported a team of 5 property managers handling 40+ residential units: lease paperwork, tenant communications, maintenance scheduling.
- Built a shared Google Sheets tracker for maintenance requests that cut average response time from 4 days to 1.
- Handled AP/AR for the office, reconciling monthly statements against the property management software (AppFolio).

## Skills
Microsoft Office (Excel, Outlook, Word), Google Workspace, QuickBooks, Gusto, AppFolio, scheduling & calendar management, vendor management, payroll processing, customer service

## Education
A.A. Business Administration — Columbus State Community College, 2019

## Extras
Notary Public (Ohio). Volunteer coordinator, local food pantry (2022–present).""",
    },
    {
        "id": "example_sales_resume",
        "label": "Insert example resume (sales / customer success)",
        "markdown": """# Priya Nair
priya.nair@email.com · (555) 228-4410 · Tampa, FL · linkedin.com/in/priyanair

## Target role
Account executive / customer success manager, SaaS or services, remote or hybrid.

## Experience

### Account Executive — Fieldstone Payments
*Tampa, FL (hybrid, 2 days/week onsite) · January 2022 – Present*
- Close new mid-market accounts ($5K–$40K ACV) for a B2B payments platform, carrying a $900K annual quota.
- Exceeded quota in 6 of the last 8 quarters, including 134% attainment in 2023.
- Built and ran a 45-day outbound sequence (cold call + email + LinkedIn) that became the team's standard playbook.
- Manage a pipeline of 60+ active opportunities in Salesforce, forecasting monthly with 90%+ accuracy.

### Customer Success Associate — Larkspur Software
*Remote · March 2020 – January 2022*
- Owned onboarding and renewals for a book of 80 SMB accounts on a project-management SaaS product.
- Improved renewal rate from 82% to 91% by introducing quarterly business reviews for at-risk accounts.
- Partnered with product on a churn-signal dashboard that flagged accounts to prioritize before renewal.

## Skills
Salesforce, HubSpot, outbound prospecting, discovery calls, contract negotiation, forecasting, account management, customer onboarding, Excel/Google Sheets

## Education
B.A. Communication — University of South Florida, 2019

## Extras
President's Club, Fieldstone Payments (2023). SPIN Selling certification.""",
    },
]

PLACEHOLDER_CRITERIA = """Who you are (one paragraph)…

HARD REQUIREMENTS (deal-breakers — score 39 or below if violated):
- e.g. fully remote only

STRONG PREFERENCES (weigh heavily, not deal-breakers):
- e.g. mission-driven, healthcare or education

DISQUALIFIERS:
- e.g. no commission-only sales, no MLM

COMPENSATION:
- e.g. needs a $X base salary floor"""

PLACEHOLDER_EFFORT = (
    "e.g. Estimate hours/week and pace (grind vs sustainable) for a "
    "candidate with N years of experience."
)

HELP_PANEL_HTML = """
<details class="help">
  <summary class="k acc">What makes good criteria?</summary>
  <div class="helpbody">
    <p class="hint">The scoring model applies this text literally on every posting —
      vague criteria produces vague scores. Examples below use
      <code>[bracketed placeholders]</code> like <code>[Your City, ST]</code> —
      replace every one with your own details before saving, or the model
      will score against a city/role/salary that doesn't exist and you'll
      quietly stop getting alerts. A few lines from a strong example,
      annotated:</p>
    <ul class="helpex">
      <li><code>fully remote OR hybrid ≤2 days near Denver, CO</code>
        <span>hard requirements are applied literally, so spell out the exact
          radius/day count — "flexible location" means nothing to the model</span></li>
      <li><code>needs a $150k base salary floor</code>
        <span>put salary floors under COMPENSATION with an actual number —
          "well paid" isn't something the model can check</span></li>
      <li><code>mission-driven work: healthcare, climate, education</code>
        <span>name industries or role traits — "good culture" or "interesting
          work" gives the model nothing to weigh</span></li>
      <li><code>DISQUALIFIERS: no MLM, no commission-only sales</code>
        <span>call out scams/dealbreakers explicitly — the model won't infer
          what you'd hate from what you like</span></li>
    </ul>
  </div>
</details>"""

# Autocomplete suggestions for the location field, fed to a custom combobox
# (location_combobox_js) styled to the editorial-dark theme rather than the
# browser's native <datalist> chrome. Free text stays allowed — the boards
# accept anything; this just speeds the common picks. Not exhaustive: the
# US metros + states + remote/country catch-alls newest job-seekers reach for.
LOCATION_OPTIONS = [
    "Remote", "Remote (US)", "United States",
    "New York, NY", "Brooklyn, NY", "Buffalo, NY", "Rochester, NY", "Albany, NY",
    "Los Angeles, CA", "San Francisco, CA", "San Jose, CA", "San Diego, CA",
    "Sacramento, CA", "Oakland, CA", "Irvine, CA",
    "Seattle, WA", "Portland, OR", "Boise, ID",
    "Austin, TX", "Dallas, TX", "Houston, TX", "San Antonio, TX", "Fort Worth, TX",
    "Denver, CO", "Boulder, CO", "Colorado Springs, CO",
    "Chicago, IL", "Detroit, MI", "Ann Arbor, MI",
    "Minneapolis, MN", "Milwaukee, WI", "Madison, WI",
    "Boston, MA", "Cambridge, MA", "Providence, RI", "Hartford, CT",
    "Portland, ME", "Manchester, NH",
    "Washington, DC", "Arlington, VA", "Alexandria, VA", "Richmond, VA",
    "Baltimore, MD", "Philadelphia, PA", "Pittsburgh, PA",
    "Newark, NJ", "Jersey City, NJ",
    "Atlanta, GA", "Charlotte, NC", "Raleigh, NC", "Durham, NC",
    "Nashville, TN", "Memphis, TN", "Charleston, SC", "Columbia, SC",
    "Miami, FL", "Orlando, FL", "Tampa, FL", "Jacksonville, FL",
    "New Orleans, LA", "Birmingham, AL",
    "Columbus, OH", "Cleveland, OH", "Cincinnati, OH", "Indianapolis, IN",
    "Louisville, KY", "St. Louis, MO", "Kansas City, MO",
    "Oklahoma City, OK", "Tulsa, OK", "Little Rock, AR",
    "Omaha, NE", "Des Moines, IA",
    "Phoenix, AZ", "Tucson, AZ", "Las Vegas, NV", "Salt Lake City, UT",
    "Honolulu, HI", "Anchorage, AK",
    "Canada", "Toronto, ON", "Vancouver, BC",
    "United Kingdom", "London, UK", "Remote (Europe)",
]

# Catch-alls the geocoder won't return (remote/whole-country) but users still
# want — the combobox prepends any that match the query, ahead of live
# Photon city results.
LOCATION_SPECIALS = ["Remote", "Remote (US)", "Remote (Europe)", "United States"]

# Column labels above the search rows; flex sizing mirrors .srow so each
# label sits over its input. Shared by settings and the welcome wizard.
SROW_HEAD_HTML = """
<div class="srow-head">
  <span class="h-term">search term</span>
  <span class="h-loc">location</span>
  <span class="h-rem"></span>
  <span class="h-n" title="results wanted per poll">results</span>
  <span class="h-h" title="max posting age in hours">age (hrs)</span>
  <span class="h-del"></span>
</div>"""


def location_combobox_js() -> str:
    """A custom autocomplete for the `.s-loc` inputs, themed to match the
    design system (native <datalist> chrome can't be styled). One delegated
    controller drives a single floating menu for every row — including rows
    added after load — and never blocks free-text entry.

    Progressive enhancement: on each keystroke it shows instant matches from
    the built-in list (plus remote/country specials), then a debounced call
    to /api/locations swaps in live Photon geocoder results. If that call
    fails or is disabled server-side, the built-in matches stand. Include
    once per page (both wizard + settings)."""
    return ("const LOCATION_OPTIONS = " + _js(LOCATION_OPTIONS) + ";\n"
            + "const LOCATION_SPECIALS = " + _js(LOCATION_SPECIALS) + ";\n" + r"""
(function(){
  let menu = null, input = null, items = [], idx = -1, suppress = false, timer = null;
  function build(){
    if (menu) return;
    menu = document.createElement('ul');
    menu.className = 'loc-menu';
    document.body.appendChild(menu);
    // mousedown fires before the input's blur, so the pick lands
    menu.addEventListener('mousedown', function(e){
      const li = e.target.closest('li'); if (!li) return;
      e.preventDefault(); pick(li.dataset.v);
    });
  }
  function place(){
    const r = input.getBoundingClientRect();
    menu.style.left = r.left + 'px';
    menu.style.top = (r.bottom + 3) + 'px';
    menu.style.minWidth = r.width + 'px';
  }
  function dedupe(list){
    const seen = {}, out = [];
    for (const o of list){ const k = o.toLowerCase();
      if (!seen[k]){ seen[k] = 1; out.push(o); } }
    return out;
  }
  function match(list, q){
    return list.filter(function(o){ return o.toLowerCase().indexOf(q) !== -1; });
  }
  function render(list){
    items = dedupe(list).slice(0, 8); idx = -1; draw();
  }
  function draw(){
    if (!items.length){ hide(); return; }
    build();
    menu.innerHTML = items.map(function(o,i){
      return '<li data-v="' + o + '"' + (i===idx?' class="on"':'') + '>' + o + '</li>';
    }).join('');
    place(); menu.classList.add('open');
  }
  function localFor(q){
    return match(LOCATION_SPECIALS, q).concat(match(LOCATION_OPTIONS, q));
  }
  function open(el){
    input = el; build();
    const q = el.value.trim().toLowerCase();
    render(localFor(q));                 // instant
    clearTimeout(timer);
    if (q.length >= 2){ timer = setTimeout(function(){ remote(el, q); }, 180); }
  }
  async function remote(el, q){
    try {
      const r = await fetch('/api/locations?q=' + encodeURIComponent(q));
      if (!r.ok) return;
      const data = await r.json();
      // ignore if focus moved or the query changed while in flight
      if (input !== el || el.value.trim().toLowerCase() !== q) return;
      const live = data.locations || [];
      if (live.length) render(match(LOCATION_SPECIALS, q).concat(live));
    } catch(e){ /* keep the local matches already shown */ }
  }
  function hide(){ if (menu) menu.classList.remove('open'); idx = -1; }
  function pick(v){
    if (input){
      // suppress the reopen the dispatched 'input' event would otherwise cause
      suppress = true;
      input.value = v;
      input.dispatchEvent(new Event('input', {bubbles:true}));
      suppress = false;
    }
    hide();
  }
  function isLoc(t){ return t && t.classList && t.classList.contains('s-loc'); }
  document.addEventListener('focusin', function(e){ if (isLoc(e.target)) open(e.target); });
  document.addEventListener('input', function(e){ if (!suppress && isLoc(e.target)) open(e.target); });
  document.addEventListener('focusout', function(e){ if (isLoc(e.target)) setTimeout(hide, 120); });
  document.addEventListener('keydown', function(e){
    if (!menu || !menu.classList.contains('open') || !isLoc(document.activeElement)) return;
    if (e.key === 'ArrowDown'){ e.preventDefault(); idx = Math.min(idx+1, items.length-1); draw(); }
    else if (e.key === 'ArrowUp'){ e.preventDefault(); idx = Math.max(idx-1, 0); draw(); }
    else if (e.key === 'Enter' && idx >= 0){ e.preventDefault(); pick(items[idx]); }
    else if (e.key === 'Escape'){ hide(); }
  });
  function reflow(e){
    if (!menu || !menu.classList.contains('open') || !input) return;
    // scrolling inside the menu's own list must not close or move it
    if (e && menu.contains(e.target)) return;
    const r = input.getBoundingClientRect();
    // input scrolled out of view -> close; otherwise stay glued to it
    if (r.bottom < 0 || r.top > window.innerHeight) hide();
    else place();
  }
  window.addEventListener('scroll', reflow, true);
  window.addEventListener('resize', reflow);
})();
""")

SEARCH_HELP_HTML = """
<details class="help">
  <summary class="k acc">What do these fields actually search?</summary>
  <div class="helpbody">
    <p class="hint">Each row runs independently against LinkedIn and Indeed
      every poll cycle. What each field controls:</p>
    <ul class="helpex">
      <li><code>Search term</code>
        <span>the literal keyword query sent to both boards — the same as
          typing it into LinkedIn's or Indeed's own search box. Keep it
          broad (e.g. "operations manager," not a full sentence);
          the AI scorer, not this field, does the real filtering.</span></li>
      <li><code>Location</code>
        <span>a geographic filter with roughly a 50-mile radius on both
          boards. Leave it blank for an unrestricted search, or set it even
          when Remote is checked to also scope any hybrid/onsite results
          the boards include alongside remote ones.</span></li>
      <li><code>Remote</code>
        <span>asks the board to filter for postings it tags as remote.
          LinkedIn applies this at the source. Indeed's tagging is
          inconsistent and, in this app, doesn't actually narrow Indeed's
          results — so treat this as a hint on Indeed, not a guarantee.
          State remote/onsite requirements explicitly in Fit Criteria for
          filtering you can rely on.</span></li>
      <li><code>Results</code>
        <span>the cap on postings this row returns per poll cycle, combined
          across LinkedIn + Indeed (not per board) — applied before
          de-duping against jobs already seen and before AI scoring.
          Raising it increases scoring cost per cycle, not
          precision.</span></li>
      <li><code>Age (hrs)</code>
        <span>only postings newer than this many hours are pulled. The
          default 72 keeps a first poll from missing recent jobs; once
          polling runs regularly, anything new is caught either way, and
          repeat polls only surface postings you haven't seen — so a quiet
          poll usually means nothing new was posted, not a broken
          search.</span></li>
    </ul>
  </div>
</details>"""

# --------------------------------------------------------- interview forms

INTERVIEW_QUESTIONS = [
    {"id": "role", "label": "What job titles or kind of work are you looking for?",
     "hint": "e.g. \"operations manager\" or \"customer support, remote\""},
    {"id": "location", "label": "Where do you live, and remote/hybrid/onsite tolerance?",
     "hint": "e.g. \"Denver, CO — remote only\" or \"hybrid ok, up to 2 days/week\""},
    {"id": "must_haves", "label": "What must a job have for you to take it?",
     "hint": "e.g. seniority level, skills/experience required, industry"},
    {"id": "dealbreakers", "label": "What would immediately rule a job out?",
     "hint": "e.g. \"no on-call\", \"no adtech\", \"no MLM/commission-only\""},
    {"id": "salary", "label": "Minimum salary you'd accept (optional)",
     "hint": "leave blank if flexible"},
    {"id": "seniority", "label": "Your experience level",
     "hint": "e.g. \"9 years, senior level\" or \"entry-level, career change\""},
    {"id": "lifestyle", "label": "What matters most about pace/lifestyle?",
     "hint": "e.g. \"sustainable pace over grind\", \"flexible around childcare\""},
]

RESUME_INTERVIEW_QUESTIONS = [
    {"id": "name_contact", "label": "Name and contact info",
     "hint": "name, email, phone, location, links", "rows": 2},
    {"id": "target_role", "label": "What kind of role is this resume for?",
     "hint": "e.g. \"operations manager\" or \"account executive\"", "rows": 2},
    {"id": "work_history", "label": "Work history",
     "hint": "one job per line: employer, title, dates, what you did",
     "rows": 6},
    {"id": "achievements", "label": "Biggest wins and measurable results",
     "hint": "put numbers on them where you can — %, $, scale, time saved, "
             "team size. This is what tailoring leans on hardest.", "rows": 4},
    {"id": "skills", "label": "Skills / tools / technologies",
     "hint": "list everything — the tailoring step trims it per job", "rows": 3},
    {"id": "education", "label": "Education",
     "hint": "school, degree, year", "rows": 2},
    {"id": "projects", "label": "Notable projects (optional)",
     "hint": "side projects, open source, talks, publications", "rows": 3},
    {"id": "context", "label": "Anything else worth knowing (optional)",
     "hint": "working style, domains you know, leadership, what you're "
             "looking for next — context a resume usually drops", "rows": 3},
    {"id": "extras", "label": "Certifications, volunteering, languages (optional)",
     "hint": "", "rows": 2},
]

# Questions behind the "not sure what to search for?" helper. An LLM turns
# these answers into a few ready-to-tweak search rows (search term, location,
# remote flag, results-per-poll) so users don't face the blank grid cold.
SEARCH_INTERVIEW_QUESTIONS = [
    {"id": "role", "label": "What kind of work are you after?",
     "hint": "plain words are fine — \"help desk / IT support\", "
             "\"social media\", \"warehouse\". We'll turn it into search terms.",
     "rows": 2},
    {"id": "level", "label": "Experience level",
     "hint": "e.g. \"entry-level / career change\", \"5 years\", \"senior\"",
     "rows": 2},
    {"id": "location", "label": "Where do you want to work?",
     "hint": "one or more places, plus whether remote's OK — e.g. "
             "\"Austin, TX or remote\", \"NYC, Boston, or Philadelphia\", "
             "\"remote only (US)\"", "rows": 2},
    {"id": "industry", "label": "Any industries or company types you're aiming for? (optional)",
     "hint": "e.g. healthcare, startups, government, nonprofits", "rows": 2},
    {"id": "breadth", "label": "How much do you want to see? (optional)",
     "hint": "a tight, curated feed or a high-volume firehose — sets how many "
             "postings each search pulls in per cycle (we only ever surface "
             "the strong matches either way)", "rows": 2},
]

# ------------------------------------------------------------ shared CSS

SROW_CSS = """
.srow{display:flex;gap:10px;align-items:center;margin-bottom:10px}
.srow input{margin-top:0}
.srow .s-term{flex:2;min-width:0}
.srow .s-loc{flex:1.4;min-width:0}
.srow .s-n{flex:0 0 64px;width:64px}
.srow .s-h{flex:0 0 64px;width:64px}
.srow-head{display:flex;gap:10px;margin-bottom:4px}
.srow-head span{font-family:var(--mono);font-size:10px;letter-spacing:.08em;
  text-transform:uppercase;color:var(--muted);white-space:nowrap;
  overflow:hidden;text-overflow:ellipsis}
.srow-head .h-term{flex:2;min-width:0}
.srow-head .h-loc{flex:1.4;min-width:0}
.srow-head .h-rem{flex:0 0 72px}
.srow-head .h-n,.srow-head .h-h{flex:0 0 64px}
.srow-head .h-del{flex:0 0 35px}
.s-rem{display:flex;align-items:center;gap:5px;color:var(--muted);
  font-size:12.5px;white-space:nowrap;cursor:pointer;flex:0 0 72px}
.del{background:none;border:1px solid var(--rule);color:var(--muted);
  cursor:pointer;padding:6px 10px}
.del:hover{border-color:var(--danger);color:var(--danger)}
.add{background:none;border:1px dashed var(--rule-strong);color:var(--muted);
  cursor:pointer;font-family:var(--mono);font-size:11.5px;letter-spacing:.1em;
  text-transform:uppercase;padding:8px 16px}
.add:hover{border-color:var(--acc);color:var(--acc)}

/* narrow phones: stack the search row so the fixed-width number/remote
   columns can't push it past the viewport. Placeholders stand in for the
   column labels, so the header row is dropped. */
@media (max-width:560px){
  .srow{flex-wrap:wrap;gap:8px}
  .srow .s-term,.srow .s-loc{flex:1 1 100%}
  .srow .s-rem{flex:1 1 auto}
  .srow .s-n,.srow .s-h{flex:1 1 72px;width:auto}
  .srow .del{margin-left:auto}
  .srow-head{display:none}
}

/* custom location autocomplete — a floating menu themed to match the ink
   ground, fixed-positioned under the focused .s-loc input (see
   location_combobox_js). */
.loc-menu{position:fixed;z-index:60;margin:0;padding:4px 0;list-style:none;
  max-height:244px;overflow-y:auto;background:var(--surface2);
  border:1px solid var(--rule-strong);
  box-shadow:0 14px 34px rgba(0,0,0,.55);display:none}
.loc-menu.open{display:block}
.loc-menu li{padding:8px 14px;font-family:var(--mono);font-size:12.5px;
  letter-spacing:.02em;color:var(--text);cursor:pointer;white-space:nowrap}
.loc-menu li.on,.loc-menu li:hover{background:var(--acc);color:#161310}
.loc-menu::-webkit-scrollbar{width:10px}
.loc-menu::-webkit-scrollbar-thumb{background:var(--rule-strong)}
"""

ASSIST_CSS = """
.assistbar{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin:0 0 10px}
.assistbar select{background:var(--surface);border:1px solid var(--rule);
  color:var(--text);font-family:inherit;font-size:12.5px;padding:7px 10px}
.hint.warn{color:var(--acc)}
.help{margin:10px 0;border:1px solid var(--rule);padding:10px 14px}
.help summary{cursor:pointer;list-style:none}
.help summary::-webkit-details-marker{display:none}
.help summary::before{content:'+ ';color:var(--acc)}
.help[open] summary::before{content:'– '}
.helpbody{margin-top:10px}
.helpex{list-style:none;margin:0;padding:0}
.helpex li{margin:0 0 12px;font-size:13px}
.helpex code{display:block;color:var(--text);background:var(--surface);
  border-left:2px solid var(--acc-dim);padding:6px 10px;margin-bottom:4px;
  font-family:var(--mono);font-size:12px;white-space:pre-wrap}
.helpex span{color:var(--faint);font-size:12.5px}
.interview{margin:10px 0;border:1px solid var(--rule);padding:14px 16px}
.interview summary{cursor:pointer;list-style:none;font-family:var(--mono);
  font-size:12px;letter-spacing:.06em;color:var(--muted)}
.interview summary::-webkit-details-marker{display:none}
.interview summary::before{content:'+ ';color:var(--acc)}
.interview[open] summary::before{content:'– '}
.advanced{margin:14px 0}
.advanced summary{cursor:pointer;list-style:none;font-family:var(--mono);
  font-size:11px;letter-spacing:.08em;text-transform:uppercase;color:var(--faint)}
.advanced summary:hover{color:var(--muted)}
.advanced summary::-webkit-details-marker{display:none}
.advanced summary::before{content:'+ ';color:var(--acc)}
.advanced[open] summary::before{content:'– '}
.advbody{margin-top:14px}
.iq{margin:14px 0}
.iq label{display:block;font-size:13px;color:var(--text);margin-bottom:4px}
.iq .hint{margin:2px 0 6px}
.iq textarea{min-height:auto}
/* upgrade gate: shown when a save/assist action is blocked by the user's tier */
.upgate{position:fixed;inset:0;z-index:60;display:none;align-items:center;
  justify-content:center;padding:24px;background:rgba(0,0,0,.55)}
.upgate.on{display:flex}
.upgate-card{max-width:440px;width:100%;background:var(--surface);
  border:1px solid var(--rule);border-left:2px solid var(--acc);
  padding:24px 26px 22px;animation:rise .4s cubic-bezier(.22,1,.36,1) both}
.upgate-card h3{font-size:19px;margin:6px 0 8px}
.upgate-card p{color:var(--muted);margin:0 0 20px;line-height:1.5}
.upgate-acts{display:flex;align-items:center;gap:14px}
.upgate-dismiss{font-family:var(--mono);font-size:11px;letter-spacing:.08em;
  text-transform:uppercase;color:var(--faint);background:none;border:0;cursor:pointer}
.upgate-dismiss:hover{color:var(--muted)}
"""

# --------------------------------------------------------------- builders


def _js(value) -> str:
    return json.dumps(value).replace("</", "<\\/")


def assist_templates_js() -> str:
    data = {t["id"]: {"criteria": t["criteria"], "effort_prompt": t["effort_prompt"]}
            for t in TEMPLATES}
    return f"const ASSIST_TEMPLATES = {_js(data)};"


def resume_templates_js() -> str:
    data = {t["id"]: {"markdown": t["markdown"]} for t in RESUME_TEMPLATES}
    return f"const RESUME_TEMPLATES_DATA = {_js(data)};"


def template_select_html(onchange: str, templates: list[dict] | None = None,
                         placeholder: str = "Start from an example…") -> str:
    templates = TEMPLATES if templates is None else templates
    options = "".join(
        f'<option value="{t["id"]}">{t["label"]}</option>' for t in templates)
    return f"""<select onchange="{onchange}">
      <option value="">{placeholder}</option>
      {options}
    </select>"""


def assist_bar_html(*, status_id: str, improve_onclick: str,
                    template_onchange: str | None = None,
                    templates: list[dict] | None = None) -> str:
    template_html = (template_select_html(template_onchange, templates=templates)
                    if template_onchange else "")
    return f"""<div class="assistbar">
      <button type="button" class="btn small" onclick="{improve_onclick}">&#10024; Improve with AI</button>
      {template_html}
      <span id="{status_id}" class="hint" style="margin:0"></span>
    </div>"""


def _interview_field_html(prefix: str, q: dict) -> str:
    rows = q.get("rows", 2)
    hint = f'<p class="hint">{q["hint"]}</p>' if q.get("hint") else ""
    return f"""<div class="iq">
      <label for="{prefix}-{q['id']}">{q['label']}</label>
      {hint}
      <textarea id="{prefix}-{q['id']}" rows="{rows}" spellcheck="false"></textarea>
    </div>"""


def interview_details_html(*, summary: str, prefix: str, questions: list[dict],
                           endpoint: str, targets: dict, status_id: str,
                           button_label: str, open_: bool = False,
                           advanced_id: str | None = None) -> str:
    fields = "".join(_interview_field_html(prefix, q) for q in questions)
    qids = _js([q["id"] for q in questions])
    tgt = _js(targets)
    attr = " open" if open_ else ""
    adv = f'"{advanced_id}"' if advanced_id else "null"
    return f"""<details class="interview"{attr}>
      <summary>{summary}</summary>
      {fields}
      <button type="button" class="btn small"
        onclick='runInterview("{prefix}", {qids}, "{endpoint}", {tgt}, "{status_id}", this, {adv})'>{button_label}</button>
      <span id="{status_id}" class="hint" style="margin:8px 0 0;display:block"></span>
    </details>"""


def search_interview_html(*, summary: str, prefix: str, questions: list[dict],
                          endpoint: str, status_id: str, button_label: str,
                          open_: bool = False,
                          advanced_id: str | None = None) -> str:
    """Like interview_details_html, but the LLM returns a list of search rows
    (not a single field), so the button calls runSearchInterview, which
    repopulates the page's #searches grid via its own searchRow()/markDirty()."""
    fields = "".join(_interview_field_html(prefix, q) for q in questions)
    qids = _js([q["id"] for q in questions])
    attr = " open" if open_ else ""
    adv = f'"{advanced_id}"' if advanced_id else "null"
    return f"""<details class="interview"{attr}>
      <summary>{summary}</summary>
      {fields}
      <button type="button" class="btn small"
        onclick='runSearchInterview("{prefix}", {qids}, "{endpoint}", "{status_id}", this, {adv})'>{button_label}</button>
      <span id="{status_id}" class="hint" style="margin:8px 0 0;display:block"></span>
    </details>"""


def advanced_details_html(*, summary: str, body: str, id_: str,
                          open_: bool = False) -> str:
    attr = " open" if open_ else ""
    return (f'<details class="advanced" id="{id_}"{attr}>'
            f'<summary>{summary}</summary>'
            f'<div class="advbody">{body}</div></details>')


ASSIST_JS = """
/* ---- assist (AI help): shared by settings + wizard ---- */
const _assistStash = {};

/* Upgrade gate: a 402 from any save/assist call means the user's tier doesn't
   include that feature. Instead of surfacing a raw error, open a modal that
   nudges them to /pricing. Returns true iff the response was a 402 (the caller
   should stop its normal success/error handling). Reads the body from a clone
   so the caller can still `await r.text()` afterward if it needs to. */
async function assistGate(r){
  if (r.status !== 402) return false;
  let msg = '';
  try { msg = (await r.clone().json()).error || ''; } catch(e){}
  openUpgradeGate(msg);
  return true;
}
function openUpgradeGate(msg){
  let el = document.getElementById('upgate');
  if (!el){
    el = document.createElement('div');
    el.id = 'upgate';
    el.className = 'upgate';
    el.innerHTML =
      '<div class="upgate-card" role="dialog" aria-modal="true">' +
        '<span class="k acc">Upgrade needed</span>' +
        '<h3>This needs a paid plan</h3>' +
        '<p id="upgate-msg"></p>' +
        '<div class="upgate-acts">' +
          '<a class="btn primary" href="/pricing">See plans</a>' +
          '<button class="upgate-dismiss" type="button">Not now</button>' +
        '</div>' +
      '</div>';
    document.body.appendChild(el);
    el.addEventListener('click', e => { if (e.target === el) el.classList.remove('on'); });
    el.querySelector('.upgate-dismiss').onclick = () => el.classList.remove('on');
  }
  el.querySelector('#upgate-msg').textContent =
    msg || "Your plan doesn't include this yet — upgrade to unlock it.";
  el.classList.add('on');
}

function _fieldGet(sel){
  if (sel === '#editor') return editor.getMarkdown();
  return document.getElementById(sel.slice(1)).value;
}
function _fieldSet(sel, value){
  if (sel === '#editor'){ editor.setMarkdown(value); return; }
  const el = document.getElementById(sel.slice(1));
  el.value = value;
  el.dispatchEvent(new Event('input', {bubbles:true}));
}

async function improveField(sel, endpoint, bodyKey, statusId, stashKey){
  const status = document.getElementById(statusId);
  const current = _fieldGet(sel);
  if (current.trim().length < 20){
    status.textContent = 'write a bit more first, then try Improve with AI';
    status.className = 'hint err';
    return;
  }
  status.textContent = 'thinking… (a few seconds)';
  status.className = 'hint';
  try {
    const r = await fetch(endpoint, {method:'POST',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({[bodyKey]: current})});
    if (await assistGate(r)){ status.textContent = ''; return; }
    if (!r.ok){ status.textContent = 'failed: ' + await r.text(); status.className = 'hint err'; return; }
    const data = await r.json();
    _assistStash[stashKey] = current;
    _fieldSet(sel, data[bodyKey]);
    status.innerHTML = 'draft ready — review, then Save. ' +
      '<a href="#" onclick="restoreField(\\'' + sel + '\\',\\'' + stashKey + '\\',\\'' + statusId + '\\');return false;">undo</a>';
  } catch(e){ status.textContent = 'failed: ' + e; status.className = 'hint err'; }
}

function restoreField(sel, stashKey, statusId){
  if (!(stashKey in _assistStash)) return;
  _fieldSet(sel, _assistStash[stashKey]);
  delete _assistStash[stashKey];
  document.getElementById(statusId).textContent = 'restored';
}

async function runInterview(prefix, questionIds, endpoint, targets, statusId, btn, advancedId){
  const answers = {};
  for (const qid of questionIds){
    const v = document.getElementById(prefix + '-' + qid).value.trim();
    if (v) answers[qid] = v;
  }
  const status = document.getElementById(statusId);
  if (Object.keys(answers).length < 2){
    status.textContent = 'answer at least two questions';
    status.className = 'hint err';
    return;
  }
  if (btn) btn.disabled = true;
  status.textContent = 'thinking… (a few seconds)';
  status.className = 'hint';
  try {
    const r = await fetch(endpoint, {method:'POST',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({answers})});
    if (!r.ok){ status.textContent = 'failed: ' + await r.text(); status.className = 'hint err'; if (btn) btn.disabled = false; return; }
    const data = await r.json();
    for (const key in targets) if (data[key] != null) _fieldSet(targets[key], data[key]);
    if (advancedId){ const adv = document.getElementById(advancedId); if (adv) adv.open = true; }
    status.textContent = 'drafted — review below, then Save.';
    status.className = 'hint ok';
  } catch(e){ status.textContent = 'failed: ' + e; status.className = 'hint err'; }
  if (btn) btn.disabled = false;
}

function insertTemplate(selectEl, targets, templatesData, statusId){
  const tpl = (templatesData || ASSIST_TEMPLATES)[selectEl.value];
  if (!tpl) return;
  for (const key in targets) if (tpl[key] != null) _fieldSet(targets[key], tpl[key]);
  selectEl.value = '';
  if (statusId && targets.criteria) warnPlaceholders(targets.criteria, statusId);
}

/* Templates use [bracketed placeholders] (e.g. [Your City, ST]) that the
   scorer will otherwise read literally — a criteria field with brackets
   left in almost always means zero postings can ever match. Surfaced right
   after a template is inserted, and re-checked before save so it isn't
   missed. */
function _bracketPlaceholders(text){
  const re = /\\[[^\\[\\]]{2,80}\\]/g;
  const seen = new Set();
  const out = [];
  let m;
  while ((m = re.exec(text || ''))){
    if (!seen.has(m[0])){ seen.add(m[0]); out.push(m[0]); }
  }
  return out;
}
function warnPlaceholders(sel, statusId){
  const status = document.getElementById(statusId);
  if (!status) return false;
  const found = _bracketPlaceholders(_fieldGet(sel));
  if (!found.length) return false;
  const esc = s => s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
  const shown = found.slice(0, 4).map(f => '<code>' + esc(f) + '</code>').join(', ');
  status.innerHTML = 'Fill in the bracketed placeholders before saving — ' + shown +
    (found.length > 4 ? ', …' : '') +
    '. Left as-is, the scorer reads them literally and nothing will match, ' +
    "so you'll stop getting alerts.";
  status.className = 'hint warn';
  return true;
}

/* ---- search interview: LLM answers -> repopulate the #searches grid.
   Relies on the host page's own searchRow(s); markDirty() is optional
   (settings has it, the wizard doesn't). ---- */
async function runSearchInterview(prefix, questionIds, endpoint, statusId, btn, advancedId){
  const answers = {};
  for (const qid of questionIds){
    const v = document.getElementById(prefix + '-' + qid).value.trim();
    if (v) answers[qid] = v;
  }
  const status = document.getElementById(statusId);
  if (Object.keys(answers).length < 1){
    status.textContent = 'answer at least the first question';
    status.className = 'hint err';
    return;
  }
  if (btn) btn.disabled = true;
  status.textContent = 'setting up your searches… (a few seconds)';
  status.className = 'hint';
  try {
    const r = await fetch(endpoint, {method:'POST',
      headers:{'Content-Type':'application/json'},
      body: JSON.stringify({answers})});
    if (!r.ok){ status.textContent = 'failed: ' + await r.text(); status.className = 'hint err'; if (btn) btn.disabled = false; return; }
    const data = await r.json();
    const box = document.getElementById('searches');
    box.innerHTML = '';
    for (const s of (data.searches || [])) box.appendChild(searchRow(s));
    if (typeof markDirty === 'function') markDirty();
    if (advancedId){ const adv = document.getElementById(advancedId); if (adv) adv.open = true; }
    const n = (data.searches || []).length;
    status.textContent = n + (n === 1 ? ' search' : ' searches') +
      ' set up below — tweak anything, then continue.';
    status.className = 'hint ok';
  } catch(e){ status.textContent = 'failed: ' + e; status.className = 'hint err'; }
  if (btn) btn.disabled = false;
}
"""
