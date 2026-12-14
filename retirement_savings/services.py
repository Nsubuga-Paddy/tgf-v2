"""
Retirement Savings Scheme — contribute from Main Account and daily interest.
"""
from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP
from typing import Any

from django.db import transaction
from django.utils import timezone

from accounts.models import MemberNotification
from main_account import services as main_ledger

from .models import RetirementAccount, RetirementLedgerEntry

Q2 = Decimal("0.01")
ZERO = Decimal("0.00")
PROJECT_LABEL = "Retirement Savings Scheme"
MIN_CONTRIBUTION = Decimal("100000")
DEFAULT_ANNUAL_RATE = Decimal("12.47")
DAYS_PER_YEAR = Decimal("365")


def _q(amount) -> Decimal:
    return Decimal(amount or 0).quantize(Q2, ROUND_HALF_UP)


def daily_rate(annual_rate_pct: Decimal) -> Decimal:
    """Nominal daily rate from annual % (12.47 → 0.1247 / 365)."""
    return (Decimal(annual_rate_pct or 0) / Decimal("100")) / DAYS_PER_YEAR


def interest_for_day(balance: Decimal, annual_rate_pct: Decimal) -> Decimal:
    base = _q(balance)
    if base <= ZERO:
        return ZERO
    return _q(base * daily_rate(annual_rate_pct))


PROJECTION_HORIZONS_YEARS = (1, 5, 10)
DAYS_PER_MONTH = Decimal("365") / Decimal("12")


def project_pot_balance(
    starting_balance: Decimal,
    monthly_contribution: Decimal,
    annual_rate_pct: Decimal,
    *,
    years: int,
) -> dict[str, Decimal]:
    """
    Illustrative projection: each month the existing pot compounds for ~365/12
    days at the daily rate, then the monthly contribution is added (new money
    starts earning the following month — same spirit as RSS day-after earning).
    """
    years = max(0, int(years))
    start = _q(starting_balance)
    monthly = _q(monthly_contribution)
    if monthly < ZERO:
        monthly = ZERO

    bal = float(start)
    contributed = Decimal("0.00")
    daily = float(daily_rate(annual_rate_pct))
    month_factor = (1.0 + daily) ** float(DAYS_PER_MONTH)

    for _ in range(years * 12):
        bal *= month_factor
        if monthly > ZERO:
            bal += float(monthly)
            contributed += monthly

    final = _q(Decimal(str(bal)))
    interest = _q(final - start - contributed)
    if interest < ZERO:
        interest = ZERO
    return {
        "years": Decimal(years),
        "months": Decimal(years * 12),
        "balance": final,
        "totalContributed": _q(contributed),
        "interestEarned": interest,
        "startingBalance": start,
        "monthlyContribution": monthly,
    }


def suggested_monthly_contribution(account: RetirementAccount | None, months: list[dict]) -> Decimal:
    """Prefer pledge, else recent contribution average, else scheme minimum."""
    if account is not None and _q(account.monthly_pledge) > ZERO:
        return _q(account.monthly_pledge)
    recent = [m for m in months if _q(m.get("contribution", 0)) > ZERO][-3:]
    if recent:
        total = sum((_q(m["contribution"]) for m in recent), ZERO)
        return _q(total / Decimal(len(recent)))
    return MIN_CONTRIBUTION


def build_balance_chart(months: list[dict]) -> list[dict[str, Any]]:
    """Month-end cash balances for the member chart (oldest → newest)."""
    points = []
    for m in months:
        points.append(
            {
                "id": m["id"],
                "label": m["label"],
                "balance": _q(m["balanceAfter"]),
                "contribution": _q(m["contribution"]),
                "interest": _q(m["interest"]),
            }
        )
    return points


def build_growth_projection(
    *,
    starting_balance: Decimal,
    monthly_contribution: Decimal,
    annual_rate_pct: Decimal,
) -> dict[str, Any]:
    horizons = [
        project_pot_balance(
            starting_balance,
            monthly_contribution,
            annual_rate_pct,
            years=years,
        )
        for years in PROJECTION_HORIZONS_YEARS
    ]
    return {
        "monthlyContribution": _q(monthly_contribution),
        "annualRate": float(annual_rate_pct),
        "startingBalance": _q(starting_balance),
        "disclaimer": (
            "Illustrative only. Assumes the current rate stays the same and you "
            "contribute every month. Actual results may differ."
        ),
        "horizons": horizons,
    }


def get_or_create_account(user) -> RetirementAccount:
    account, _ = RetirementAccount.objects.get_or_create(
        user=user,
        defaults={
            "annual_rate": DEFAULT_ANNUAL_RATE,
            "status": RetirementAccount.Status.ACTIVE,
        },
    )
    return account


def earning_balance_for_date(account: RetirementAccount, on_date: date) -> Decimal:
    """
    Balance that earns interest on `on_date`.

    New deposits and interest credited on day D start earning from D+1,
    so only ledger activity strictly before `on_date` counts.
    """
    last = (
        RetirementLedgerEntry.objects.filter(
            account=account,
            entry_date__lt=on_date,
        )
        .order_by("-entry_date", "-created_at", "-pk")
        .first()
    )
    if last is None:
        return ZERO
    return _q(last.balance_after)


def _month_label(year: int, month: int) -> str:
    return date(year, month, 1).strftime("%b %Y")


def _month_status(
    *,
    contribution: Decimal,
    pledge: Decimal,
    year: int,
    month: int,
    today: date,
) -> str:
    is_current = year == today.year and month == today.month
    is_future = (year, month) > (today.year, today.month)
    if is_future:
        return "none"
    target = pledge if pledge > ZERO else MIN_CONTRIBUTION
    if contribution >= target:
        return "paid"
    if contribution > ZERO:
        return "partial"
    if is_current:
        return "due"
    return "missed"


def build_monthly_statement(account: RetirementAccount, *, today: date | None = None) -> list[dict]:
    today = today or timezone.localdate()
    entries = list(
        RetirementLedgerEntry.objects.filter(account=account).order_by("entry_date", "created_at", "pk")
    )
    if not entries:
        return []

    by_month: dict[tuple[int, int], dict] = {}
    for entry in entries:
        key = (entry.entry_date.year, entry.entry_date.month)
        row = by_month.setdefault(
            key,
            {
                "id": f"{key[0]:04d}-{key[1]:02d}",
                "label": _month_label(key[0], key[1]),
                "contribution": ZERO,
                "interest": ZERO,
                "balance_after": ZERO,
                "days": {},
            },
        )
        if entry.entry_type == RetirementLedgerEntry.EntryType.CONTRIBUTION:
            row["contribution"] += _q(entry.amount)
        else:
            interest_amt = _q(entry.amount)
            row["interest"] += interest_amt
            day_key = entry.entry_date.isoformat()
            day_row = row["days"].setdefault(
                day_key,
                {
                    "date": day_key,
                    "label": entry.entry_date.strftime("%d %b"),
                    "interest": ZERO,
                },
            )
            day_row["interest"] += interest_amt
        row["balance_after"] = _q(entry.balance_after)

    months = []
    for (year, month) in sorted(by_month.keys()):
        row = by_month[(year, month)]
        contrib = _q(row["contribution"])
        days = [
            {
                "date": day["date"],
                "label": day["label"],
                "interest": _q(day["interest"]),
            }
            for day in sorted(row["days"].values(), key=lambda d: d["date"])
        ]
        months.append(
            {
                "id": row["id"],
                "label": row["label"],
                "contribution": contrib,
                "interest": _q(row["interest"]),
                "balanceAfter": _q(row["balance_after"]),
                "status": _month_status(
                    contribution=contrib,
                    pledge=_q(account.monthly_pledge),
                    year=year,
                    month=month,
                    today=today,
                ),
                "days": days,
            }
        )
    return months


def interest_summary(account: RetirementAccount, *, today: date | None = None) -> dict[str, Any]:
    """Credited interest buckets for the member portfolio snapshot."""
    today = today or timezone.localdate()
    today_amt = ZERO
    month_amt = ZERO
    for entry in RetirementLedgerEntry.objects.filter(
        account=account,
        entry_type=RetirementLedgerEntry.EntryType.INTEREST,
        entry_date__year=today.year,
        entry_date__month=today.month,
    ):
        amt = _q(entry.amount)
        month_amt += amt
        if entry.entry_date == today:
            today_amt += amt

    last = account.last_interest_date
    return {
        "interestToday": _q(today_amt),
        "interestThisMonth": _q(month_amt),
        "interestLifetime": _q(account.total_interest_earned),
        "lastInterestDate": last.isoformat() if last else None,
        "lastInterestLabel": last.strftime("%d %b %Y") if last else None,
    }


def _iso_week_key(d: date) -> tuple[int, int]:
    iso = d.isocalendar()
    return int(iso[0]), int(iso[1])


def _format_week_label(start: date, end: date) -> str:
    if start == end:
        return start.strftime("%d %b %Y")
    if start.year == end.year and start.month == end.month:
        return f"{start.strftime('%d')}–{end.strftime('%d %b %Y')}"
    if start.year == end.year:
        return f"{start.strftime('%d %b')} – {end.strftime('%d %b %Y')}"
    return f"{start.strftime('%d %b %Y')} – {end.strftime('%d %b %Y')}"


def recent_activity(account: RetirementAccount, *, limit: int = 12) -> list[dict]:
    """
    Member activity feed: keep contributions as individual rows, collapse
    daily interest into ISO-week summaries so the feed stays readable.
    """
    entries = list(account.entries.order_by("-entry_date", "-created_at", "-pk")[:80])
    out: list[dict] = []
    interest_bucket: dict[str, Any] | None = None

    def flush_interest():
        nonlocal interest_bucket
        if interest_bucket is None:
            return
        start = interest_bucket["start"]
        end = interest_bucket["end"]
        out.append(
            {
                "id": interest_bucket["id"],
                "title": "Interest this week" if start != end else "Interest credited",
                "date": _format_week_label(start, end),
                "amount": _q(interest_bucket["amount"]),
                "type": RetirementLedgerEntry.EntryType.INTEREST,
            }
        )
        interest_bucket = None

    for entry in entries:
        if entry.entry_type == RetirementLedgerEntry.EntryType.CONTRIBUTION:
            flush_interest()
            out.append(
                {
                    "id": f"rss-{entry.pk}",
                    "title": "Contribution",
                    "date": entry.entry_date.strftime("%d %b %Y"),
                    "amount": _q(entry.amount),
                    "type": entry.entry_type,
                }
            )
            if len(out) >= limit:
                break
            continue

        week = _iso_week_key(entry.entry_date)
        if interest_bucket is None or interest_bucket["week"] != week:
            flush_interest()
            if len(out) >= limit:
                break
            interest_bucket = {
                "id": f"rss-int-w{week[0]}-{week[1]}-{entry.pk}",
                "week": week,
                "amount": _q(entry.amount),
                "start": entry.entry_date,
                "end": entry.entry_date,
            }
        else:
            interest_bucket["amount"] += _q(entry.amount)
            # Entries are newest-first, so extend the older end of the range.
            if entry.entry_date < interest_bucket["start"]:
                interest_bucket["start"] = entry.entry_date
            if entry.entry_date > interest_bucket["end"]:
                interest_bucket["end"] = entry.entry_date

    if len(out) < limit:
        flush_interest()

    return out[:limit]


def build_member_payload(
    user,
    *,
    as_of: date | None = None,
    lazy_accrue: bool = True,
) -> dict[str, Any]:
    profile = user.profile
    account = RetirementAccount.objects.filter(user=user).first()
    today = as_of or timezone.localdate()

    if account is None:
        portfolio = {
            "cashBalance": ZERO,
            "totalContributed": ZERO,
            "totalInterestEarned": ZERO,
            "interestToday": ZERO,
            "interestThisMonth": ZERO,
            "monthlyPledge": ZERO,
            "annualRate": float(DEFAULT_ANNUAL_RATE),
            "started": False,
            "openedOn": None,
            "lastInterestDate": None,
            "lastInterestLabel": None,
        }
        months: list[dict] = []
        activity: list[dict] = []
        rate = DEFAULT_ANNUAL_RATE
    else:
        # Lazy accrual: catch the pot up whenever the member opens RSS,
        # so the portfolio does not lag if cron missed a day.
        if lazy_accrue and account.status == RetirementAccount.Status.ACTIVE:
            accrue_account_through(account, today)
            account.refresh_from_db()

        buckets = interest_summary(account, today=today)
        portfolio = {
            "cashBalance": _q(account.cash_balance),
            "totalContributed": _q(account.total_contributed),
            "totalInterestEarned": buckets["interestLifetime"],
            "interestToday": buckets["interestToday"],
            "interestThisMonth": buckets["interestThisMonth"],
            "monthlyPledge": _q(account.monthly_pledge),
            "annualRate": float(account.annual_rate),
            "started": bool(account.is_started),
            "openedOn": account.opened_on.isoformat() if account.opened_on else None,
            "lastInterestDate": buckets["lastInterestDate"],
            "lastInterestLabel": buckets["lastInterestLabel"],
        }
        months = build_monthly_statement(account, today=today)
        activity = recent_activity(account)
        rate = account.annual_rate

    chart_points = build_balance_chart(months)
    monthly_for_projection = suggested_monthly_contribution(account, months)
    projection = build_growth_projection(
        starting_balance=_q(portfolio["cashBalance"]),
        monthly_contribution=monthly_for_projection,
        annual_rate_pct=rate,
    )

    return {
        "account": {
            "accountNumber": profile.account_number or "",
        },
        "portfolio": {
            "cashBalance": float(portfolio["cashBalance"]),
            "totalContributed": float(portfolio["totalContributed"]),
            "totalInterestEarned": float(portfolio["totalInterestEarned"]),
            "interestToday": float(portfolio["interestToday"]),
            "interestThisMonth": float(portfolio["interestThisMonth"]),
            "monthlyPledge": float(portfolio["monthlyPledge"]),
            "annualRate": portfolio["annualRate"],
            "started": portfolio["started"],
            "openedOn": portfolio["openedOn"],
            "lastInterestDate": portfolio["lastInterestDate"],
            "lastInterestLabel": portfolio["lastInterestLabel"],
        },
        "months": [
            {
                "id": m["id"],
                "label": m["label"],
                "contribution": float(m["contribution"]),
                "interest": float(m["interest"]),
                "balanceAfter": float(m["balanceAfter"]),
                "status": m["status"],
                "days": [
                    {
                        "date": d["date"],
                        "label": d["label"],
                        "interest": float(d["interest"]),
                    }
                    for d in m["days"]
                ],
            }
            for m in months
        ],
        "balanceChart": [
            {
                "id": p["id"],
                "label": p["label"],
                "balance": float(p["balance"]),
                "contribution": float(p["contribution"]),
                "interest": float(p["interest"]),
            }
            for p in chart_points
        ],
        "projection": {
            "monthlyContribution": float(projection["monthlyContribution"]),
            "annualRate": projection["annualRate"],
            "startingBalance": float(projection["startingBalance"]),
            "disclaimer": projection["disclaimer"],
            "horizons": [
                {
                    "years": int(h["years"]),
                    "months": int(h["months"]),
                    "balance": float(h["balance"]),
                    "totalContributed": float(h["totalContributed"]),
                    "interestEarned": float(h["interestEarned"]),
                    "startingBalance": float(h["startingBalance"]),
                    "monthlyContribution": float(h["monthlyContribution"]),
                }
                for h in projection["horizons"]
            ],
        },
        "activity": [
            {
                "id": a["id"],
                "title": a["title"],
                "date": a["date"],
                "amount": float(a["amount"]),
                "type": a["type"],
            }
            for a in activity
        ],
        "meta": {
            "minimumContribution": float(MIN_CONTRIBUTION),
            "annualRate": float(rate),
            "rateDisplay": f"{rate:.2f}% p.a.",
            "compounding": "daily",
            "hasProjectAccess": bool(profile.has_project(PROJECT_LABEL)),
        },
    }


def build_contribute_options(profile) -> dict[str, Any]:
    available = main_ledger.available_balance(profile)
    account = RetirementAccount.objects.filter(user=profile.user).first()
    return {
        "availableMain": float(available),
        "minimumContribution": float(MIN_CONTRIBUTION),
        "annualRate": float(account.annual_rate if account else DEFAULT_ANNUAL_RATE),
        "cashBalance": float(account.cash_balance if account else ZERO),
        "monthlyPledge": float(account.monthly_pledge if account else ZERO),
        "started": bool(account.is_started) if account else False,
        "canContribute": True,
        "blockMessage": "",
        "hasProjectAccess": bool(profile.has_project(PROJECT_LABEL)),
    }


@transaction.atomic
def contribute_from_main_account(
    profile,
    amount,
    *,
    notes: str = "",
    monthly_pledge=None,
    created_by=None,
    contribution_date: date | None = None,
) -> dict[str, Any]:
    """Debit Main Account and credit the member's retirement pot."""
    if not profile.has_project(PROJECT_LABEL):
        raise ValueError("You do not have access to the Retirement Savings Scheme.")

    amount = _q(amount)
    if amount <= ZERO:
        raise ValueError("Enter a valid contribution amount.")
    if amount < MIN_CONTRIBUTION:
        raise ValueError(
            f"Retirement contributions require a minimum of UGX {MIN_CONTRIBUTION:,.0f}."
        )
    if amount > main_ledger.available_balance(profile):
        raise ValueError("Amount exceeds Main Account available balance.")

    today = contribution_date or timezone.localdate()
    note_text = (notes or "").strip()
    description = (
        f"Retirement Savings contribution of UGX {amount:,.0f} from Main Account."
    )
    if note_text:
        description = f"{description} Note: {note_text}"

    main_tx = main_ledger.invest_to_project(
        profile,
        PROJECT_LABEL,
        amount,
        description=description,
        created_by=created_by or profile.user,
    )

    account = get_or_create_account(profile.user)
    if account.status != RetirementAccount.Status.ACTIVE:
        raise ValueError("This retirement account is closed.")

    # Catch up interest through contribution day on the prior balance first.
    # Same-day deposits still start earning tomorrow (earning base excludes
    # activity on `today`).
    accrue_account_through(account, today)
    account.refresh_from_db()

    new_balance = _q(account.cash_balance + amount)
    account.cash_balance = new_balance
    account.total_contributed = _q(account.total_contributed + amount)
    if account.opened_on is None:
        account.opened_on = today
    if monthly_pledge is not None:
        pledge = _q(monthly_pledge)
        if pledge < ZERO:
            raise ValueError("Monthly pledge cannot be negative.")
        account.monthly_pledge = pledge
    elif account.monthly_pledge <= ZERO:
        account.monthly_pledge = amount
    account.save(
        update_fields=[
            "cash_balance",
            "total_contributed",
            "opened_on",
            "monthly_pledge",
            "updated_at",
        ]
    )

    entry = RetirementLedgerEntry.objects.create(
        account=account,
        entry_type=RetirementLedgerEntry.EntryType.CONTRIBUTION,
        entry_source=RetirementLedgerEntry.EntrySource.MAIN_ACCOUNT,
        amount=amount,
        entry_date=today,
        balance_after=new_balance,
        reference=main_tx.reference,
        notes=note_text,
        main_account_transaction=main_tx,
        created_by=created_by or profile.user,
    )

    MemberNotification.objects.create(
        user=profile.user,
        source=MemberNotification.Source.SYSTEM,
        title="Retirement contribution posted",
        body=(
            f"UGX {amount:,.0f} was moved from your Main Account into your "
            f"Retirement Savings pot. Receipt {main_tx.reference}."
        ),
    )

    return {
        "transaction": main_tx,
        "entry": entry,
        "account": account,
        "amount": amount,
        "receipt": main_tx.reference,
        "notes": note_text,
        "options": build_contribute_options(profile),
        # Interest already caught up for `today` above; avoid a second pass
        # that would use wall-clock "today" during backdated/admin flows.
        "dashboard": build_member_payload(
            profile.user,
            as_of=today,
            lazy_accrue=False,
        ),
    }


@transaction.atomic
def record_admin_contribution(
    account: RetirementAccount,
    amount,
    *,
    actor,
    reference: str = "",
    notes: str = "",
    contribution_date: date | None = None,
) -> RetirementLedgerEntry:
    """Record a confirmed external deposit posted by an administrator."""
    account = RetirementAccount.objects.select_for_update().get(pk=account.pk)
    if account.status != RetirementAccount.Status.ACTIVE:
        raise ValueError("This retirement account is closed.")

    amount = _q(amount)
    if amount <= ZERO:
        raise ValueError("Enter a valid contribution amount.")

    today = timezone.localdate()
    entry_date = contribution_date or today
    if entry_date > today:
        raise ValueError("A contribution date cannot be in the future.")

    latest = account.entries.order_by("-entry_date", "-created_at", "-pk").first()
    if latest and entry_date < latest.entry_date:
        raise ValueError("Admin contributions cannot be backdated before the latest ledger entry.")
    if account.last_interest_date and entry_date < account.last_interest_date:
        raise ValueError("Admin contributions cannot be backdated before interest has been posted.")

    accrue_account_through(account, entry_date)
    account.refresh_from_db()

    new_balance = _q(account.cash_balance + amount)
    account.cash_balance = new_balance
    account.total_contributed = _q(account.total_contributed + amount)
    if account.opened_on is None:
        account.opened_on = entry_date
    account.save(
        update_fields=["cash_balance", "total_contributed", "opened_on", "updated_at"]
    )

    return RetirementLedgerEntry.objects.create(
        account=account,
        entry_type=RetirementLedgerEntry.EntryType.CONTRIBUTION,
        entry_source=RetirementLedgerEntry.EntrySource.ADMIN,
        amount=amount,
        entry_date=entry_date,
        balance_after=new_balance,
        reference=(reference or "").strip(),
        notes=(notes or "").strip(),
        created_by=actor,
    )


@transaction.atomic
def accrue_account_for_date(account: RetirementAccount, on_date: date) -> Decimal:
    """
    Credit one day's interest for `on_date` if not already posted.

    Interest base = pot balance from activity before `on_date`
    (deposits on `on_date` start earning the next day).
    """
    # Serialize accrual for a pot. The RSS page may be opened in two tabs, a
    # daily job may overlap a page load, or a client may retry the request.
    # Locking and refreshing the account row makes the existing-entry check
    # below observe any interest another request just committed.
    account = RetirementAccount.objects.select_for_update().get(pk=account.pk)
    if account.status != RetirementAccount.Status.ACTIVE:
        return ZERO
    if (
        RetirementLedgerEntry.objects.filter(
            account=account,
            entry_type=RetirementLedgerEntry.EntryType.INTEREST,
            entry_date=on_date,
        ).exists()
    ):
        return ZERO

    base = earning_balance_for_date(account, on_date)
    interest = interest_for_day(base, account.annual_rate)
    if interest <= ZERO:
        # Advance the cursor so catch-up does not stall on zero-earning days
        # (e.g. contribution day itself, before funds start earning tomorrow).
        account.last_interest_date = on_date
        account.save(update_fields=["last_interest_date", "updated_at"])
        return ZERO

    last_any = (
        RetirementLedgerEntry.objects.filter(account=account)
        .order_by("-entry_date", "-created_at", "-pk")
        .first()
    )
    if last_any is not None:
        new_balance = _q(last_any.balance_after + interest)
    else:
        new_balance = _q(account.cash_balance + interest)

    account.cash_balance = new_balance
    account.total_interest_earned = _q(account.total_interest_earned + interest)
    account.last_interest_date = on_date
    account.save(
        update_fields=[
            "cash_balance",
            "total_interest_earned",
            "last_interest_date",
            "updated_at",
        ]
    )

    RetirementLedgerEntry.objects.create(
        account=account,
        entry_type=RetirementLedgerEntry.EntryType.INTEREST,
        entry_source=RetirementLedgerEntry.EntrySource.AUTOMATIC,
        amount=interest,
        entry_date=on_date,
        balance_after=new_balance,
        reference=f"RSS-INT-{on_date.isoformat()}",
        notes=f"Daily interest on UGX {base:,.2f} at {account.annual_rate}% p.a.",
    )
    return interest


def accrue_account_through(account: RetirementAccount, through_date: date) -> Decimal:
    """Accrue daily interest from day after last credit through `through_date` inclusive."""
    if through_date is None:
        return ZERO
    today = timezone.localdate()
    if through_date > today:
        through_date = today

    if account.opened_on is None and not account.entries.exists():
        return ZERO

    start = account.last_interest_date
    if start is None:
        first = (
            RetirementLedgerEntry.objects.filter(account=account)
            .order_by("entry_date", "pk")
            .first()
        )
        if first is None:
            return ZERO
        # First earning day is the day after the first contribution.
        start = first.entry_date
    else:
        start = start + timedelta(days=1)

    total = ZERO
    day = start
    while day <= through_date:
        total += accrue_account_for_date(account, day)
        account.refresh_from_db()
        day += timedelta(days=1)
    return total


def accrue_all_accounts(*, as_of: date | None = None, dry_run: bool = False) -> dict[str, Any]:
    """Run daily interest for every active retirement account through `as_of`."""
    as_of = as_of or timezone.localdate()
    qs = RetirementAccount.objects.filter(status=RetirementAccount.Status.ACTIVE)
    credited = ZERO
    accounts_touched = 0
    for account in qs.iterator():
        if dry_run:
            # Estimate only for as_of (not full catch-up).
            base = earning_balance_for_date(account, as_of)
            interest = interest_for_day(base, account.annual_rate)
            if interest > ZERO:
                credited += interest
                accounts_touched += 1
            continue
        before = account.total_interest_earned
        accrue_account_through(account, as_of)
        account.refresh_from_db()
        delta = _q(account.total_interest_earned - before)
        if delta > ZERO:
            credited += delta
            accounts_touched += 1
    return {
        "as_of": as_of,
        "accounts_touched": accounts_touched,
        "interest_credited": credited,
        "dry_run": dry_run,
    }


RSS_MONTHLY_REMINDER_TITLE = "Retirement Savings contribution reminder"


def monthly_reminder_title(as_of: date) -> str:
    """Stable per-month title used for inbox display and dedupe."""
    return f"{RSS_MONTHLY_REMINDER_TITLE} · {as_of.strftime('%b %Y')}"


def _already_reminded_this_month(user, *, as_of: date) -> bool:
    return MemberNotification.objects.filter(
        user=user,
        source=MemberNotification.Source.SYSTEM,
        title=monthly_reminder_title(as_of),
    ).exists()


def _contributed_this_month(account: RetirementAccount, *, as_of: date) -> bool:
    return RetirementLedgerEntry.objects.filter(
        account=account,
        entry_type=RetirementLedgerEntry.EntryType.CONTRIBUTION,
        entry_date__year=as_of.year,
        entry_date__month=as_of.month,
    ).exists()


def _monthly_reminder_body(account: RetirementAccount, *, as_of: date) -> str:
    month_label = as_of.strftime("%B %Y")
    pledge = _q(account.monthly_pledge)
    target = pledge if pledge > ZERO else MIN_CONTRIBUTION
    balance = _q(account.cash_balance)
    lines = [
        f"It's {month_label} — time to top up your Retirement Savings pot.",
        f"Current balance: UGX {balance:,.0f}.",
        f"Suggested contribution: UGX {target:,.0f}.",
        "Open Retirement Savings and contribute from your Main Account to keep compounding.",
    ]
    return " ".join(lines)


def send_monthly_contribution_reminders(
    *,
    as_of: date | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    """
    Create in-app MemberNotification reminders for started RSS members.

    Rules:
    - Only accounts with a first deposit (total_contributed > 0) and active status
    - At most one reminder per calendar month (deduped by month-specific title)
    - Skip members who already contributed this month
    """
    as_of = as_of or timezone.localdate()
    title = monthly_reminder_title(as_of)
    qs = (
        RetirementAccount.objects.filter(
            status=RetirementAccount.Status.ACTIVE,
            total_contributed__gt=ZERO,
        )
        .select_related("user")
        .order_by("pk")
    )

    sent = 0
    skipped_contributed = 0
    skipped_already = 0
    for account in qs.iterator():
        if _contributed_this_month(account, as_of=as_of):
            skipped_contributed += 1
            continue
        if _already_reminded_this_month(account.user, as_of=as_of):
            skipped_already += 1
            continue
        if dry_run:
            sent += 1
            continue
        MemberNotification.objects.create(
            user=account.user,
            source=MemberNotification.Source.SYSTEM,
            title=title,
            body=_monthly_reminder_body(account, as_of=as_of),
        )
        sent += 1

    return {
        "as_of": as_of,
        "sent": sent,
        "skipped_contributed": skipped_contributed,
        "skipped_already": skipped_already,
        "dry_run": dry_run,
    }
