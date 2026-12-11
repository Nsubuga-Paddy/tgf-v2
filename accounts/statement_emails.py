"""
Send monthly password-protected investment statement emails.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Any

from django.conf import settings
from django.core.mail import EmailMessage
from django.db import IntegrityError
from django.db.models import Count, Q
from django.utils import timezone

from accounts.emails import get_site_base_url, log_email_for_testing
from accounts.models import (
    MemberEmailNotification,
    MemberNotification,
    StatementEmailPreference,
    UserProfile,
)
from accounts.statement_pdf import (
    build_monthly_statement_pdf,
    collect_statement_plan,
    pdf_password_from_birthdate,
    previous_calendar_month,
    statement_period_bounds,
)
from accounts.statement_preferences import PASSWORD_HINT

logger = logging.getLogger(__name__)

EVENT_TYPE = MemberEmailNotification.EventType.STATEMENT_MONTHLY


def statement_event_key(year: int, month: int) -> str:
    return f"statement:{year:04d}-{month:02d}"


def _already_sent(user, year: int, month: int) -> bool:
    return MemberEmailNotification.objects.filter(
        user=user,
        event_type=EVENT_TYPE,
        event_key=statement_event_key(year, month),
    ).exists()


def _record_sent(user, year: int, month: int, subject: str, meta: dict | None = None) -> bool:
    try:
        MemberEmailNotification.objects.create(
            user=user,
            event_type=EVENT_TYPE,
            event_key=statement_event_key(year, month),
            subject=subject,
            meta=meta or {},
            sent_at=timezone.now(),
        )
        return True
    except IntegrityError:
        return False


def _eligible_preferences():
    return (
        StatementEmailPreference.objects.filter(enabled=True)
        .annotate(project_count=Count("projects", distinct=True))
        .filter(Q(include_main_account=True) | Q(project_count__gt=0))
        .select_related("user_profile__user")
        .prefetch_related("projects")
    )


def send_statement_for_profile(
    profile: UserProfile,
    *,
    year: int,
    month: int,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Build + email one member's monthly statement. Returns a status dict."""
    user = profile.user
    email = (user.email or "").strip()
    period_start, period_end = statement_period_bounds(year, month)
    period_label = period_start.strftime("%B %Y")
    plan = collect_statement_plan(profile)

    if not plan["enabled"]:
        return {"status": "skipped", "reason": "preferences_disabled"}
    if not (
        plan["include_main_account"]
        or plan["include_rss"]
        or plan["include_gwc"]
        or plan["deferred_projects"]
    ):
        return {"status": "skipped", "reason": "no_sections_selected"}
    if not email:
        return {"status": "skipped", "reason": "no_email"}
    password = pdf_password_from_birthdate(profile.birthdate)
    if not password:
        return {"status": "skipped", "reason": "no_birthdate"}
    if _already_sent(user, year, month):
        return {"status": "skipped", "reason": "already_sent"}

    account_number = profile.account_number or "MCS"
    filename = f"MCS_Statement_{account_number}_{year:04d}-{month:02d}.pdf"
    subject = f"MCS monthly investment statement — {period_label}"

    included = []
    if plan["include_rss"]:
        included.append("Retirement Savings Scheme")
    if plan["include_gwc"]:
        included.append("Generational Wealth Creation")
    if plan["include_main_account"]:
        included.append("Main Account")
    included.extend(plan["deferred_projects"])

    site_url = get_site_base_url()
    body = (
        f"Dear {profile.display_name},\n\n"
        f"Attached is your password-protected MCS investment statement for {period_label}.\n\n"
        f"Included sections: {', '.join(included)}.\n\n"
        f"{PASSWORD_HINT}\n\n"
        f"Period: {period_start.isoformat()} to {period_end.isoformat()}.\n"
        f"Manage preferences anytime in your profile:\n"
        f"{site_url}/profile/\n\n"
        "This email does not include account balances in the body for privacy.\n\n"
        "— Mushana Cooperative Society\n"
    )

    if dry_run:
        return {
            "status": "dry_run",
            "reason": "ok",
            "email": email,
            "filename": filename,
            "sections": included,
        }

    pdf_bytes = build_monthly_statement_pdf(
        profile,
        year=year,
        month=month,
        password=password,
    )

    message = EmailMessage(
        subject=subject,
        body=body,
        from_email=getattr(settings, "DEFAULT_FROM_EMAIL", None),
        to=[email],
    )
    message.attach(filename, pdf_bytes, "application/pdf")

    log_email_for_testing(
        to_email=email,
        subject=subject,
        body=body + f"\n[attachment: {filename}, {len(pdf_bytes)} bytes, encrypted]",
        context="monthly_statement",
    )

    try:
        message.send(fail_silently=False)
    except Exception:
        logger.exception(
            "Failed to send monthly statement to user %s (%s)",
            user.get_username(),
            email,
        )
        return {"status": "failed", "reason": "smtp_error", "email": email}

    if not _record_sent(
        user,
        year,
        month,
        subject,
        meta={
            "sections": included,
            "filename": filename,
            "bytes": len(pdf_bytes),
        },
    ):
        # Another worker sent concurrently; treat as success for this member.
        return {"status": "skipped", "reason": "already_sent"}

    MemberNotification.objects.create(
        user=user,
        source=MemberNotification.Source.SYSTEM,
        title=f"Monthly investment statement · {period_start.strftime('%b %Y')}",
        body=(
            f"Your password-protected statement for {period_label} was emailed to {email}. "
            f"{PASSWORD_HINT}"
        ),
        email_sent=True,
    )
    return {
        "status": "sent",
        "reason": "ok",
        "email": email,
        "filename": filename,
        "sections": included,
    }


def send_monthly_investment_statements(
    *,
    as_of: date | None = None,
    year: int | None = None,
    month: int | None = None,
    dry_run: bool = False,
    force_day: bool = False,
) -> dict[str, Any]:
    """
    Email previous-month statements to opted-in members.

    By default only runs on days 1–7 of the month (catch-up window) unless
    year/month are passed explicitly or force_day=True.
    """
    as_of = as_of or timezone.localdate()
    if year is None or month is None:
        year, month = previous_calendar_month(as_of)
        if not force_day and as_of.day > 7:
            return {
                "as_of": as_of,
                "period": f"{year:04d}-{month:02d}",
                "sent": 0,
                "dry_run_count": 0,
                "skipped": 0,
                "failed": 0,
                "candidates": 0,
                "deferred": True,
                "dry_run": dry_run,
                "note": "Outside day 1–7 catch-up window; pass --force to run anyway.",
            }

    sent = 0
    dry_run_count = 0
    skipped = 0
    failed = 0
    reasons: dict[str, int] = {}

    prefs = list(_eligible_preferences())
    candidates = len(prefs)
    for pref in prefs:
        profile = pref.user_profile
        result = send_statement_for_profile(
            profile,
            year=year,
            month=month,
            dry_run=dry_run,
        )
        status = result.get("status")
        reason = result.get("reason") or status
        reasons[reason] = reasons.get(reason, 0) + 1
        if status == "sent":
            sent += 1
        elif status == "dry_run":
            dry_run_count += 1
        elif status == "failed":
            failed += 1
        else:
            skipped += 1

    return {
        "as_of": as_of,
        "period": f"{year:04d}-{month:02d}",
        "sent": sent,
        "dry_run_count": dry_run_count,
        "skipped": skipped,
        "failed": failed,
        "candidates": candidates,
        "reasons": reasons,
        "deferred": False,
        "dry_run": dry_run,
        "note": "",
    }
