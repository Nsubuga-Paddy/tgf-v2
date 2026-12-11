"""
Build a password-protected monthly investment statement PDF.

Sections implemented: cover, Retirement Savings, Main Account, GWC.
Other opted-in projects are listed on the cover as “see member portal”.
"""
from __future__ import annotations

from calendar import monthrange
from datetime import date
from decimal import Decimal
from io import BytesIO
from typing import Any

from django.utils import timezone
from reportlab.lib import colors, pdfencrypt
from reportlab.lib.enums import TA_CENTER, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import (
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from accounts.models import UserProfile
from accounts.statement_preferences import STATEMENT_ELIGIBLE_PROJECT_NAMES

ZERO = Decimal("0.00")
IMPLEMENTED_SECTION_NAMES = {
    "Retirement Savings Scheme",
    "Generational Wealth Creation",
}


def statement_period_bounds(year: int, month: int) -> tuple[date, date]:
    last = monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last)


def previous_calendar_month(as_of: date | None = None) -> tuple[int, int]:
    as_of = as_of or timezone.localdate()
    if as_of.month == 1:
        return as_of.year - 1, 12
    return as_of.year, as_of.month - 1


def pdf_password_from_birthdate(birthdate: date | None) -> str | None:
    if birthdate is None:
        return None
    return birthdate.strftime("%d%m%Y")


def _money(amount) -> str:
    value = Decimal(amount or 0)
    return f"UGX {value:,.0f}"


def _styles():
    base = getSampleStyleSheet()
    return {
        "title": ParagraphStyle(
            "StmtTitle",
            parent=base["Heading1"],
            fontSize=16,
            alignment=TA_CENTER,
            spaceAfter=6,
            textColor=colors.HexColor("#1e293b"),
        ),
        "subtitle": ParagraphStyle(
            "StmtSubtitle",
            parent=base["Normal"],
            fontSize=10,
            alignment=TA_CENTER,
            textColor=colors.HexColor("#475569"),
            spaceAfter=12,
        ),
        "h2": ParagraphStyle(
            "StmtH2",
            parent=base["Heading2"],
            fontSize=12,
            spaceBefore=10,
            spaceAfter=6,
            textColor=colors.HexColor("#0f172a"),
        ),
        "body": ParagraphStyle(
            "StmtBody",
            parent=base["Normal"],
            fontSize=9,
            leading=12,
            alignment=TA_LEFT,
            textColor=colors.HexColor("#334155"),
        ),
        "small": ParagraphStyle(
            "StmtSmall",
            parent=base["Normal"],
            fontSize=8,
            leading=10,
            textColor=colors.HexColor("#64748b"),
        ),
        "right": ParagraphStyle(
            "StmtRight",
            parent=base["Normal"],
            fontSize=9,
            alignment=TA_RIGHT,
        ),
    }


def _kv_table(rows: list[tuple[str, str]]) -> Table:
    data = [[Paragraph(k, _styles()["body"]), Paragraph(v, _styles()["right"])] for k, v in rows]
    table = Table(data, colWidths=[95 * mm, 75 * mm])
    table.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("LINEBELOW", (0, 0), (-1, -2), 0.25, colors.HexColor("#e2e8f0")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return table


def _activity_table(headers: list[str], rows: list[list[str]]) -> Table:
    styles = _styles()
    data = [[Paragraph(h, styles["small"]) for h in headers]]
    for row in rows:
        data.append([Paragraph(str(cell), styles["small"]) for cell in row])
    table = Table(data, colWidths=[28 * mm, 72 * mm, 35 * mm, 35 * mm])
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#f1f5f9")),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    return table


def _rss_section(profile: UserProfile, period_start: date, period_end: date, styles) -> list:
    from retirement_savings.models import RetirementAccount, RetirementLedgerEntry
    from retirement_savings.services import build_monthly_statement

    account = RetirementAccount.objects.filter(user=profile.user).first()
    story = [Paragraph("Retirement Savings Scheme", styles["h2"])]
    if account is None or not account.is_started:
        story.append(Paragraph("No Retirement Savings activity for this member.", styles["body"]))
        return story

    months = build_monthly_statement(account, today=period_end)
    month_id = f"{period_start.year:04d}-{period_start.month:02d}"
    month_row = next((m for m in months if m["id"] == month_id), None)

    contrib = month_row["contribution"] if month_row else ZERO
    interest = month_row["interest"] if month_row else ZERO
    closing = month_row["balanceAfter"] if month_row else account.cash_balance

    story.append(
        _kv_table(
            [
                ("Cash balance (period end)", _money(closing)),
                ("Contributions this month", _money(contrib)),
                ("Interest credited this month", _money(interest)),
                ("Lifetime contributed", _money(account.total_contributed)),
                ("Lifetime interest earned", _money(account.total_interest_earned)),
                ("Indicative rate", f"{account.annual_rate}% p.a. · daily compounding"),
            ]
        )
    )
    story.append(Spacer(1, 6))

    entries = list(
        RetirementLedgerEntry.objects.filter(
            account=account,
            entry_date__gte=period_start,
            entry_date__lte=period_end,
        ).order_by("entry_date", "created_at", "pk")[:40]
    )
    if entries:
        story.append(Paragraph("Activity this month", styles["body"]))
        rows = [
            [
                e.entry_date.strftime("%d %b"),
                e.get_entry_type_display(),
                _money(e.amount),
                _money(e.balance_after),
            ]
            for e in entries
        ]
        story.append(_activity_table(["Date", "Type", "Amount", "Balance"], rows))
    else:
        story.append(Paragraph("No ledger entries in this statement period.", styles["small"]))
    return story


def _main_account_section(profile: UserProfile, period_start: date, period_end: date, styles) -> list:
    from main_account.models import MainAccountTransaction
    from main_account.services import available_balance, posted_balance

    story = [Paragraph("Main Account", styles["h2"])]
    story.append(
        _kv_table(
            [
                ("Posted balance", _money(posted_balance(profile))),
                ("Available to withdraw", _money(available_balance(profile))),
            ]
        )
    )
    story.append(Spacer(1, 6))

    txs = list(
        MainAccountTransaction.objects.filter(
            user_profile=profile,
            created_at__date__gte=period_start,
            created_at__date__lte=period_end,
        ).order_by("created_at", "pk")[:40]
    )
    if txs:
        story.append(Paragraph("Activity this month", styles["body"]))
        rows = []
        for tx in txs:
            sign = "+" if tx.direction == MainAccountTransaction.Direction.CREDIT else "−"
            label = tx.description or tx.source_label or tx.get_category_display()
            rows.append(
                [
                    timezone.localtime(tx.created_at).strftime("%d %b"),
                    label[:48],
                    f"{sign}{_money(tx.amount).replace('UGX ', '')}",
                    _money(tx.balance_after),
                ]
            )
        story.append(_activity_table(["Date", "Description", "Amount", "Balance"], rows))
    else:
        story.append(Paragraph("No Main Account activity in this statement period.", styles["small"]))
    return story


def _gwc_section(profile: UserProfile, period_end: date, styles) -> list:
    from gwc.models import GWCFixedDeposit
    from gwc.services import deposit_to_display, portfolio_summary_for_user

    story = [Paragraph("Generational Wealth Creation", styles["h2"])]
    totals = portfolio_summary_for_user(profile.user, as_of=period_end)
    story.append(
        _kv_table(
            [
                ("Active / matured principal", _money(totals["total_principal"])),
                ("Accrued interest (net)", _money(totals["total_accrued_interest"])),
                ("Projected at maturity", _money(totals["total_maturity_value"])),
                ("Redeemable interest", _money(totals["total_redeemable_interest"])),
            ]
        )
    )
    story.append(Spacer(1, 6))

    deposits = list(
        GWCFixedDeposit.objects.filter(
            user=profile.user,
            status__in=[
                GWCFixedDeposit.Status.ACTIVE,
                GWCFixedDeposit.Status.MATURED,
            ],
        ).order_by("start_date", "pk")[:15]
    )
    if not deposits:
        story.append(Paragraph("No active or matured GWC deposits.", styles["small"]))
        return story

    story.append(Paragraph("Deposits", styles["body"]))
    rows = []
    for dep in deposits:
        row = deposit_to_display(dep, as_of=period_end)
        rows.append(
            [
                str(row["deposit_id"]),
                f"{row['start_date']} → {row['maturity_date']}",
                _money(row["principal_amount"]),
                _money(row["accrued_interest"]),
            ]
        )
    story.append(_activity_table(["Deposit", "Term", "Principal", "Accrued"], rows))
    return story


def collect_statement_plan(profile: UserProfile) -> dict[str, Any]:
    """Which sections to include based on saved preferences."""
    from accounts.statement_preferences import get_or_create_preference

    pref = get_or_create_preference(profile)
    selected_names = list(pref.projects.values_list("name", flat=True))
    return {
        "enabled": bool(pref.enabled),
        "include_main_account": bool(pref.include_main_account),
        "selected_project_names": selected_names,
        "include_rss": "Retirement Savings Scheme" in selected_names,
        "include_gwc": "Generational Wealth Creation" in selected_names,
        "deferred_projects": [
            name
            for name in selected_names
            if name not in IMPLEMENTED_SECTION_NAMES
            and name in STATEMENT_ELIGIBLE_PROJECT_NAMES
        ],
    }


def build_monthly_statement_pdf(
    profile: UserProfile,
    *,
    year: int,
    month: int,
    password: str,
) -> bytes:
    """Return encrypted PDF bytes for the given calendar month."""
    period_start, period_end = statement_period_bounds(year, month)
    plan = collect_statement_plan(profile)
    styles = _styles()
    user = profile.user
    display_name = (
        profile.display_name
        if hasattr(profile, "display_name")
        else (user.get_full_name() or user.get_username())
    )
    period_label = period_start.strftime("%B %Y")
    account_number = profile.account_number or "—"

    included = []
    if plan["include_rss"]:
        included.append("Retirement Savings Scheme")
    if plan["include_gwc"]:
        included.append("Generational Wealth Creation")
    if plan["include_main_account"]:
        included.append("Main Account")
    included.extend(plan["deferred_projects"])

    story: list = []
    story.append(Paragraph("MCS Investment Statement", styles["title"]))
    story.append(
        Paragraph(
            f"{period_label} · Confidential · Password protected",
            styles["subtitle"],
        )
    )
    story.append(
        _kv_table(
            [
                ("Member", display_name),
                ("Account number", account_number),
                ("Statement period", f"{period_start.isoformat()} to {period_end.isoformat()}"),
                ("Generated", timezone.localdate().isoformat()),
                ("Sections included", ", ".join(included) if included else "None"),
            ]
        )
    )
    story.append(Spacer(1, 8))
    story.append(
        Paragraph(
            "This PDF is encrypted. The password is your date of birth in DDMMYYYY format. "
            "Figures are indicative and may change with rates, pending approvals, and postings.",
            styles["small"],
        )
    )

    if plan["include_rss"]:
        story.extend(_rss_section(profile, period_start, period_end, styles))
    if plan["include_main_account"]:
        story.extend(_main_account_section(profile, period_start, period_end, styles))
    if plan["include_gwc"]:
        story.extend(_gwc_section(profile, period_end, styles))

    for name in plan["deferred_projects"]:
        story.append(Paragraph(name, styles["h2"]))
        story.append(
            Paragraph(
                "A detailed PDF section for this project will be added soon. "
                "Please use the MCS member portal for the latest figures.",
                styles["body"],
            )
        )

    story.append(Spacer(1, 12))
    story.append(
        Paragraph(
            "Manage monthly statement email preferences in Profile → Monthly statement emails.",
            styles["small"],
        )
    )

    buffer = BytesIO()
    encrypt = pdfencrypt.StandardEncryption(
        userPassword=password,
        ownerPassword=f"mcs-{password}",
        canPrint=1,
        canModify=0,
        canCopy=0,
        canAnnotate=0,
    )
    doc = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=16 * mm,
        rightMargin=16 * mm,
        topMargin=16 * mm,
        bottomMargin=16 * mm,
        title=f"MCS Statement {period_label}",
        author="Mushana Cooperative Society",
        encrypt=encrypt,
    )
    doc.build(story)
    return buffer.getvalue()
