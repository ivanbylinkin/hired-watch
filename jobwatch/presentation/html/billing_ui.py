"""Conversion surfaces for the three-tier subscription pipeline: the /pricing
page, the tier cards (also used by Settings > Billing), the trial-countdown
bar, and the past-due payment nudge.

Everything here is display-only and rendered in the same editorial-dark system
as templates.py (Fraunces masthead, IBM Plex Mono small-caps, amber foil). The
authoritative billing state is Stripe + domain.entitlements; these functions
never gate anything — they only *ask*. All of them are gated by the caller
behind container.config.BILLING_ENABLED, so none of this markup ever appears
in a household deployment (household-mode invariant).

Stripe handles payment methods only: Checkout collects the card for the first
subscribe; upgrades/downgrades/cancel are driven on-site via /billing/change
and /billing/cancel (the jwChangePlan / jwCancelPlan JS below), not the
Stripe-hosted Billing Portal.

Price + cap strings come from config (PLAN_PRICE_*_DISPLAY, *_SCORE_MONTHLY),
hand-kept in sync with the Stripe Prices — see config.py.
"""
import datetime

from ...container.config import (BASIC_SCORE_MONTHLY, FREE_SCORE_MONTHLY,
                                 PLAN_PRICE_BASIC_DISPLAY,
                                 PLAN_PRICE_PERIOD, PLAN_PRICE_PREMIUM_DISPLAY,
                                 PREMIUM_SCORE_MONTHLY, TAILOR_MONTHLY_BASIC,
                                 TAILOR_MONTHLY_PREMIUM, TRIAL_DAYS)
from ...domain.entitlements import TIER_BASIC, TIER_FREE, TIER_PREMIUM
from .landing_ui import LANDING_CSS, public_footer, public_header
from .templates import (BETA_BANNER_CSS, NAV_CSS, beta_banner, esc, nav, page)

_PRICING_DESCRIPTION = (
    "Hired Watch plans — start free, upgrade for more AI evaluations, faster "
    "polling, and one-click resume tailoring. 7-day Premium trial.")


def _evals(n: int) -> str:
    return f"{n:,}"


# The three tiers, in ladder order. `price` is None for Free (no charge).
# `features` are the concrete capabilities each tier unlocks — the evaluation
# cap headline first, then what's added over the tier below.
TIERS = [
    {
        "id": TIER_FREE,
        "name": "Free",
        "price": None,
        "tagline": "Try the watch, no card needed.",
        "features": [
            (f"{_evals(FREE_SCORE_MONTHLY)} AI evaluations / month",
             "Every new posting scored against your criteria."),
            ("1 saved search",
             "Track one role, polled twice a day."),
            ("Daily digest & push alerts",
             "A morning email plus real-time push for strong matches."),
        ],
    },
    {
        "id": TIER_BASIC,
        "name": "Basic",
        "price": PLAN_PRICE_BASIC_DISPLAY,
        "tagline": "Cover more ground, catch jobs faster.",
        "features": [
            (f"{_evals(BASIC_SCORE_MONTHLY)} AI evaluations / month",
             "8x the free cap for an active search."),
            ("5 saved searches, polled up to 5x a day",
             "Watch several roles and locations, refreshed faster."),
            ("Score against your resume",
             "Fit scores weigh your experience, not just your criteria."),
            (f"{TAILOR_MONTHLY_BASIC} tailored resumes / month",
             "One-click resume tailoring for the jobs worth applying to."),
        ],
    },
    {
        "id": TIER_PREMIUM,
        "name": "Premium",
        "price": PLAN_PRICE_PREMIUM_DISPLAY,
        "tagline": "The full toolkit for landing the role.",
        "features": [
            (f"{_evals(PREMIUM_SCORE_MONTHLY)} AI evaluations / month",
             "The highest cap, polled up to every 3 hours."),
            ("Unlimited saved searches",
             "Track as many roles and locations as you want."),
            (f"{TAILOR_MONTHLY_PREMIUM} tailored resumes & cover letters / month",
             "Tailor resumes and draft cover letters from one shared budget."),
            ("Improve With AI",
             "Rewrite and sharpen your existing resume and criteria on demand."),
            ("Everything in Basic",
             "All the evaluations, searches, and alerts too."),
        ],
    },
]

# Which tiers are paid (get a Stripe subscription / Checkout).
_PAID = {TIER_BASIC, TIER_PREMIUM}

# Human display name + billed-price string per tier, for the pending-change
# notice ("switches to Basic … you'll be billed $3/month"). Prices reuse the
# same config display strings shown on the tier cards.
_TIER_NAME = {TIER_FREE: "Free", TIER_BASIC: "Basic", TIER_PREMIUM: "Premium"}
_TIER_PRICE_DISPLAY = {
    TIER_FREE: "$0",
    TIER_BASIC: PLAN_PRICE_BASIC_DISPLAY,
    TIER_PREMIUM: PLAN_PRICE_PREMIUM_DISPLAY,
}

# users.plan -> (label, status-pill css modifier). Drives the tone of the
# status chip on the billing hero (good standing = amber, trouble = danger).
_PLAN_STATUS = {
    "trialing": ("Trialing", "s-good"),
    "active": ("Active", "s-good"),
    "comped": ("Comped", "s-good"),
    "past_due": ("Payment failed", "s-bad"),
    "canceled": ("Canceled", "s-off"),
    "none": ("No plan", "s-off"),
}


def _fmt_date(s: str | None) -> str:
    """Prettify a stored 'YYYY-MM-DD HH:MM:SS' UTC timestamp to 'Jul 30, 2026'.
    Falls back to the raw string (or '') if it doesn't parse."""
    if not s:
        return ""
    try:
        return datetime.datetime.strptime(
            s[:19], "%Y-%m-%d %H:%M:%S").strftime("%b %-d, %Y")
    except (ValueError, TypeError):
        return s


def billing_status_panel(tier: str, plan: str, trial_ends_at: str | None,
                         current_period_end: str | None) -> str:
    """The billing hero: the plan name in the editorial serif, a status chip,
    and a mono metadata row (billed price + the next renewal / trial-end date).
    The visual anchor of the Billing tab."""
    name = _TIER_NAME.get(tier, tier.capitalize() or "Free")
    price = _TIER_PRICE_DISPLAY.get(tier, "")
    label, mod = _PLAN_STATUS.get(plan, (plan.capitalize(), "s-off"))
    metas = []
    if tier != TIER_FREE and plan not in ("canceled", "none"):
        metas.append(f'<span><i>Billed</i> {esc(price)} / {esc(PLAN_PRICE_PERIOD)}</span>')
    if plan == "trialing" and trial_ends_at:
        metas.append(f'<span><i>Trial ends</i> {esc(_fmt_date(trial_ends_at))}</span>')
    elif plan == "past_due":
        metas.append('<span class="warn"><i>Action needed</i> update payment</span>')
    elif current_period_end and plan not in ("canceled", "none"):
        metas.append(f'<span><i>Renews</i> {esc(_fmt_date(current_period_end))}</span>')
    if not metas:
        metas.append('<span><i>No card on file</i> free forever</span>')
    return f"""
<div class="bill-hero rise">
  <span class="kick">Your plan</span>
  <div class="bill-head">
    <span class="bill-name">{esc(name)}</span>
    <span class="bill-chip {mod}">{esc(label)}</span>
  </div>
  <div class="bill-meta">{''.join(metas)}</div>
</div>"""


def upgraded_flash() -> str:
    """One-shot confirmation shown on the Billing tab after returning from a
    completed Stripe Checkout (?upgraded=1)."""
    return ('<div class="bill-flash rise"><span class="bf-mark">✓</span>'
            '<span>You\'re subscribed — your new plan is active below.</span></div>')


def pending_change_notice(current_tier: str, pending_tier: str,
                          effective_at: str | None) -> str:
    """Banner shown on the Billing tab while a deferred plan change (a
    downgrade or a cancel-to-Free) is scheduled but hasn't landed. States the
    current plan, the pending plan, when it starts, and what they'll be billed
    then — plus a "Keep current plan" button that reverts it (jwRevertChange).
    """
    cur_name = _TIER_NAME.get(current_tier, "your plan")
    new_name = _TIER_NAME.get(pending_tier, pending_tier)
    cur_price = _TIER_PRICE_DISPLAY.get(current_tier, "")
    new_price = _TIER_PRICE_DISPLAY.get(pending_tier, "")
    when = (f"on <b>{esc(_fmt_date(effective_at))}</b>" if effective_at
            else "at the end of your current billing period")
    if pending_tier == TIER_FREE:
        billed = "you'll drop to the free plan (no charge)"
    else:
        billed = f"you'll then be billed <b>{esc(new_price)}/{esc(PLAN_PRICE_PERIOD)}</b>"
    return f"""
<div class="reactivate rise" style="border-left-color:var(--acc)">
  <div class="rc-body">
    <h3>Plan change scheduled</h3>
    <p>You're on <b>{esc(cur_name)}</b> (billed {esc(cur_price)}/{esc(PLAN_PRICE_PERIOD)}).
      Your plan switches to <b>{esc(new_name)}</b> {when} — {billed}. Until then
      nothing changes.</p>
  </div>
  <div class="rc-acts">
    <button class="btn primary" onclick="jwRevertChange(this)"
      style="text-align:center">Keep {esc(cur_name)}</button>
  </div>
</div>"""


def days_left(trial_ends_at: str | None) -> int | None:
    """Whole days from now until a trial ends, for countdown copy.

    trial_ends_at is the 'YYYY-MM-DD HH:MM:SS' UTC string Stripe webhooks
    store (see application.handle_stripe_event._unix_to_iso). Returns the
    number of *whole* days remaining, floored at 0 for a trial ending today,
    or None when there's no parseable trial end. This is display-only — it
    never decides access; the entitlement/Stripe state does that.
    """
    if not trial_ends_at:
        return None
    try:
        end = datetime.datetime.strptime(
            trial_ends_at, "%Y-%m-%d %H:%M:%S").replace(
                tzinfo=datetime.timezone.utc)
    except (ValueError, TypeError):
        return None
    delta = end - datetime.datetime.now(datetime.timezone.utc)
    if delta.total_seconds() <= 0:
        return None
    return delta.days  # whole days remaining; 0 == "ends today"


# --------------------------------------------------------------------------
# CSS — appended to any page that renders a billing component. Scoped under
# the classes below so it composes with DASH_CSS / settings CSS without
# collisions.
# --------------------------------------------------------------------------
BILLING_CSS = """
/* --- tier cards ------------------------------------------------------ */
.tiers{display:grid;grid-template-columns:repeat(3,1fr);gap:20px;
  align-items:stretch}
.tier{position:relative;display:flex;flex-direction:column;
  background:var(--surface);border:1px solid var(--rule-strong);
  padding:28px 26px 26px}
.tier.featured{border-color:var(--acc)}
.tier::before{content:'';position:absolute;top:-1px;left:-1px;width:34px;
  height:6px;background:var(--rule-strong)}
.tier.featured::before{background:var(--acc)}
.tier .kick{font-family:var(--mono);font-size:11px;letter-spacing:.18em;
  text-transform:uppercase;color:var(--acc)}
.tier .amount{display:flex;align-items:baseline;gap:7px;margin:12px 0 2px}
.tier .amount .num{font-family:var(--serif);font-weight:600;font-size:46px;
  line-height:1;letter-spacing:-.02em;color:var(--text)}
.tier .amount .per{font-family:var(--mono);font-size:12px;color:var(--muted);
  letter-spacing:.04em}
.tier .tag{font-family:var(--mono);font-size:11.5px;color:var(--muted);
  letter-spacing:.02em;margin:0 0 20px;min-height:2.4em}
.tier hr.rule{margin:0 0 18px}
.tier ul.feat{list-style:none;margin:0 0 24px;padding:0;flex:1}
.tier ul.feat li{position:relative;padding:0 0 14px 24px}
.tier ul.feat li::before{content:'';position:absolute;left:0;top:9px;
  width:11px;height:1px;background:var(--acc)}
.tier ul.feat li::after{content:'';position:absolute;left:9px;top:6px;
  width:5px;height:5px;background:var(--acc);transform:rotate(45deg)}
.tier ul.feat .ft{font-family:var(--sans);font-weight:600;font-size:14px;
  color:var(--text);display:block}
.tier ul.feat .fd{font-size:13px;color:var(--muted);line-height:1.5;
  display:block;margin-top:2px}
.tier .cta{width:100%;text-align:center;padding:12px 20px;margin-top:auto}
.tier .current{width:100%;text-align:center;padding:12px 20px;margin-top:auto;
  font-family:var(--mono);font-size:11px;letter-spacing:.12em;
  text-transform:uppercase;color:var(--acc);border:1px solid var(--rule-strong)}
.tier .fineprint{font-family:var(--mono);font-size:10.5px;letter-spacing:.05em;
  color:var(--faint);text-align:center;margin:12px 0 0}
.billing-status{font-family:var(--mono);font-size:11px;color:var(--danger);
  display:block;text-align:center;margin-top:12px;min-height:1em}

/* --- beta state: $0 price, badge, blocked CTAs ------------------------- */
.tier .amount.beta{flex-wrap:wrap;gap:9px}
.tier .beta-tag{font-family:var(--mono);font-size:9.5px;letter-spacing:.16em;
  text-transform:uppercase;color:var(--acc);border:1px solid var(--acc-dim);
  padding:4px 8px;align-self:center;white-space:nowrap}
.tier .cta.blocked{display:flex;align-items:center;justify-content:center;
  gap:9px;width:100%;padding:12px 20px;margin-top:auto;
  font-family:var(--mono);font-size:11px;letter-spacing:.12em;
  text-transform:uppercase;color:var(--faint);cursor:default;user-select:none;
  border:1px dashed var(--rule-strong);
  background:repeating-linear-gradient(-45deg,transparent,transparent 7px,
    rgba(154,143,128,.045) 7px,rgba(154,143,128,.045) 8px)}
.tier .cta.blocked .dot{width:6px;height:6px;background:var(--acc);
  transform:rotate(45deg);flex:none}
.tier.featured .cta.blocked{border-color:var(--acc-dim);color:var(--muted)}
.price-beta-cta{display:flex;flex-direction:column;gap:11px;
  align-items:flex-start;margin-top:26px}
.price-beta-cta .btn{padding:13px 28px}
.price-beta-cta .note{font-family:var(--mono);font-size:11.5px;
  letter-spacing:.03em;color:var(--faint);line-height:1.5}

/* --- trial-countdown bar -------------------------------------------- */
.trialbar{display:flex;align-items:center;gap:16px;flex-wrap:wrap;
  max-width:1060px;margin:18px auto 0;padding:13px 18px;background:var(--surface);
  border-left:2px solid var(--acc)}
.trialbar.urgent{border-left-color:var(--danger)}
.trialbar .tk{font-family:var(--mono);font-size:11px;letter-spacing:.16em;
  text-transform:uppercase;color:var(--acc);flex:none}
.trialbar.urgent .tk{color:var(--danger)}
.trialbar .msg{font-size:14px;color:var(--text);flex:1 1 260px}
.trialbar .msg b{font-family:var(--serif);font-style:italic;font-weight:600}
.trialbar .acts{display:flex;align-items:center;gap:16px;flex:none;
  margin-left:auto}
.trialbar .seemore{font-family:var(--mono);font-size:11px;letter-spacing:.06em;
  text-transform:uppercase;color:var(--muted)}
.trialbar .seemore:hover{color:var(--acc)}

/* --- billing hero (Settings > Billing) ------------------------------ */
.bill-hero{position:relative;background:var(--surface);
  border:1px solid var(--rule-strong);padding:26px 28px 24px;
  margin:0 0 20px;overflow:hidden}
.bill-hero::before{content:'';position:absolute;top:0;left:0;right:0;height:2px;
  background:linear-gradient(90deg,var(--acc),var(--acc-dim) 30%,transparent 72%)}
.bill-hero .kick{font-family:var(--mono);font-size:10.5px;letter-spacing:.2em;
  text-transform:uppercase;color:var(--acc);display:block;margin-bottom:8px}
.bill-head{display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.bill-name{font-family:var(--serif);font-weight:600;font-size:38px;
  line-height:1;letter-spacing:-.02em;color:var(--text)}
.bill-chip{font-family:var(--mono);font-size:10px;letter-spacing:.13em;
  text-transform:uppercase;padding:4px 10px;border:1px solid var(--rule-strong);
  color:var(--muted);white-space:nowrap;position:relative;top:2px}
.bill-chip::before{content:'';display:inline-block;width:5px;height:5px;
  border-radius:50%;background:currentColor;margin-right:7px;
  transform:translateY(-1px)}
.bill-chip.s-good{color:var(--acc);border-color:var(--acc-dim)}
.bill-chip.s-bad{color:var(--danger);border-color:var(--danger)}
.bill-chip.s-off{color:var(--faint)}
.bill-meta{display:flex;flex-wrap:wrap;gap:8px 28px;margin-top:18px;
  font-family:var(--mono);font-size:12.5px;color:var(--text);
  letter-spacing:.02em}
.bill-meta i{font-style:normal;color:var(--faint);text-transform:uppercase;
  font-size:10px;letter-spacing:.14em;margin-right:8px}
.bill-meta .warn{color:var(--danger)}
.bill-meta .warn i{color:var(--danger)}

/* --- checkout-return flash ------------------------------------------ */
.bill-flash{display:flex;align-items:center;gap:12px;margin:0 0 20px;
  padding:14px 18px;background:var(--surface);border-left:2px solid var(--acc);
  font-size:14.5px;color:var(--text)}
.bill-flash .bf-mark{font-family:var(--mono);color:#161310;background:var(--acc);
  width:22px;height:22px;display:flex;align-items:center;justify-content:center;
  flex:none;font-size:13px;font-weight:500}

/* --- change-plan block heading -------------------------------------- */
.bill-change{margin-top:26px}
.bill-change>.k{display:block;margin-bottom:18px;
  border-top:1px solid var(--rule);padding-top:22px}

/* --- past-due payment nudge ----------------------------------------- */
.reactivate{max-width:1060px;margin:18px auto 0;background:var(--surface);
  border:1px solid var(--rule-strong);border-left:2px solid var(--danger);
  padding:24px 26px;display:flex;gap:26px;align-items:flex-start;
  flex-wrap:wrap}
.reactivate .rc-body{flex:1 1 320px}
.reactivate h3{font-family:var(--serif);font-size:22px;margin:0 0 6px}
.reactivate p{margin:0;color:var(--muted);font-size:14.5px;max-width:52ch}
.reactivate p b{color:var(--text);font-weight:600}
.reactivate .rc-acts{display:flex;flex-direction:column;gap:10px;flex:none;
  min-width:180px}
.reactivate .rc-acts .btn{text-align:center}

/* --- pricing page --------------------------------------------------- */
.pricewrap{max-width:1120px;margin:0 auto;padding:56px 24px 90px}
.pricewrap .lede-col{max-width:640px;margin:0 0 44px}
.pricewrap .lede-col h1{font-size:44px;line-height:1.05;margin:0 0 18px}
.pricewrap .lede-col h1 em{font-style:italic;color:var(--acc)}
.pricewrap .lede-col .sub{font-size:17px;color:var(--muted);max-width:48ch;
  line-height:1.6;margin:0}
@media (max-width:860px){
  .tiers{grid-template-columns:1fr;max-width:440px;margin:0 auto}
  .pricewrap{padding:40px 24px 70px}
  .trialbar .acts{margin-left:0;flex-basis:100%}
}
"""

# Shared JS for all billing actions. Defined once per page (guarded so
# multiple components don't redefine it). Each posts to the matching JSON
# endpoint: /billing/checkout + /billing/change take a {tier}; /billing/cancel
# takes none. Checkout redirects to Stripe; change/cancel reload in place.
_BILLING_JS = """
<script>
if(!window.jwBillingErr){window.jwBillingErr=function(msg){
  var s=document.getElementById('billing-status');
  if(s){s.textContent=msg;}else{alert(msg);}
};}
// Land the user on Settings > Billing after any completed action. From the
// pricing page that means navigating there; from Settings itself, reload so
// the tab reflects the new server state (and re-select the billing tab).
if(!window.jwToBilling){window.jwToBilling=function(){
  if(location.pathname==='/settings'){location.hash='billing';location.reload();}
  else{location.href='/settings#billing';}
};}
if(!window.jwStartCheckout){window.jwStartCheckout=async function(tier,btn){
  btn.disabled=true;const orig=btn.textContent;btn.textContent='Redirecting…';
  jwBillingErr('');
  try{
    const r=await fetch('/billing/checkout',{method:'POST',
      headers:{'Content-Type':'application/json'},body:JSON.stringify({tier:tier})});
    if(r.ok){const d=await r.json();location.href=d.url;return;}
    jwBillingErr('Could not start checkout: '+await r.text());
  }catch(e){jwBillingErr('Could not start checkout: '+e);}
  btn.disabled=false;btn.textContent=orig;
};}
if(!window.jwChangePlan){window.jwChangePlan=async function(tier,btn){
  btn.disabled=true;const orig=btn.textContent;btn.textContent='Updating…';
  jwBillingErr('');
  try{
    const r=await fetch('/billing/change',{method:'POST',
      headers:{'Content-Type':'application/json'},body:JSON.stringify({tier:tier})});
    if(r.ok){jwToBilling();return;}
    jwBillingErr('Could not change plan: '+await r.text());
  }catch(e){jwBillingErr('Could not change plan: '+e);}
  btn.disabled=false;btn.textContent=orig;
};}
if(!window.jwCancelPlan){window.jwCancelPlan=async function(btn){
  if(!confirm('Cancel your subscription? You keep access until the end of the '+
    'current billing period, then drop to the Free plan.'))return;
  btn.disabled=true;const orig=btn.textContent;btn.textContent='Canceling…';
  jwBillingErr('');
  try{
    const r=await fetch('/billing/cancel',{method:'POST'});
    if(r.ok){jwToBilling();return;}
    jwBillingErr('Could not cancel: '+await r.text());
  }catch(e){jwBillingErr('Could not cancel: '+e);}
  btn.disabled=false;btn.textContent=orig;
};}
if(!window.jwRevertChange){window.jwRevertChange=async function(btn){
  btn.disabled=true;const orig=btn.textContent;btn.textContent='Reverting…';
  jwBillingErr('');
  try{
    const r=await fetch('/billing/revert',{method:'POST'});
    if(r.ok){jwToBilling();return;}
    jwBillingErr('Could not revert: '+await r.text());
  }catch(e){jwBillingErr('Could not revert: '+e);}
  btn.disabled=false;btn.textContent=orig;
};}
</script>"""


def checkout_js() -> str:
    """The shared billing action script (checkout/change/cancel). Include once
    on any page that renders a tier card or billing CTA."""
    return _BILLING_JS


def _tier_cta(tier: dict, current_tier: str, has_subscription: bool,
              anon: bool = False, beta: bool = False) -> str:
    """The single button/label at the bottom of a tier card, chosen from the
    user's current effective tier + whether they have a live subscription.

    Beta: every tier is already unlocked (comped to Premium), so the paid CTAs
    make no sense — every card shows the same recessed, non-interactive
    "Unlocked in beta" plate instead of a checkout/switch button.

    Anonymous (logged-out pricing page): no session to run Checkout in, so each
    CTA is a link that creates an account first — the Premium card carries the
    7-day-trial intent, Free/Basic just start signup."""
    tid = tier["id"]
    if beta:
        return ('<div class="cta blocked" aria-disabled="true">'
                '<span class="dot"></span>Unlocked in beta</div>')
    if anon:
        if tid == TIER_FREE:
            return '<a class="btn cta" href="/signup">Start free</a>'
        if tid == TIER_PREMIUM:
            return (f'<a class="btn primary cta" href="/signup?intent=trial">'
                    f'Start {TRIAL_DAYS}-day trial</a>')
        return (f'<a class="btn primary cta" href="/signup">'
                f'Get {esc(tier["name"])}</a>')
    if tid == current_tier:
        return '<div class="current">Current plan</div>'
    if tid == TIER_FREE:
        # Downgrading to Free = cancel the paid subscription (at period end).
        return ('<button class="btn cta" onclick="jwCancelPlan(this)">'
                'Cancel subscription</button>')
    # A paid tier the user isn't on:
    if has_subscription:
        return (f'<button class="btn primary cta" '
                f'onclick="jwChangePlan(\'{tid}\',this)">Switch to '
                f'{esc(tier["name"])}</button>')
    return (f'<button class="btn primary cta" '
            f'onclick="jwStartCheckout(\'{tid}\',this)">Start '
            f'{TRIAL_DAYS}-day trial</button>')


def _tier_card(tier: dict, current_tier: str, has_subscription: bool,
               anon: bool = False, beta: bool = False) -> str:
    feats = "".join(
        f'<li><span class="ft">{esc(t)}</span>'
        f'<span class="fd">{esc(d)}</span></li>'
        for t, d in tier["features"])
    beta_tag = '<span class="beta-tag">Free in beta</span>' if beta else ""
    if tier["price"] is None:
        # Free tier has no price to strike — just carry the beta tag alongside.
        amount = (f'<div class="amount"><span class="num">Free</span>'
                  f'{beta_tag}</div>')
    elif beta:
        # Paid tier during beta: show $0 only — no regular price surfaced.
        amount = (f'<div class="amount beta">'
                  f'<span class="num">$0</span>'
                  f'{beta_tag}</div>')
    else:
        amount = (f'<div class="amount"><span class="num">{esc(tier["price"])}</span>'
                  f'<span class="per">/ {esc(PLAN_PRICE_PERIOD)}</span></div>')
    featured = " featured" if tier["id"] == TIER_PREMIUM else ""
    cta = _tier_cta(tier, current_tier, has_subscription, anon, beta)
    # No checkout fineprint during beta (nothing to buy).
    fine = ('<p class="fineprint">No charge today · Secure checkout via Stripe</p>'
            if not beta and tier["id"] in _PAID and (anon or (
                tier["id"] != current_tier and not has_subscription)) else "")
    return f"""
  <div class="tier{featured}">
    <span class="kick">{esc(tier["name"])}</span>
    {amount}
    <p class="tag">{esc(tier["tagline"])}</p>
    <hr class="rule">
    <ul class="feat">{feats}</ul>
    {cta}
    {fine}
  </div>"""


def tier_cards(current_tier: str = TIER_FREE,
               has_subscription: bool = False,
               with_status: bool = True, anon: bool = False,
               beta: bool = False) -> str:
    """The three-tier grid (Free/Basic/Premium), with the user's current tier
    marked and the right CTA per card. Shared by /pricing and Settings >
    Billing. `with_status` adds the shared error <span> the billing JS writes
    into. `anon` renders the logged-out CTAs (links to /signup); `beta` blocks
    every CTA and strikes the prices — neither needs the billing JS/status."""
    cards = "".join(
        _tier_card(t, current_tier, has_subscription, anon, beta) for t in TIERS)
    status = ('<span id="billing-status" class="billing-status"></span>'
              if with_status and not anon and not beta else "")
    return f'<div class="tiers rise">{cards}</div>{status}'


def trial_bar(remaining: int, tier: str = TIER_PREMIUM) -> str:
    """Trial-countdown bar for the dashboard. `remaining` is the whole days
    left (0 == ends today). Escalates to the danger accent in the last two
    days, but keeps a confident, non-alarmist voice throughout."""
    urgent = remaining <= 2
    if remaining <= 0:
        when = "Your trial ends <b>today</b>."
    elif remaining == 1:
        when = "Your trial ends <b>tomorrow</b>."
    else:
        when = f"<b>{remaining} days</b> left in your trial."
    cls = "trialbar urgent" if urgent else "trialbar"
    return f"""
<div class="{cls} rise">
  <span class="tk">Trial</span>
  <span class="msg">{when} Your card is on file — nothing to do to keep
    {esc(tier.capitalize())} running.</span>
  <span class="acts">
    <a class="seemore" href="/settings#billing">Manage plan</a>
  </span>
</div>"""


def upsell_bar(used: int, limit: int) -> str:
    """Contextual upgrade nudge for the dashboard: shown to a non-Premium user
    who's burned most of their monthly evaluation cap. Reuses the trial-bar
    chrome; escalates to the danger accent once the cap is fully spent."""
    spent = limit > 0 and used >= limit
    cls = "trialbar urgent" if spent else "trialbar"
    if spent:
        msg = (f"You've used all <b>{limit:,}</b> evaluations this month — "
               "scoring is paused until the 1st.")
    else:
        msg = (f"You've used <b>{used:,} of {limit:,}</b> evaluations this "
               "month.")
    return f"""
<div class="{cls} rise">
  <span class="tk">Plan</span>
  <span class="msg">{msg} Upgrade to score more jobs and unlock tailoring.</span>
  <span class="acts">
    <a class="btn small primary" href="/pricing">See plans</a>
  </span>
</div>"""


def unverified_banner(email: str) -> str:
    """Dashboard nudge for an Instant Access Mode signup that hasn't clicked
    the confirm link yet (application.SignUp's instant-access branch signs
    them straight in on an unconfirmed account). Not gated behind
    config.BILLING_ENABLED like the other banners in this module — it can
    show in any deployment, though today only Instant Access Mode ever
    produces a session with email_confirmed_at still unset. The button posts
    to the authenticated /api/account/resend-confirmation (account_routes.py)
    rather than the public /resend-confirmation, which requires a Turnstile
    token the dashboard doesn't render."""
    return f"""
<div class="trialbar rise" id="unverified-bar">
  <span class="tk">Unverified</span>
  <span class="msg">Confirm your email (<b>{esc(email)}</b>) to keep full
    access. <span id="unverified-msg"></span></span>
  <span class="acts">
    <a class="btn small primary" href="#"
      onclick="unverifiedResend(this);return false">Resend confirmation</a>
  </span>
</div>
<script>
async function unverifiedResend(btn){{
  btn.textContent = 'Sending…';
  const r = await fetch('/api/account/resend-confirmation', {{method:'POST'}});
  document.getElementById('unverified-msg').textContent =
    r.ok ? 'Sent — check your inbox.' : 'Failed — try again shortly.';
  btn.textContent = 'Resend confirmation';
}}
</script>"""


def payment_failed_bar() -> str:
    """Past-due nudge for the dashboard: the last payment failed, so the paid
    subscription lapsed and the user has dropped to the Free tier. Offers a
    fresh subscribe (Stripe handles the card). Keeps the literal
    "Subscription" wording for the gating tests."""
    return f"""
<div class="reactivate rise">
  <div class="rc-body">
    <h3>Payment failed — you're on the Free plan.</h3>
    <p>We couldn't charge your card, so your paid Subscription lapsed and
      you're back on <b>Free</b> ({_evals(FREE_SCORE_MONTHLY)} evaluations a
      month). Re-subscribe anytime — your searches, resume, and history are
      exactly where you left them.</p>
    <span id="billing-status" class="billing-status"></span>
  </div>
  <div class="rc-acts">
    <a class="btn primary" href="/pricing" style="text-align:center">See plans</a>
  </div>
</div>"""


def render_pricing(user: dict | None, current_tier: str = TIER_FREE,
                   has_subscription: bool = False, anon: bool = False,
                   beta_active: bool = False) -> str:
    """The /pricing page: value prop on top, the three tier cards below. Same
    page logged-out or in — only the CTA targets and the header/footer chrome
    differ (an account nav can't render without a session). Reachable from the
    nav, the trial bar, the settings page, and the public landing links."""
    banner = beta_banner(beta_active)
    # During beta every plan is unlocked, so the tier CTAs are blocked and the
    # price shown is $0 — no regular price surfaced. Logged-out visitors
    # instead get one clear account CTA.
    if beta_active and anon:
        beta_cta = ('<div class="price-beta-cta">'
                    '<a class="btn primary" href="/signup">'
                    'Create your free account</a>'
                    '<span class="note">No card needed — every plan is unlocked '
                    'while we\'re in beta.</span></div>')
    else:
        beta_cta = ""
    if beta_active:
        sub = ("Every plan is unlocked while Hired Watch is in beta — the full "
               "toolkit, free, no card. Here's what each plan will include when "
               "beta ends.")
    else:
        sub = ("Hired Watch scores every new posting against your criteria, "
               "tailors your application, and pings you the moment a strong "
               "match lands. Start free — upgrade when your search heats up.")
    inner = f"""
<main class="pricewrap">
  <div class="lede-col rise">
    <span class="k acc" style="display:block;margin-bottom:16px">Plans</span>
    <h1>Keep the watch <em>running.</em></h1>
    <p class="sub">{sub}</p>
    {beta_cta}
  </div>
  {tier_cards(current_tier, has_subscription, anon=anon, beta=beta_active)}
</main>"""
    if anon:
        # Logged-out: landing chrome, no billing JS (CTAs are plain signup
        # links) plus the beta banner.
        body = f"{public_header()}\n{banner}\n{inner}\n{public_footer()}"
        extra_css = LANDING_CSS + BILLING_CSS + BETA_BANNER_CSS
        return page("Pricing", body, extra_css,
                    description=_PRICING_DESCRIPTION, path="/pricing",
                    noindex=False)
    body = f'{nav(user, "pricing")}\n{banner}\n{inner}\n{_BILLING_JS}'
    extra_css = NAV_CSS + BILLING_CSS + BETA_BANNER_CSS
    return page("Pricing", body, extra_css)
