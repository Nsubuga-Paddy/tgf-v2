from __future__ import annotations

from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal

from django.core.exceptions import ValidationError as DjangoValidationError
from django.utils import timezone
from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView

from core.dashboard_service import build_member_dashboard
from help_center.models import HelpVideo

PROJECT_52WSC = "52 Weeks Saving Challenge"
PROJECT_CGF = "Commercial Goat Farming"
PROJECT_GWC = "Generational Wealth Creation"
PROJECT_REP = "Real Estate Projects"
PROJECT_RSS = "Retirement Savings Scheme"
TARGET_52WSC = Decimal("13780000")


def to_cooperative_datetime(value: datetime) -> datetime:
    """
    Normalize any datetime for member-facing display.

    All members (any browser/timezone) see cooperative business time
    (settings.TIME_ZONE, Africa/Kampala), so shared records stay consistent.

    - Aware values (normal USE_TZ / Postgres UTC) are converted into TIME_ZONE.
    - Naive legacy values are treated as already recorded in TIME_ZONE.
    """
    business_tz = timezone.get_default_timezone()
    if timezone.is_naive(value):
        return timezone.make_aware(value, business_tz)
    return timezone.localtime(value, business_tz)


def date_label(value) -> str:
    """Match Django template filters like date:\"M d, Y\"."""
    if not value:
        return "-"
    if isinstance(value, datetime):
        value = to_cooperative_datetime(value).date()
    if isinstance(value, date):
        return value.strftime("%b %d, %Y")
    return str(value)


def gwc_date_label(value) -> str:
    """Day-first labels used on the GWC member page (e.g. 1 Mar 2026)."""
    if not value:
        return "-"
    if isinstance(value, datetime):
        value = to_cooperative_datetime(value).date()
    if isinstance(value, date):
        return f"{value.day} {value.strftime('%b %Y')}"
    return str(value)


def calendar_week_of_year(today: date | None = None) -> int:
    """Same formula as savings_52_weeks member/group dashboards (Jan 1 based)."""
    today = today or date.today()
    days_elapsed = (today - date(today.year, 1, 1)).days
    return min(days_elapsed // 7 + 1, 52)


def money2(value) -> float:
    if value is None:
        return 0.0
    if isinstance(value, Decimal):
        return float(value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))
    return float(Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def money(value) -> int:
    if value is None:
        return 0
    if isinstance(value, Decimal):
        return int(value.quantize(Decimal("1")))
    return int(value)


def ugx(value) -> str:
    return f"UGX {money(value):,}"


def compact_ugx(value) -> str:
    amount = money(value)
    if amount >= 1_000_000:
        exact = amount % 1_000_000 == 0
        return f"UGX {amount / 1_000_000:.{0 if exact else 1}f}M"
    if amount >= 1_000:
        return f"UGX {amount / 1_000:.0f}K"
    return ugx(amount)


def date_display(value) -> str:
    if not value:
        return ""
    if isinstance(value, datetime):
        return to_cooperative_datetime(value).strftime("%d %b %Y")
    if isinstance(value, date):
        return value.strftime("%d %b %Y")
    return str(value)


def frontend_icon(icon: str) -> str:
    icon = icon or ""
    mapping = {
        "fa-piggy-bank": "piggy",
        "fa-hand-holding-heart": "heart",
        "fa-horse": "goat",
        "fa-city": "building",
        "fa-lock": "lock",
        "fa-users": "users",
        "fa-mug-hot": "coffee",
        "fa-seedling": "seedling",
        "fa-hand-holding-usd": "hand",
        "fa-landmark": "landmark",
        "fa-shield-alt": "shield",
        "fa-user-clock": "clock",
    }
    return mapping.get(icon, "piggy")


def project_id(name: str) -> str:
    lowered = (name or "").lower()
    if "52" in lowered:
        return "52wsc"
    if "generational" in lowered or "gwc" in lowered:
        return "gwc"
    if "goat" in lowered:
        return "cgf"
    if "real estate" in lowered:
        return "rep"
    if "fixed" in lowered:
        return "fsa"
    if "club" in lowered:
        return "clubs"
    if "coffee" in lowered:
        return "coffee"
    if "cocoa" in lowered:
        return "cocoa"
    if "loan" in lowered:
        return "loans"
    return lowered.replace(" ", "-")


def short_name(name: str) -> str:
    pid = project_id(name)
    return {
        "52wsc": "52WSC",
        "gwc": "GWC",
        "cgf": "CGF",
        "rep": "REP",
        "fsa": "FSA",
    }.get(pid, (name or "Project")[:8].upper())


def serialize_project_card(card: dict) -> dict:
    progress = card.get("progress") or {}
    status_class = card.get("status_class") or "st-active"
    return {
        "id": card.get("card_id") or project_id(card.get("name")),
        "name": card.get("name") or "Project",
        "shortName": short_name(card.get("name")),
        "icon": frontend_icon(card.get("icon")),
        "invested": money(card.get("invested")),
        "status": card.get("status_tag") or "Active",
        "statusClass": status_class,
        "cycleLine": card.get("cycle_line") or "",
        "progress": int(progress.get("pct") or 0),
        "stats": [
            {
                "label": stat.get("label") or "",
                "value": stat.get("value") if stat.get("raw") else compact_ugx(stat.get("value")),
            }
            for stat in card.get("stats", [])
        ],
    }


def serialize_matured_project(card: dict) -> dict:
    redeem_deposits = []
    for row in card.get("redeem_deposits") or []:
        redeem_deposits.append(
            {
                "depositId": row.get("deposit_id") or "",
                "redeemable": money(row.get("redeemable")),
                "principal": money(row.get("principal")),
            }
        )
    return {
        "id": card.get("id") or f"matured-{card.get('project_id') or 'project'}",
        "projectId": card.get("project_id") or "",
        "name": card.get("name") or "Project",
        "shortName": card.get("short_name") or short_name(card.get("name")),
        "icon": frontend_icon(card.get("icon")),
        "maturedOn": card.get("matured_on") or "",
        "cycleLine": card.get("cycle_line") or "",
        "principal": money(card.get("principal")),
        "earnings": money(card.get("earnings")),
        "availableAmount": money(card.get("available_amount")),
        "nextBestAction": card.get("next_best_action") or "",
        "maturedGoats": int(card.get("matured_goats") or 0),
        "maturedKids": int(card.get("matured_kids") or 0),
        "actionKind": card.get("action_kind") or "",
        "depositId": card.get("deposit_id") or "",
        "redeemDeposits": redeem_deposits,
    }


def serialize_discover(project: dict) -> dict:
    state = project.get("state")
    return {
        # Numeric Project.pk — required to submit ProjectAccessRequest.
        "id": project.get("id"),
        "slug": project_id(project.get("name")),
        "name": project.get("name") or "Project",
        "icon": frontend_icon(project.get("icon")),
        "summary": project.get("summary") or "More details coming soon.",
        "rate": project.get("rate") or "",
        "minEntry": project.get("min_entry") or "",
        "cycle": project.get("cycle") or "",
        "requestStatus": "pending" if state == "pending" else None,
        "availability": state,
        "wasRejected": bool(project.get("was_rejected")),
        "canRequest": state == "request",
    }


def item_value(item, key, default=None):
    if isinstance(item, dict):
        return item.get(key, default)
    return getattr(item, key, default)


def serialize_transaction(txn) -> dict:
    """Shape expected by React TransactionHistoryModal / downloadTransactionsCsv."""
    signed = item_value(txn, "signed_amount", None)
    if signed is None:
        raw_amount = item_value(txn, "amount") or 0
        direction = (item_value(txn, "direction") or "").lower()
        if direction == "debit":
            signed = -abs(Decimal(str(raw_amount)))
        else:
            signed = Decimal(str(raw_amount))
    amount = money(signed)

    category_key = item_value(txn, "category") or ""
    category_label = ""
    if hasattr(txn, "get_category_display"):
        try:
            category_label = txn.get_category_display()
        except Exception:
            category_label = str(category_key).replace("_", " ").title()
    else:
        category_label = str(category_key).replace("_", " ").title()

    title = (
        item_value(txn, "source_label")
        or item_value(txn, "label")
        or item_value(txn, "description")
        or category_label
        or "Transaction"
    )
    description = (item_value(txn, "description") or "").strip()
    meta_parts = [part for part in (category_label, description) if part and part != title]
    meta = " - ".join(meta_parts) if meta_parts else category_label or "Main account"

    created = item_value(txn, "created_at") or item_value(txn, "date")
    if isinstance(created, datetime):
        at_iso = to_cooperative_datetime(created).isoformat()
    elif isinstance(created, date):
        at_iso = datetime.combine(created, datetime.min.time()).isoformat()
    else:
        at_iso = str(created) if created else ""

    return {
        "id": str(
            item_value(txn, "id")
            or item_value(txn, "reference")
            or at_iso
            or title
        ),
        "title": title,
        "label": title,
        "meta": meta,
        "at": at_iso,
        "ref": item_value(txn, "reference") or "",
        "amount": amount,
        "category": "in" if amount >= 0 else "out",
    }


def serialize_profile(user) -> dict:
    profile = user.profile
    return {
        "firstName": user.first_name or "",
        "lastName": user.last_name or "",
        "fullName": profile.display_name,
        "username": user.username,
        "email": user.email or "",
        "accountNumber": profile.account_number or "",
        "memberSince": date_display(profile.created_at),
        "whatsapp": str(profile.whatsapp_number or ""),
        "nationalId": profile.national_id or "",
        "tinNumber": profile.tin_number or "",
        "address": profile.address or "",
        "birthdate": profile.birthdate.isoformat() if profile.birthdate else "",
        "bio": profile.bio or "",
        "isVerified": profile.is_verified,
        "bankName": profile.bank_name or "",
        "bankAccountNumber": profile.bank_account_number or "",
        "bankAccountName": profile.bank_account_name or "",
    }


def quantity(value) -> float:
    if value is None:
        return 0.0
    return float(value)


def serialize_shareholding_from_dashboard(ctx: dict) -> dict:
    """Map dashboard_service coop_* fields to the React shareholding shape."""
    summary = ctx.get("coop_summary") or {}
    is_shareholder = bool(ctx.get("is_shareholder"))
    return serialize_shareholding_summary(
        summary,
        is_shareholder=is_shareholder,
        election_open=bool(ctx.get("coop_election_open")),
        display_state="full" if is_shareholder else "no_access",
        claim_state=ctx.get("coop_dividend_claim") or {},
    )


def serialize_shareholding_summary(
    summary: dict | None,
    *,
    is_shareholder: bool,
    election_open: bool = False,
    display_state: str = "no_access",
    claim_state: dict | None = None,
) -> dict:
    """
    Align with cooperative_shareholding.services.build_shareholding_summary keys
    used by the Django dashboard/profile templates.
    """
    summary = summary or {}
    claim_state = claim_state or {}
    rate_pct = summary.get("dividend_rate_percent")
    if rate_pct is None and summary.get("dividend_rate") is not None:
        try:
            rate_pct = (Decimal(str(summary["dividend_rate"])) * Decimal("100")).quantize(
                Decimal("0.01")
            )
        except Exception:
            rate_pct = None

    shares_held = quantity(summary.get("total_shares"))
    dividend_eligible = quantity(summary.get("dividend_eligible_shares"))
    return {
        "isShareholder": is_shareholder,
        "displayState": display_state,
        "sharesHeld": shares_held,
        "sharesHeldDisplay": summary.get("total_shares_display")
        or (f"{shares_held:g}" if shares_held else "0"),
        "portfolioValue": money(summary.get("portfolio_value")),
        "dividendEligible": dividend_eligible,
        "dividendEligibleDisplay": summary.get("dividend_eligible_shares_display")
        or (f"{dividend_eligible:g}" if dividend_eligible else "0"),
        "dividendEligibleValue": money(summary.get("dividend_eligible_value")),
        "expectedDividend": money(summary.get("expected_dividend")),
        "dividendRate": f"{rate_pct}%" if rate_pct is not None else "",
        "dividendRatePercent": float(rate_pct) if rate_pct is not None else 0,
        "certificateStatus": summary.get("certificate_status") or "",
        "certificateNumber": "",
        "memberSince": summary.get("year_joined") or "",
        "yearJoined": summary.get("year_joined") or "",
        "electionOpen": election_open,
        "electionDeadline": "",
        "equityBadge": "Shareholder" if is_shareholder else "Member",
        "tier": summary.get("tier") or "",
        "tierEmoji": summary.get("tier_emoji") or "",
        "newEraShares": quantity(summary.get("new_era_shares")),
        "newEraSharesDisplay": summary.get("new_era_shares_display") or "0",
        "newEraValue": money(summary.get("new_era_value")),
        "newSharePurchasePrice": money(summary.get("new_share_purchase_price")),
        "legacyValuePerShare": money(summary.get("legacy_value_per_share")),
        "totalDividendsEarned": 0,
        "issuancePeriodName": summary.get("issuance_period_name") or "",
        "canClaimDividend": bool(claim_state.get("can_claim")),
        "claimableDividend": money(claim_state.get("claimable_dividend")),
        "dividendClaimPending": bool(claim_state.get("claim_pending")),
        "dividendClaimStatus": claim_state.get("claim_status") or "",
        "dividendClaimStatusDisplay": claim_state.get("claim_status_display") or "",
        "dividendClaimBlockReason": claim_state.get("block_reason") or "",
        "dividendClaimBlockMessage": claim_state.get("block_message") or "",
    }


def _action_tone(project: str) -> str:
    key = (project or "").lower()
    if key in {"52wsc", "wsc"}:
        return "wsc"
    if key == "cgf":
        return "cgf"
    if "real estate" in key or key == "rep":
        return "rep"
    if key in {"cooperative", "platform", "clubs"}:
        return "coop"
    if key == "main":
        return "main"
    return "coop"


def _sort_dt(value):
    if not value:
        return timezone.now()
    if isinstance(value, datetime):
        return to_cooperative_datetime(value)
    return value


def build_action_requests(profile) -> list[dict]:
    """Mirror Django ProfileView's all_action_requests for the React profile panel."""
    from accounts.models import ProjectAccessRequest
    from realestate_projects.models import RealEstateProjectActionRequest

    rows: list[dict] = []

    def add(
        *,
        req_id: str,
        project: str,
        type_label: str,
        detail: str,
        status: str,
        status_display: str,
        created_at,
    ):
        rows.append(
            {
                "id": req_id,
                "project": project,
                "typeLabel": type_label,
                "detail": detail,
                "status": (status or "").lower(),
                "statusDisplay": status_display,
                "createdAt": date_display(created_at),
                "tone": _action_tone(project),
                "_sort": _sort_dt(created_at),
            }
        )

    for r in profile.withdrawal_requests.all().order_by("-created_at"):
        add(
            req_id=f"w52-wd-{r.pk}",
            project="52WSC",
            type_label="Withdrawal",
            detail=ugx(r.amount),
            status=r.status,
            status_display=r.get_status_display(),
            created_at=r.created_at,
        )

    for r in profile.gwc_contributions.all().order_by("-created_at"):
        add(
            req_id=f"w52-gwc-{r.pk}",
            project="52WSC",
            type_label="Transfer to GWC",
            detail=ugx(r.amount),
            status=r.status,
            status_display=r.get_status_display(),
            created_at=r.created_at,
        )

    for r in profile.project_access_requests.select_related("project").order_by("-created_at"):
        detail = r.project.name
        if r.member_notes:
            detail += f" · {r.member_notes[:80]}"
        if r.status == ProjectAccessRequest.STATUS_REJECTED and r.admin_notes:
            detail += f" · Reason: {r.admin_notes}"
        add(
            req_id=f"par-{r.pk}",
            project="Platform",
            type_label="Project access",
            detail=detail,
            status=r.status,
            status_display=r.get_status_display(),
            created_at=r.created_at,
        )

    for r in profile.cgf_action_requests.all().order_by("-created_at"):
        detail = f"{r.goats_count or 0} goats"
        if r.request_type == "sell_cash_out":
            detail += f" · {ugx(r.cash_value)}"
        type_map = {
            "sell_cash_out": "Sell & Cash Out",
            "take_goats": "Take Goats",
            "transfer": "Transfer",
            "transfer_to_main": "Transfer to Main Account",
        }
        add(
            req_id=f"cgf-{r.pk}",
            project="CGF",
            type_label=type_map.get(r.request_type, r.request_type),
            detail=detail,
            status=r.status,
            status_display=r.get_status_display(),
            created_at=r.created_at,
        )

    for r in profile.user.realestate_action_requests.all().order_by("-created_at"):
        type_map = {
            RealEstateProjectActionRequest.ACTION_WITHDRAW: "Withdraw from Real Estate",
            RealEstateProjectActionRequest.ACTION_REFUND: "Refund to Main Account",
            RealEstateProjectActionRequest.ACTION_TRANSFER_GWC: "Transfer to GWC",
            RealEstateProjectActionRequest.ACTION_TRANSFER_NAMAYUMBA: "Transfer to Namayumba estate",
        }
        add(
            req_id=f"rep-{r.pk}",
            project="Real Estate",
            type_label=type_map.get(r.action_type, r.action_type),
            detail=f"{r.project.name} · {ugx(r.amount)}",
            status=r.status,
            status_display=r.get_status_display(),
            created_at=r.created_at,
        )

    # Main-account ledger requests (newer than legacy 52WSC withdrawals)
    if hasattr(profile, "main_account_withdrawals"):
        for r in profile.main_account_withdrawals.all().order_by("-created_at"):
            add(
                req_id=f"main-wd-{r.pk}",
                project="MAIN",
                type_label="Main account withdrawal",
                detail=ugx(r.amount),
                status=r.status,
                status_display=r.get_status_display(),
                created_at=r.created_at,
            )

    if hasattr(profile, "project_transfer_requests"):
        for r in profile.project_transfer_requests.all().order_by("-created_at"):
            add(
                req_id=f"xfer-{r.pk}",
                project="MAIN",
                type_label="Transfer to main",
                detail=f"{r.project_label} · {ugx(r.amount)}",
                status=r.status,
                status_display=r.get_status_display(),
                created_at=r.created_at,
            )

    if hasattr(profile, "loan_applications"):
        for r in profile.loan_applications.all().order_by("-created_at"):
            add(
                req_id=f"loan-app-{r.pk}",
                project="Loans",
                type_label="Loan application",
                detail=f"{r.reference} - {ugx(r.amount_requested)}",
                status=r.status,
                status_display=r.get_status_display(),
                created_at=r.created_at,
            )

    try:
        coop_holding = profile.user.cooperative_shareholding
    except Exception:
        coop_holding = None

    if coop_holding:
        from cooperative_shareholding.models import DividendAllocationLine

        for sub in coop_holding.dividend_choices.prefetch_related("allocation_lines").order_by(
            "-created_at"
        ):
            for line in sub.allocation_lines.all():
                add(
                    req_id=f"coop-div-{sub.pk}-{line.pk}",
                    project="Cooperative",
                    type_label=f"Dividend - {line.get_action_type_display()}",
                    detail=ugx(line.amount),
                    status=sub.status,
                    status_display=sub.get_status_display(),
                    created_at=sub.created_at,
                )

    rows.sort(key=lambda item: item["_sort"], reverse=True)
    for item in rows:
        item.pop("_sort", None)
    return rows


def build_profile_shareholding(profile) -> dict:
    """Mirror ProfileView cooperative shareholding context for the React profile page."""
    try:
        from cooperative_shareholding.services import (
            build_shareholding_summary,
            cooperative_display_state,
            dividend_claim_state,
        )
    except Exception:
        return serialize_shareholding_summary(
            None, is_shareholder=False, display_state="no_access"
        )

    holding = None
    try:
        holding = profile.user.cooperative_shareholding
    except Exception:
        holding = None

    display_state = cooperative_display_state(profile, holding)
    if display_state != "full" or holding is None:
        return serialize_shareholding_summary(
            None,
            is_shareholder=False,
            display_state=display_state,
        )

    summary = build_shareholding_summary(holding)
    return serialize_shareholding_summary(
        summary,
        is_shareholder=True,
        election_open=bool(getattr(holding, "dividend_election_open", False)),
        display_state="full",
        claim_state=dividend_claim_state(holding),
    )


def _missing_dividend_claim_profile_fields(profile) -> list[str]:
    missing = []
    if not profile.whatsapp_number:
        missing.append("Phone Number")
    if not profile.national_id:
        missing.append("National ID")
    bank_ok = all(
        [
            (profile.bank_name or "").strip(),
            (profile.bank_account_number or "").strip(),
            (profile.bank_account_name or "").strip(),
        ]
    )
    if not bank_ok:
        missing.append("Bank Account Details")
    return missing


class ClaimDividendAPIView(APIView):
    """Claim earned cooperative dividends to Main Account (pending admin approval)."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from cooperative_shareholding.services import (
            PROJECT_NAME,
            claim_dividend_to_main_account,
            cooperative_display_state,
        )

        profile = request.user.profile
        if not profile.projects.filter(name=PROJECT_NAME).exists():
            return Response(
                {"detail": "You do not have access to Cooperative Shareholding."},
                status=status.HTTP_403_FORBIDDEN,
            )

        missing = _missing_dividend_claim_profile_fields(profile)
        if missing:
            return Response(
                {
                    "detail": (
                        "Please complete your profile before claiming dividends: "
                        + ", ".join(missing)
                        + "."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            holding = request.user.cooperative_shareholding
        except Exception:
            holding = None
        if holding is None or cooperative_display_state(profile, holding) != "full":
            return Response(
                {"detail": "Your shareholding record is not available yet."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            submission = claim_dividend_to_main_account(
                holding,
                member_notes=(request.data.get("notes") or "").strip(),
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception:
            return Response(
                {
                    "detail": (
                        "Could not submit the dividend claim right now. Please try again shortly."
                    )
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(
            {
                "detail": (
                    "Dividend claim submitted. After approval, the amount will be credited "
                    "to your Main Account so you can request a withdrawal."
                ),
                "request": {
                    "id": submission.pk,
                    "amount": money(submission.total_dividend),
                    "status": submission.status,
                    "statusDisplay": submission.get_status_display(),
                },
            },
            status=status.HTTP_201_CREATED,
        )


def _serialize_dashboard_pending_requests(profile) -> list[dict]:
    """Real pending action items for the home dashboard (not placeholder stubs)."""
    rows = []
    for item in build_action_requests(profile):
        if (item.get("status") or "").lower() != "pending":
            continue
        rows.append(
            {
                "id": item["id"],
                "label": item.get("typeLabel") or "Pending request",
                "detail": item.get("detail") or "",
                "project": item.get("project") or "",
                "status": item.get("status") or "pending",
                "statusDisplay": item.get("statusDisplay") or "Pending",
                "tone": item.get("tone") or "coop",
                "createdAt": item.get("createdAt") or "",
            }
        )
    return rows


class DashboardAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        ctx = build_member_dashboard(request.user)
        member_profile = request.user.profile
        shareholding = serialize_shareholding_from_dashboard(ctx)
        # Keep portfolio value in sync with dashboard_service even if summary is empty.
        if ctx.get("coop_portfolio_value") is not None:
            shareholding["portfolioValue"] = money(ctx.get("coop_portfolio_value"))
        if ctx.get("coop_year_joined"):
            shareholding["memberSince"] = ctx.get("coop_year_joined")
            shareholding["yearJoined"] = ctx.get("coop_year_joined")
        is_shareholder = bool(shareholding.get("isShareholder"))
        dashboard = {
            "member": {
                "firstName": ctx.get("first_name") or request.user.first_name or request.user.username,
                "fullName": ctx.get("member_name") or member_profile.display_name,
                "initials": ctx.get("initials") or member_profile.initials,
                "accountNumber": ctx.get("account_number") or member_profile.account_number or "",
                "isVerified": bool(ctx.get("is_verified")),
                "isShareholder": is_shareholder,
            },
            "mainAccount": {
                "available": money(ctx.get("main_available")),
                "posted": money(ctx.get("main_posted")),
                "pendingWithdrawal": money(ctx.get("main_pending_withdrawal")),
            },
            "lifetime": {
                "totalInvestedEver": money(ctx.get("total_invested")),
                "totalWithdrawnEver": 0,
            },
            "shareholding": shareholding,
            "myProjects": [serialize_project_card(card) for card in ctx.get("my_projects", [])],
            "otherProjects": [serialize_discover(project) for project in ctx.get("discover_projects", [])],
            "maturedProjects": [
                serialize_matured_project(card) for card in ctx.get("matured_projects", [])
            ],
            "pendingRequests": _serialize_dashboard_pending_requests(request.user.profile),
            "actionRequests": [
                item
                for item in build_action_requests(request.user.profile)
            ][:12],
            "transactions": [serialize_transaction(txn) for txn in ctx.get("transactions", [])],
            "totals": {
                "totalPortfolio": money(ctx.get("total_portfolio")),
                "invested": money(ctx.get("total_invested")),
                "pendingWithheld": money(ctx.get("pending_withheld")),
            },
            "profile": serialize_profile(request.user),
        }
        return Response(dashboard)


class ProfileAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        profile = request.user.profile
        granted = list(profile.projects.values_list("name", flat=True))
        access_requests = [
            {
                "id": f"par-{req.pk}",
                "project": req.project.name,
                "status": req.status,
                "statusDisplay": req.get_status_display(),
                "createdAt": date_display(req.created_at),
                "adminNotes": req.admin_notes or "",
            }
            for req in profile.project_access_requests.select_related("project").order_by("-created_at")[:20]
        ]
        requestable = [
            {"id": project_id(project.name), "name": project.name}
            for project in profile.projects.model.objects.filter(is_public=True, accepts_requests=True)
            .exclude(pk__in=profile.projects.values_list("pk", flat=True))
            .order_by("sort_order", "name")
        ]
        shareholding = build_profile_shareholding(profile)
        return Response(
            {
                "profile": serialize_profile(request.user),
                "grantedProjects": granted,
                "requestableProjects": requestable,
                "projectAccessRequests": access_requests,
                "actionRequests": build_action_requests(profile),
                "shareholding": shareholding,
                "isShareholder": bool(shareholding.get("isShareholder")),
            }
        )

    def patch(self, request):
        user = request.user
        profile = user.profile
        data = request.data
        for attr, field in (
            ("firstName", "first_name"),
            ("lastName", "last_name"),
            ("email", "email"),
        ):
            if attr in data:
                setattr(user, field, (data.get(attr) or "").strip())
        for attr, field in (
            ("nationalId", "national_id"),
            ("tinNumber", "tin_number"),
            ("address", "address"),
            ("bio", "bio"),
            ("bankName", "bank_name"),
            ("bankAccountNumber", "bank_account_number"),
            ("bankAccountName", "bank_account_name"),
        ):
            if attr in data:
                setattr(profile, field, (data.get(attr) or "").strip() or None)
        if "whatsapp" in data:
            profile.whatsapp_number = (
                str(data.get("whatsapp") or "").strip().replace(" ", "").replace("-", "")
            )
        if "birthdate" in data:
            value = (data.get("birthdate") or "").strip()
            try:
                profile.birthdate = date.fromisoformat(value) if value else None
            except ValueError:
                return Response(
                    {"detail": "Date of birth must be YYYY-MM-DD."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        try:
            profile.full_clean(exclude=["photo"])
        except DjangoValidationError as exc:
            return Response(exc.message_dict, status=status.HTTP_400_BAD_REQUEST)
        user.save()
        profile.save()
        return Response({"profile": serialize_profile(user)})


class StatementEmailPreferencesAPIView(APIView):
    """Opt-in monthly investment statement email preferences (per project)."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from accounts.statement_preferences import build_statement_email_preferences

        return Response(build_statement_email_preferences(request.user.profile))

    def patch(self, request):
        from accounts.statement_preferences import update_statement_email_preferences

        data = request.data or {}
        enabled = bool(data.get("enabled"))
        include_main = bool(data.get("includeMainAccount"))
        raw_ids = data.get("selectedProjectIds")
        if raw_ids is None:
            raw_ids = data.get("projectIds") or []
        if not isinstance(raw_ids, (list, tuple)):
            return Response(
                {"detail": "selectedProjectIds must be a list of project ids."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        payload = update_statement_email_preferences(
            request.user.profile,
            enabled=enabled,
            project_ids=list(raw_ids),
            include_main_account=include_main,
        )
        return Response(payload)


def build_52wsc_member_payload(profile) -> dict:
    """Reuse the same calculations as savings_52_weeks.views.member_savings."""
    from savings_52_weeks.cycle_service import sync_member_cycles
    from savings_52_weeks.interest_utils import calculate_unfixed_interest_ytd
    from savings_52_weeks.models import Investment, SavingsTransaction

    Investment.check_all_investments_status(user_profile=profile)
    cycle_info = sync_member_cycles(profile)

    all_transactions = profile.savings_transactions.all().order_by(
        "transaction_date", "created_at"
    )

    total_deposits = Decimal("0.00")
    total_withdrawals = Decimal("0.00")
    total_gwc = Decimal("0.00")
    for transaction in all_transactions:
        if transaction.transaction_type == "deposit":
            total_deposits += transaction.amount
        elif transaction.transaction_type == "withdrawal":
            total_withdrawals += transaction.amount
        elif transaction.transaction_type == "gwc_contribution":
            total_gwc += transaction.amount

    net_deposits = total_deposits - total_withdrawals - total_gwc

    running_total = Decimal("0.00")
    txn_rows = []
    for transaction in all_transactions:
        if transaction.transaction_type == "deposit":
            running_total += transaction.amount
        elif transaction.transaction_type in ("withdrawal", "gwc_contribution"):
            running_total -= transaction.amount

        weeks_covered = "-"
        if (
            transaction.transaction_type == "deposit"
            and transaction.fully_covered_weeks
        ):
            weeks_covered = ", ".join(
                f"Week {week_data.get('week')}"
                for week_data in transaction.fully_covered_weeks
                if week_data.get("week") is not None
            ) or "-"

        signed = transaction.amount
        if transaction.transaction_type in ("withdrawal", "gwc_contribution"):
            signed = -abs(transaction.amount)

        balance_forward = None
        if transaction.transaction_type == "deposit":
            balance_forward = money(transaction.remaining_balance)

        txn_rows.append(
            {
                "id": f"tx-{transaction.pk}",
                "date": date_label(transaction.transaction_date),
                "type": transaction.get_transaction_type_display().title(),
                "typeKey": transaction.transaction_type,
                "amount": money(signed),
                "runningTotal": money(running_total),
                "weeksCovered": weeks_covered,
                "receipt": transaction.receipt_number or "—",
                "balanceForward": balance_forward,
            }
        )

    transactions = list(reversed(txn_rows[-10:]))

    investments_qs = profile.investments.all()
    fixed_investments = [inv for inv in investments_qs if inv.status == "fixed"]
    total_invested = sum(
        (inv.amount_invested for inv in fixed_investments), Decimal("0.00")
    )
    total_interest_expected = sum(
        (inv.total_interest_expected for inv in fixed_investments), Decimal("0.00")
    )
    uninvested_amount = (
        net_deposits - total_invested
        if net_deposits > total_invested
        else Decimal("0.00")
    )
    latest_investment = (
        investments_qs.filter(status="fixed").order_by("-start_date").first()
    )
    latest_maturity_date = (
        latest_investment.maturity_date if latest_investment else None
    )

    unfixed_interest_earned_ytd = calculate_unfixed_interest_ytd(profile)
    daily_unfixed_interest = (
        (uninvested_amount * Decimal("0.15") / Decimal("365")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )
        if uninvested_amount
        else Decimal("0.00")
    )

    investment_list = [
        {
            "id": f"inv-{inv.pk}",
            "startDate": date_label(inv.start_date),
            "amount": money(inv.amount_invested),
            "interestRate": f"{inv.interest_rate}%",
            "interestEarned": money(inv.interest_gained_so_far),
            "expectedInterest": money(inv.total_interest_expected),
            "maturityDate": date_label(inv.maturity_date),
            "status": inv.get_status_display().title()
            if hasattr(inv, "get_status_display")
            else str(inv.status).title(),
        }
        for inv in investments_qs.order_by("-start_date", "-pk")
    ]

    personal_week = int(cycle_info.get("personalWeek") or 1)
    return {
        "member": {
            "accountNumber": profile.account_number or "",
            "targetAmount": money(TARGET_52WSC),
            "currentYearDeposits": int(cycle_info.get("cycleDeposits") or 0),
            "progressPercentage": float(cycle_info.get("progressPercentage") or 0),
            "balanceBroughtForward": int(cycle_info.get("balanceBroughtForward") or 0),
            "weeksCompleted": int(cycle_info.get("weeksCompleted") or 0),
            "nextWeekToCover": int(cycle_info.get("nextWeekToCover") or 1),
            "totalWeeks": 52,
            "cycleComplete": bool(cycle_info.get("cycleComplete")),
            "cycleStartDate": cycle_info.get("cycleStartDate"),
            "cycleEndDate": cycle_info.get("cycleEndDate"),
            "cycleLabel": cycle_info.get("cycleLabel"),
            "maturedCycle": cycle_info.get("maturedCycle"),
            "fixedSavings": {
                "totalInvested": money(total_invested),
                "totalInterestExpected": money(total_interest_expected),
                "dailyUnfixedInterest": money2(daily_unfixed_interest),
                "unfixedInterestEarnedYtd": money(unfixed_interest_earned_ytd),
                "latestMaturityDate": date_label(latest_maturity_date)
                if latest_maturity_date
                else "-",
            },
            "weeklyTarget": {
                "currentWeek": personal_week,
                "requiredSavings": int(cycle_info.get("requiredSavings") or personal_week * 10000),
                "remainingWeeks": int(cycle_info.get("remainingWeeks") or max(52 - personal_week, 0)),
            },
        },
        "investments": investment_list,
        "transactions": transactions,
    }


class Savings52APIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        profile = request.user.profile
        if not profile.has_project(PROJECT_52WSC):
            return Response(
                {"detail": "You do not have access to the 52 Weeks Saving Challenge."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(build_52wsc_member_payload(profile))


class Savings52ContributeOptionsAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from savings_52_weeks.services import build_contribute_options

        profile = request.user.profile
        if not profile.has_project(PROJECT_52WSC):
            return Response(
                {"detail": "You do not have access to the 52 Weeks Saving Challenge."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(build_contribute_options(profile))


class Savings52ContributeFromMainAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from savings_52_weeks.services import contribute_from_main_account

        profile = request.user.profile
        if not profile.has_project(PROJECT_52WSC):
            return Response(
                {"detail": "You do not have access to the 52 Weeks Saving Challenge."},
                status=status.HTTP_403_FORBIDDEN,
            )
        data = request.data or {}
        notes = (data.get("notes") or "").strip()
        try:
            amount = Decimal(str(data.get("amount") or "0").replace(",", ""))
            result = contribute_from_main_account(
                profile,
                amount,
                notes=notes,
                created_by=request.user,
            )
        except (ValueError, ArithmeticError, DjangoValidationError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "ok": True,
                "message": (
                    f"UGX {result['amount']:,.0f} contributed to 52WSC from Main Account. "
                    f"Receipt {result['receipt']}."
                ),
                "contribution": {
                    "amount": money(result["amount"]),
                    "receipt": result["receipt"],
                    "cycleTotal": money(result["cycle_total"]),
                    "notes": result["notes"],
                },
                "contributeOptions": result["options"],
                "dashboard": build_52wsc_member_payload(profile),
            },
            status=status.HTTP_201_CREATED,
        )


class Savings52StartNewCycleAPIView(APIView):
    """Seed the next personal cycle with matured balance brought forward."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from savings_52_weeks.cycle_service import start_new_cycle_with_bf

        profile = request.user.profile
        if not profile.has_project(PROJECT_52WSC):
            return Response(
                {"detail": "You do not have access to the 52 Weeks Saving Challenge."},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            new_cycle = start_new_cycle_with_bf(profile, actor=request.user)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "detail": (
                    f"New cycle started with balance brought forward as opening balance "
                    f"(Cycle {new_cycle.cycle_number})."
                ),
                "dashboard": build_52wsc_member_payload(profile),
            },
            status=status.HTTP_201_CREATED,
        )


class Savings52TransferAllAPIView(APIView):
    """Transfer matured saved + interest + BF to Main Account."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from savings_52_weeks.cycle_service import transfer_all_to_main

        profile = request.user.profile
        if not profile.has_project(PROJECT_52WSC):
            return Response(
                {"detail": "You do not have access to the 52 Weeks Saving Challenge."},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            cycle = transfer_all_to_main(profile, actor=request.user)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "detail": (
                    "Matured 52WSC funds (saved + interest + BF) were credited to your "
                    "Main Account."
                ),
                "action": cycle.settlement_action,
                "dashboard": build_52wsc_member_payload(profile),
            },
            status=status.HTTP_201_CREATED,
        )


class Savings52TransferPotAPIView(APIView):
    """Transfer matured pot after BF was used to start a new cycle."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from savings_52_weeks.cycle_service import transfer_matured_pot_to_main

        profile = request.user.profile
        if not profile.has_project(PROJECT_52WSC):
            return Response(
                {"detail": "You do not have access to the 52 Weeks Saving Challenge."},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            cycle = transfer_matured_pot_to_main(profile, actor=request.user)
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        return Response(
            {
                "detail": (
                    "Matured 52WSC pot (saved + interest) was credited to your Main Account."
                ),
                "action": cycle.settlement_action,
                "dashboard": build_52wsc_member_payload(profile),
            },
            status=status.HTTP_201_CREATED,
        )


def build_cgf_member_payload(profile) -> dict:
    """Reuse the same calculations as goat_farming.views.cgf_dashboard."""
    from django.db.models import Sum

    from goat_farming.models import PackagePurchase, Payment, UserFarmAccount
    from goat_farming.services import (
        cycle_progress_pct,
        days_until_maturity,
        farm_maturity_flags,
        is_purchase_matured,
        maturity_datetime,
        matured_transfer_preview,
        member_cycle_progress,
    )

    user_farm_accounts = (
        UserFarmAccount.objects.filter(user=profile, is_active=True)
        .select_related("farm")
        .order_by("farm__name", "created_at")
    )
    package_purchases = (
        PackagePurchase.objects.filter(user=profile)
        .select_related("package", "farm")
        .order_by("-purchase_date")
    )

    total_invested = package_purchases.aggregate(total=Sum("total_amount"))["total"] or 0
    total_paid = package_purchases.aggregate(total=Sum("amount_paid"))["total"] or 0
    total_balance = total_invested - total_paid
    total_goats = user_farm_accounts.aggregate(total=Sum("current_goats"))["total"] or 0

    allocated_purchases = package_purchases.filter(status="allocated").select_related(
        "package"
    )
    package_based_total = sum(
        p.goats_allocated * getattr(p.package, "kids_per_goat", 2)
        for p in allocated_purchases
    )
    effective_kids_per_goat = (package_based_total / total_goats) if total_goats else 0

    now = timezone.now()
    progress_info = member_cycle_progress(profile)
    maturity_by_farm = farm_maturity_flags(profile)

    farm_accounts = []
    total_expected_kids = 0
    for account in user_farm_accounts:
        resolved_kids = (
            account.expected_kids
            if account.expected_kids is not None
            else int(account.current_goats * effective_kids_per_goat)
        )
        total_expected_kids += resolved_kids
        created_local = to_cooperative_datetime(account.created_at)
        farm_flags = maturity_by_farm.get(account.farm_id) or {}
        next_mat = farm_flags.get("next_maturity_at")
        cycle_start = farm_flags.get("cycle_start_at")
        farm_accounts.append(
            {
                "id": f"fa-{account.pk}",
                "farmId": account.farm_id,
                "farmName": account.farm.name,
                "farmLocation": account.farm.location or "",
                "currentGoats": int(account.current_goats or 0),
                "expectedKids": int(resolved_kids),
                "createdAt": created_local.date().isoformat(),
                "cycleStartAt": date_label(cycle_start) if cycle_start else "",
                "cycleStartAtIso": (
                    to_cooperative_datetime(cycle_start).date().isoformat()
                    if cycle_start
                    else ""
                ),
                "maturityDate": date_label(next_mat) if next_mat else "",
                "maturityDateIso": (
                    to_cooperative_datetime(next_mat).date().isoformat()
                    if next_mat
                    else ""
                ),
                "progressPct": int(farm_flags.get("progress_pct") or 0),
                "cycleDurationMonths": int(
                    farm_flags.get("cycle_duration_months") or 14
                ),
                "isCycleComplete": bool(farm_flags.get("is_cycle_complete")),
                "canTransfer": bool(farm_flags.get("can_transfer")),
                "transferAmount": money(farm_flags.get("transfer_amount") or 0),
                "maturedCycleCount": int(farm_flags.get("matured_count") or 0),
            }
        )

    purchases = []
    for purchase in package_purchases:
        status_label = purchase.get_status_display()
        if purchase.settled_at:
            status_label = "Transferred to Main Account"
        matures_at = maturity_datetime(purchase)
        eligible = purchase.status in ("paid", "allocated") and not purchase.settled_at
        matured = eligible and is_purchase_matured(purchase, now=now)
        days_left = days_until_maturity(purchase, now=now)
        purchases.append(
            {
                "id": purchase.pk,
                "farmName": purchase.farm.name if purchase.farm else "-",
                "packageName": purchase.package.name if purchase.package else "-",
                "totalAmount": money(purchase.total_amount),
                "amountPaid": money(purchase.amount_paid),
                "balanceDue": money(purchase.balance_due),
                "status": "settled" if purchase.settled_at else purchase.status,
                "statusLabel": status_label,
                "goatsAllocated": int(purchase.goats_allocated or 0),
                "goatCount": int(purchase.package.goat_count if purchase.package else 0),
                "kidsPerGoat": int(
                    getattr(purchase.package, "kids_per_goat", 2) if purchase.package else 2
                ),
                "cycleDurationMonths": int(
                    getattr(purchase.package, "cycle_duration_months", 14)
                    if purchase.package
                    else 14
                ),
                "purchaseDate": date_label(purchase.purchase_date),
                "maturityDate": date_label(matures_at) if eligible else "",
                "maturityDateIso": (
                    to_cooperative_datetime(matures_at).date().isoformat()
                    if eligible and matures_at
                    else ""
                ),
                "progressPct": (
                    cycle_progress_pct(purchase, now=now)
                    if eligible
                    else (100 if purchase.settled_at else 0)
                ),
                "isMatured": matured,
                "cycleStartsOnFullPayment": purchase.status in ("pending", "partial"),
                "daysUntilMaturity": days_left,
                "settledAt": date_label(purchase.settled_at) if purchase.settled_at else "",
            }
        )

    all_payments = (
        Payment.objects.filter(purchase__user=profile)
        .select_related("purchase", "purchase__package", "purchase__farm")
        .order_by("-payment_date", "-created_at")
    )
    payments = []
    for payment in all_payments:
        purchase = payment.purchase
        package_name = purchase.package.name if purchase and purchase.package else "-"
        farm_name = purchase.farm.name if purchase and purchase.farm else "-"
        payments.append(
            {
                "id": f"pay-{payment.pk}",
                "paymentDate": date_label(payment.payment_date),
                "receiptNumber": payment.receipt_number or "-",
                "amount": money(payment.amount),
                "paymentMethod": payment.payment_method or "Not specified",
                "packageName": package_name,
                "farmName": farm_name,
                "purchaseStatus": purchase.status if purchase else "",
                "notes": payment.notes or "",
                "processedBy": "System",
                "processedDate": date_label(payment.created_at),
                "entryType": "payment",
            }
        )

    # Audit trail rows for matured CGF transfers to Main Account.
    from goat_farming.models import CGFActionRequest

    for action in (
        CGFActionRequest.objects.filter(
            user_profile=profile,
            request_type="transfer_to_main",
            status="processed",
        )
        .select_related("farm", "main_account_transaction")
        .order_by("-processed_at", "-created_at")
    ):
        ref = ""
        if action.main_account_transaction_id:
            ref = action.main_account_transaction.reference
        payments.append(
            {
                "id": f"cgf-xfer-{action.pk}",
                "paymentDate": date_label(action.processed_at or action.created_at),
                "receiptNumber": ref or f"CGF-TRF-{action.pk}",
                "amount": money(action.amount or action.cash_value),
                "paymentMethod": "Main Account credit",
                "packageName": "Matured cycle settlement",
                "farmName": action.farm.name if action.farm_id else "All farms",
                "purchaseStatus": "allocated",
                "notes": action.notes or "Transferred matured CGF value to Main Account",
                "processedBy": "Member",
                "processedDate": date_label(action.processed_at or action.created_at),
                "entryType": "transfer_to_main",
            }
        )

    payments.sort(key=lambda row: row.get("paymentDate") or "", reverse=True)

    # Match goat_farming.views.transactions_page totals (sum of payments vs package totals)
    total_investments = all_payments.aggregate(total=Sum("amount"))["total"] or 0
    investment_count = all_payments.count()
    total_pending_amount = total_invested - total_investments

    transfer_preview = matured_transfer_preview(profile)

    # Upcoming next maturity among still-active cycles only.
    upcoming = None
    if progress_info.get("active_count"):
        upcoming = progress_info.get("next_maturity_at")

    return {
        "member": {
            "accountNumber": profile.account_number or "",
            "totalGoats": int(total_goats or 0),
            "totalInvested": money(total_invested),
            "totalPaid": money(total_paid),
            "totalBalance": money(total_balance),
            "totalExpectedKids": int(total_expected_kids),
            "nextMaturityDate": date_label(upcoming) if upcoming else None,
            "cycleProgressPct": int(progress_info.get("pct") or 0),
            "totalInvestments": money(total_investments),
            "investmentCount": int(investment_count),
            "totalPackageAmounts": money(total_invested),
            "totalPendingAmount": money(max(total_pending_amount, 0)),
            "canTransferMatured": bool(transfer_preview["can_transfer"]),
            "maturedTransferAmount": money(transfer_preview["available"]),
            "maturedCycleCount": int(transfer_preview["matured_count"]),
            "maturedGoats": int(transfer_preview["matured_goats"]),
            "maturedKids": int(transfer_preview["matured_kids"]),
        },
        "farmAccounts": farm_accounts,
        "purchases": purchases,
        "payments": payments,
    }


class CgfAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        profile = request.user.profile
        if not profile.has_project(PROJECT_CGF):
            return Response(
                {"detail": "You do not have access to Commercial Goat Farming."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(build_cgf_member_payload(profile))


class CgfPurchaseOptionsAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from goat_farming.services import build_purchase_options

        profile = request.user.profile
        if not profile.has_project(PROJECT_CGF):
            return Response(
                {"detail": "You do not have access to Commercial Goat Farming."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(build_purchase_options(profile))


class CgfPurchaseFromMainAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from goat_farming.services import purchase_package_from_main_account

        profile = request.user.profile
        if not profile.has_project(PROJECT_CGF):
            return Response(
                {"detail": "You do not have access to Commercial Goat Farming."},
                status=status.HTTP_403_FORBIDDEN,
            )
        data = request.data or {}
        notes = (data.get("notes") or "").strip()
        raw_amount = data.get("amount")
        try:
            result = purchase_package_from_main_account(
                profile,
                package_id=data.get("packageId") or data.get("package_id"),
                quantity=data.get("quantity") or 1,
                amount=raw_amount,
                notes=notes,
                created_by=request.user,
            )
        except (ValueError, ArithmeticError, DjangoValidationError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        package = result["package"]
        qty = int(result["quantity"])
        if result.get("is_partial"):
            message = (
                f"UGX {result['amount']:,.0f} posted toward {package.name} from Main Account. "
                f"Remaining UGX {result['remaining']:,.0f}. The cycle starts when this package "
                f"is fully paid. Receipt {result['receipt']}."
            )
        else:
            message = (
                f"UGX {result['amount']:,.0f} used to buy {qty} "
                f"{package.name} package{'s' if qty != 1 else ''} from Main Account. "
                f"Cycle started. Receipt {result['receipt']}."
            )
        return Response(
            {
                "ok": True,
                "message": message,
                "purchase": {
                    "amount": money(result["amount"]),
                    "quantity": qty,
                    "packageId": package.pk,
                    "packageName": package.name,
                    "goatCount": int(package.goat_count or 0) * qty,
                    "farmName": result["farm"].name,
                    "receipt": result["receipt"],
                    "notes": result["notes"],
                    "isPartial": bool(result.get("is_partial")),
                    "cycleStarted": bool(result.get("cycle_started")),
                    "remaining": money(result.get("remaining")),
                },
                "purchaseOptions": result["options"],
                "dashboard": build_cgf_member_payload(profile),
            },
            status=status.HTTP_201_CREATED,
        )


class CgfPayRemainingFromMainAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from goat_farming.services import pay_remaining_from_main_account

        profile = request.user.profile
        if not profile.has_project(PROJECT_CGF):
            return Response(
                {"detail": "You do not have access to Commercial Goat Farming."},
                status=status.HTTP_403_FORBIDDEN,
            )
        data = request.data or {}
        notes = (data.get("notes") or "").strip()
        try:
            amount = Decimal(str(data.get("amount") or "0").replace(",", ""))
            result = pay_remaining_from_main_account(
                profile,
                purchase_id=data.get("purchaseId") or data.get("purchase_id"),
                amount=amount,
                notes=notes,
                created_by=request.user,
            )
        except (ValueError, ArithmeticError, DjangoValidationError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        package = result["package"]
        package_name = package.name if package else "CGF package"
        if result.get("cycle_started"):
            message = (
                f"UGX {result['amount']:,.0f} completed {package_name} from Main Account. "
                f"Goats allocated and cycle started. Receipt {result['receipt']}."
            )
        else:
            message = (
                f"UGX {result['amount']:,.0f} posted toward {package_name} from Main Account. "
                f"Remaining UGX {result['remaining']:,.0f}. The cycle starts when this package "
                f"is fully paid. Receipt {result['receipt']}."
            )
        purchase = result["purchase"]
        return Response(
            {
                "ok": True,
                "message": message,
                "purchase": {
                    "amount": money(result["amount"]),
                    "quantity": 1,
                    "packageId": package.pk if package else None,
                    "packageName": package_name,
                    "purchaseId": purchase.pk,
                    "farmName": result["farm"].name if result.get("farm") else "",
                    "receipt": result["receipt"],
                    "notes": result["notes"],
                    "isPartial": bool(result.get("is_partial")),
                    "cycleStarted": bool(result.get("cycle_started")),
                    "remaining": money(result.get("remaining")),
                },
                "purchaseOptions": result["options"],
                "dashboard": build_cgf_member_payload(profile),
            },
            status=status.HTTP_201_CREATED,
        )


class CgfTransferToMainAPIView(APIView):
    """Credit Main Account with matured CGF cycle value and write audit trails."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from goat_farming.services import transfer_matured_cgf_to_main

        profile = request.user.profile
        if not profile.has_project(PROJECT_CGF):
            return Response(
                {"detail": "You do not have access to Commercial Goat Farming."},
                status=status.HTTP_403_FORBIDDEN,
            )
        farm_id = request.data.get("farmId")
        if farm_id in ("", None):
            farm_id = None
        else:
            try:
                farm_id = int(farm_id)
            except (TypeError, ValueError):
                return Response(
                    {"detail": "Invalid farm selection."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        try:
            action = transfer_matured_cgf_to_main(
                profile,
                actor=request.user,
                notes=(request.data.get("notes") or "").strip(),
                farm_id=farm_id,
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception:
            return Response(
                {
                    "detail": (
                        "Could not transfer matured CGF funds right now. Please try again shortly."
                    )
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(
            {
                "detail": (
                    "Matured CGF value was credited to your Main Account. "
                    "You can now request a withdrawal from Main Account."
                ),
                "amount": money(action.amount),
                "actionId": action.pk,
                "mainAccountReference": (
                    action.main_account_transaction.reference
                    if action.main_account_transaction_id
                    else ""
                ),
                "dashboard": build_cgf_member_payload(profile),
            },
            status=status.HTTP_201_CREATED,
        )


def build_gwc_member_payload(user) -> dict:
    """Reuse gwc.services calculations used by the Django GWC dashboard."""
    from gwc.models import GWCFixedDeposit
    from gwc.services import (
        deposit_to_display,
        portfolio_summary_for_user,
        recent_activities_for_user,
    )

    profile = user.profile
    deposits_qs = GWCFixedDeposit.objects.filter(user=user).order_by("-start_date", "-pk")
    deposit_rows = []
    for deposit in deposits_qs:
        row = deposit_to_display(deposit)
        ledger = row["interest_ledger"]
        deposit_rows.append(
            {
                "depositId": row["deposit_id"],
                "pk": row["pk"],
                "status": row["status"],
                "isUpcoming": bool(row["is_upcoming"]),
                "principalAmount": money(row["principal_amount"]),
                "interestRate": float(row["interest_rate"] or 0),
                "interestMethod": row["interest_method"] or "",
                "compoundingFrequency": row["compounding_frequency"] or "",
                "dailyInterest": money(row["daily_interest"]),
                "monthlyInterest": money(row["monthly_interest"]),
                "projectedMaturityAmount": money(row["projected_maturity_amount"]),
                "accruedInterest": money(row["accrued_interest"]),
                "completionPercent": int(row["completion_percent"] or 0),
                "elapsedDurationDisplay": row["elapsed_duration_display"],
                "remainingDurationDisplay": row["remaining_duration_display"],
                "transactionDate": gwc_date_label(row["transaction_date"]),
                "startDate": gwc_date_label(row["start_date"]),
                "maturityDate": gwc_date_label(row["maturity_date"]),
                "tenureDisplay": row["tenure_display"],
                "payoutStructureDisplay": row["payout_structure_display"] or "At maturity",
                "interestAtMaturityAfterTax": money(row["interest_at_maturity_after_tax"]),
                "redeemableMonthlyInterest": bool(row["redeemable_monthly_interest"]),
                "interestLedger": {
                    "enabled": bool(ledger.get("enabled")),
                    "totalEarned": money(ledger.get("total_earned")),
                    "totalRedeemed": money(ledger.get("total_redeemed")),
                    "redeemable": money(ledger.get("redeemable")),
                    "canRedeem": bool(ledger.get("can_redeem")),
                    "months": [
                        {
                            "periodKey": m["periodKey"],
                            "periodLabel": m["periodLabel"],
                            "earned": money(m["earned"]),
                            "transferred": money(m["transferred"]),
                            "carry": money(m["carry"]),
                        }
                        for m in ledger.get("months") or []
                    ],
                    "redemptions": [
                        {
                            "id": r["id"],
                            "amount": money(r["amount"]),
                            "redeemedAt": gwc_date_label(r["redeemed_at"]),
                            "notes": r.get("notes") or "",
                            "reference": r.get("reference") or "",
                        }
                        for r in ledger.get("redemptions") or []
                    ],
                },
            }
        )

    portfolio = portfolio_summary_for_user(user)
    activities = []
    for index, activity in enumerate(recent_activities_for_user(user, limit=25)):
        activities.append(
            {
                "id": f"gwc-act-{index}-{activity.get('deposit_id') or 'x'}",
                "description": activity.get("description") or "",
                "timestamp": activity.get("timestamp") or "",
                "depositId": activity.get("deposit_id") or "",
                "type": activity.get("type") or "info",
                "amount": money(activity.get("amount"))
                if activity.get("amount") is not None
                else None,
            }
        )

    matured_count = sum(1 for d in deposit_rows if d["status"] == "Matured")
    total_redeemable = portfolio.get("total_redeemable_interest") or 0
    return {
        "account": {
            "accountNumber": profile.account_number or "",
        },
        "portfolio": {
            "totalPrincipal": money(portfolio.get("total_principal")),
            "totalAccruedInterest": money(portfolio.get("total_accrued_interest")),
            "totalMaturityValue": money(portfolio.get("total_maturity_value")),
            "totalRedeemableInterest": money(portfolio.get("total_redeemable_interest")),
            "totalInterestRedeemed": money(portfolio.get("total_interest_redeemed")),
        },
        "deposits": deposit_rows,
        "activities": activities,
        "meta": {
            "canTransferToMain": matured_count > 0,
            "maturedCount": matured_count,
            "canRedeemInterest": float(total_redeemable or 0) > 0,
            "totalRedeemableInterest": money(total_redeemable),
        },
    }


class GwcAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        profile = request.user.profile
        if not profile.has_project(PROJECT_GWC):
            return Response(
                {"detail": "You do not have access to Generational Wealth Creation."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(build_gwc_member_payload(request.user))


class RssAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from retirement_savings.services import build_member_payload

        profile = request.user.profile
        if not profile.has_project(PROJECT_RSS):
            return Response(
                {"detail": "You do not have access to the Retirement Savings Scheme."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(build_member_payload(request.user))


class RssContributeOptionsAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from retirement_savings.services import build_contribute_options

        profile = request.user.profile
        if not profile.has_project(PROJECT_RSS):
            return Response(
                {"detail": "You do not have access to the Retirement Savings Scheme."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(build_contribute_options(profile))


class RssContributeFromMainAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from retirement_savings.services import contribute_from_main_account

        profile = request.user.profile
        if not profile.has_project(PROJECT_RSS):
            return Response(
                {"detail": "You do not have access to the Retirement Savings Scheme."},
                status=status.HTTP_403_FORBIDDEN,
            )
        data = request.data or {}
        notes = (data.get("notes") or "").strip()
        raw_pledge = data.get("monthlyPledge", data.get("monthly_pledge", None))
        monthly_pledge = None
        if raw_pledge is not None and str(raw_pledge).strip() != "":
            try:
                monthly_pledge = Decimal(str(raw_pledge).replace(",", ""))
            except Exception:
                return Response(
                    {"detail": "Enter a valid monthly pledge amount."},
                    status=status.HTTP_400_BAD_REQUEST,
                )
        try:
            amount = Decimal(str(data.get("amount") or "0").replace(",", ""))
            result = contribute_from_main_account(
                profile,
                amount,
                notes=notes,
                monthly_pledge=monthly_pledge,
                created_by=request.user,
            )
        except (ValueError, ArithmeticError, DjangoValidationError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "ok": True,
                "message": (
                    f"UGX {result['amount']:,.0f} contributed to Retirement Savings "
                    f"from Main Account. Receipt {result['receipt']}."
                ),
                "contribution": {
                    "amount": money(result["amount"]),
                    "receipt": result["receipt"],
                    "notes": result["notes"],
                },
                "contributeOptions": result["options"],
                "dashboard": result["dashboard"],
            },
            status=status.HTTP_201_CREATED,
        )


class GwcContributeOptionsAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from gwc.services import build_contribute_options

        profile = request.user.profile
        if not profile.has_project(PROJECT_GWC):
            return Response(
                {"detail": "You do not have access to Generational Wealth Creation."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(build_contribute_options(profile))


class GwcContributeFromMainAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from gwc.services import contribute_from_main_account

        profile = request.user.profile
        if not profile.has_project(PROJECT_GWC):
            return Response(
                {"detail": "You do not have access to Generational Wealth Creation."},
                status=status.HTTP_403_FORBIDDEN,
            )
        data = request.data or {}
        notes = (data.get("notes") or "").strip()
        try:
            amount = Decimal(str(data.get("amount") or "0").replace(",", ""))
            result = contribute_from_main_account(
                profile,
                amount,
                notes=notes,
                created_by=request.user,
            )
        except (ValueError, ArithmeticError, DjangoValidationError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        maturity = result["maturity_date"]
        maturity_label = maturity.isoformat() if hasattr(maturity, "isoformat") else str(maturity)
        return Response(
            {
                "ok": True,
                "message": (
                    f"UGX {result['amount']:,.0f} deposited into GWC from Main Account. "
                    f"Deposit {result['deposit_id']} · Receipt {result['receipt']}."
                ),
                "contribution": {
                    "amount": money(result["amount"]),
                    "receipt": result["receipt"],
                    "depositId": result["deposit_id"],
                    "maturityDate": maturity_label,
                    "monthlyInterestRedeemable": bool(
                        result.get("monthly_interest_redeemable")
                    ),
                    "notes": result["notes"],
                },
                "contributeOptions": result["options"],
                "dashboard": build_gwc_member_payload(request.user),
            },
            status=status.HTTP_201_CREATED,
        )


class GwcRedeemInterestAPIView(APIView):
    """Transfer redeemable monthly GWC interest to Main Account."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from decimal import Decimal, InvalidOperation

        from gwc.models import GWCFixedDeposit
        from gwc.services import transfer_redeemable_interest_to_main

        profile = request.user.profile
        if not profile.has_project(PROJECT_GWC):
            return Response(
                {"detail": "You do not have access to Generational Wealth Creation."},
                status=status.HTTP_403_FORBIDDEN,
            )

        deposit_id = (
            request.data.get("depositId")
            or request.data.get("deposit_id")
            or ""
        )
        deposit_id = str(deposit_id).strip()
        if not deposit_id:
            return Response(
                {"detail": "depositId is required."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        deposit = (
            GWCFixedDeposit.objects.filter(user=request.user, deposit_id=deposit_id)
            .first()
        )
        if not deposit:
            return Response(
                {"detail": "Deposit not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        raw_amount = request.data.get("amount", None)
        amount = None
        if raw_amount is not None and str(raw_amount).strip() != "":
            try:
                amount = Decimal(str(raw_amount))
            except (InvalidOperation, ValueError, TypeError):
                return Response(
                    {"detail": "Invalid amount."},
                    status=status.HTTP_400_BAD_REQUEST,
                )

        notes = (request.data.get("notes") or "").strip()
        try:
            redemption = transfer_redeemable_interest_to_main(
                deposit,
                amount=amount,
                actor=request.user,
                notes=notes,
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "detail": (
                    f"UGX {redemption.amount:,.0f} interest was credited to your Main Account."
                ),
                "redemption": {
                    "id": redemption.pk,
                    "amount": money(redemption.amount),
                    "depositId": deposit.deposit_id,
                    "reference": (
                        redemption.main_account_transaction.reference
                        if redemption.main_account_transaction_id
                        else ""
                    ),
                },
                "dashboard": build_gwc_member_payload(request.user),
            },
            status=status.HTTP_200_OK,
        )


def _serialize_rep_list_project(project, *, user, pending_join_ids, interested_ids) -> dict:
    has_access = project.allowed_members.filter(pk=user.pk).exists()
    status_value = project.status
    if status_value == "running":
        if has_access:
            membership_state = "joined"
        elif project.pk in pending_join_ids:
            membership_state = "pending"
        else:
            membership_state = "available"
    elif status_value == "upcoming":
        membership_state = (
            "interested" if project.pk in interested_ids else "interest-available"
        )
    else:
        membership_state = "joined" if has_access else "available"

    payload = {
        "id": project.pk,
        "name": project.name,
        "location": project.location or "",
        "description": project.description or "",
        "status": status_value,
        "startDate": gwc_date_label(project.start_date),
        "endDate": gwc_date_label(project.end_date),
        "minimumInvestment": project.minimum_investment or "",
        "membersCount": int(getattr(project, "members_count", 0) or 0),
        "userHasAccess": has_access,
        "membershipState": membership_state,
        "showInSidebar": bool(project.show_in_sidebar),
    }
    if not has_access and status_value != "upcoming":
        # Match Django: hide restricted details from non-members.
        payload["description"] = ""
        payload["minimumInvestment"] = ""
        payload["membersCount"] = 0
    return payload


def build_rep_list_payload(user) -> dict:
    """Mirror realestate_projects.views.real_estate_projects_dashboard."""
    from django.db.models import Count

    from realestate_projects.models import (
        RealEstateProject,
        RealEstateProjectInterest,
        RealEstateProjectJoinRequest,
    )

    profile = user.profile
    running_projects = list(
        RealEstateProject.objects.filter(status=RealEstateProject.STATUS_RUNNING)
        .annotate(members_count=Count("allowed_members", distinct=True))
        .distinct()
    )
    closed_projects = list(
        RealEstateProject.objects.filter(status=RealEstateProject.STATUS_CLOSED)
        .annotate(members_count=Count("allowed_members", distinct=True))
        .distinct()
    )
    upcoming_projects = list(
        RealEstateProject.objects.filter(status=RealEstateProject.STATUS_UPCOMING).distinct()
    )

    pending_join_ids = set(
        RealEstateProjectJoinRequest.objects.filter(
            user=user,
            status=RealEstateProjectJoinRequest.STATUS_PENDING,
        ).values_list("project_id", flat=True)
    )
    interested_ids = set(
        RealEstateProjectInterest.objects.filter(user=user).values_list(
            "project_id", flat=True
        )
    )

    running = [
        _serialize_rep_list_project(
            project, user=user, pending_join_ids=pending_join_ids, interested_ids=interested_ids
        )
        for project in running_projects
    ]
    closed = [
        _serialize_rep_list_project(
            project, user=user, pending_join_ids=pending_join_ids, interested_ids=interested_ids
        )
        for project in closed_projects
    ]
    upcoming = [
        _serialize_rep_list_project(
            project, user=user, pending_join_ids=pending_join_ids, interested_ids=interested_ids
        )
        for project in upcoming_projects
    ]
    sidebar = [
        {"id": p["id"], "name": p["name"], "location": p["location"]}
        for p in running
        if p.get("showInSidebar")
    ]

    return {
        "member": {
            "accountNumber": profile.account_number or "",
            "firstName": user.first_name or user.username,
        },
        "runningProjects": running,
        "closedProjects": closed,
        "upcomingProjects": upcoming,
        "sidebarProjects": sidebar,
    }


def build_rep_detail_payload(user, project) -> dict:
    """Mirror realestate_projects.views.project_detail."""
    from django.db.models import Sum

    from realestate_projects.models import RealEstateProjectActionRequest, RealEstateProjectTransaction
    from realestate_projects.services import pending_refund_total, refundable_amount

    profile = user.profile
    user_has_access = project.allowed_members.filter(pk=user.pk).exists()
    transactions = RealEstateProjectTransaction.objects.filter(project=project)

    completed_user_ids = set(
        transactions.filter(
            payment_status=RealEstateProjectTransaction.PAYMENT_STATUS_FULL,
        )
        .values_list("user_id", flat=True)
        .distinct()
    )
    all_transaction_user_ids = set(transactions.values_list("user_id", flat=True).distinct())
    partial_user_ids = all_transaction_user_ids - completed_user_ids

    completed_payments_total = (
        transactions.filter(
            payment_status=RealEstateProjectTransaction.PAYMENT_STATUS_FULL,
        ).aggregate(total=Sum("amount"))["total"]
        or 0
    )
    partial_payments_total = (
        transactions.filter(
            payment_status=RealEstateProjectTransaction.PAYMENT_STATUS_PARTIAL,
        ).aggregate(total=Sum("amount"))["total"]
        or 0
    )

    user_transactions = RealEstateProjectTransaction.objects.filter(
        project=project,
        user=user,
    ).order_by("-created_at")

    user_total_paid = Decimal("0")
    for txn in user_transactions:
        if txn.type in (
            RealEstateProjectTransaction.TYPE_PAYMENT,
            RealEstateProjectTransaction.TYPE_ADJUSTMENT,
        ):
            user_total_paid += txn.amount
        elif txn.type == RealEstateProjectTransaction.TYPE_REFUND:
            user_total_paid -= txn.amount

    latest_user_txn = user_transactions.first()
    user_pending_balance = (
        latest_user_txn.balance_after
        if latest_user_txn and latest_user_txn.balance_after is not None
        else None
    )
    user_payment_completed = user_transactions.filter(
        payment_status=RealEstateProjectTransaction.PAYMENT_STATUS_FULL
    ).exists()

    # Refund metadata must never block payment/transaction payload.
    user_refundable_amount = Decimal("0")
    user_pending_refund_total = Decimal("0")
    latest_refund_request = None
    if user_has_access:
        try:
            user_refundable_amount = refundable_amount(user, project)
            user_pending_refund_total = pending_refund_total(user, project)
            latest_refund_request = (
                RealEstateProjectActionRequest.objects.defer(
                    "main_account_transaction",
                    "realestate_transaction",
                    "processed_by",
                )
                .filter(
                    project=project,
                    user=user,
                    action_type=RealEstateProjectActionRequest.ACTION_REFUND,
                )
                .order_by("-created_at")
                .first()
            )
        except Exception:
            # Fall back to paid total so members still see position + refund option.
            user_refundable_amount = user_total_paid if user_total_paid > 0 else Decimal("0")
            user_pending_refund_total = Decimal("0")
            latest_refund_request = None

    if user_payment_completed:
        member_project_status = "title_processing"
        member_project_status_label = "Title processing"
    elif latest_refund_request and latest_refund_request.status == RealEstateProjectActionRequest.STATUS_PROCESSED:
        member_project_status = "refund_credited"
        member_project_status_label = "Refund credited"
    elif latest_refund_request and latest_refund_request.status in {
        RealEstateProjectActionRequest.STATUS_PENDING,
        RealEstateProjectActionRequest.STATUS_APPROVED,
    }:
        member_project_status = "refund_requested"
        member_project_status_label = (
            "Refund approved — awaiting Main Account credit"
            if latest_refund_request.status == RealEstateProjectActionRequest.STATUS_APPROVED
            else "Refund held — awaiting approval"
        )
    elif user_total_paid > 0:
        member_project_status = "partial_payment"
        member_project_status_label = "Partial payment"
    else:
        member_project_status = "no_payments"
        member_project_status_label = "No payments yet"

    vendor = project.vendor_total_amount
    ops = project.operational_costs
    total_budget = None
    if vendor is not None or ops is not None:
        total_budget = (vendor or Decimal("0")) + (ops or Decimal("0"))

    project_payload = {
        "id": project.pk,
        "name": project.name,
        "location": project.location or "",
        "status": project.status,
        "startDate": gwc_date_label(project.start_date),
        "endDate": gwc_date_label(project.end_date),
        "userHasAccess": user_has_access,
        "landSize": float(project.land_size) if project.land_size is not None else None,
        "landSizeUnit": project.land_size_unit or "",
        "vendorTotalAmount": money(vendor) if vendor is not None else None,
        "operationalCosts": money(ops) if ops is not None else None,
        "totalBudget": money(total_budget) if total_budget is not None else None,
        "completedMembersCount": len(completed_user_ids) if user_has_access else 0,
        "completedPaymentsTotal": money(completed_payments_total) if user_has_access else 0,
        "incompleteMembersCount": len(partial_user_ids) if user_has_access else 0,
        "partialPaymentsTotal": money(partial_payments_total) if user_has_access else 0,
    }

    txn_rows = []
    for txn in user_transactions:
        txn_date = txn.transaction_date or (
            to_cooperative_datetime(txn.created_at).date() if txn.created_at else None
        )
        txn_rows.append(
            {
                "id": txn.pk,
                "date": gwc_date_label(txn_date),
                "amount": money(txn.amount),
                "acquisitionQuantity": float(txn.acquisition_quantity)
                if txn.acquisition_quantity is not None
                else None,
                "acquisitionUnit": txn.acquisition_unit or "",
                "balanceAfter": money(txn.balance_after)
                if txn.balance_after is not None
                else None,
                "paymentStatus": txn.payment_status,
                "type": txn.type,
            }
        )

    return {
        "member": {
            "accountNumber": profile.account_number or "",
            "firstName": user.first_name or user.username,
        },
        "project": project_payload,
        "user": {
            "totalPaid": money(user_total_paid),
            "pendingBalance": money(user_pending_balance)
            if user_pending_balance is not None
            else None,
            "paymentCompleted": bool(user_payment_completed),
            "refundableAmount": money(user_refundable_amount),
            "pendingRefundTotal": money(user_pending_refund_total),
            "projectStatus": member_project_status,
            "projectStatusLabel": member_project_status_label,
            "latestRefundStatus": latest_refund_request.status if latest_refund_request else "",
            "latestRefundStatusDisplay": latest_refund_request.get_status_display()
            if latest_refund_request
            else "",
        },
        "transactions": txn_rows,
    }


class RepListAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        profile = request.user.profile
        if not profile.has_project(PROJECT_REP):
            return Response(
                {"detail": "You do not have access to Real Estate Projects."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(build_rep_list_payload(request.user))


class RepContributeOptionsAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from realestate_projects.services import build_contribute_options

        profile = request.user.profile
        if not profile.has_project(PROJECT_REP):
            return Response(
                {"detail": "You do not have access to Real Estate Projects."},
                status=status.HTTP_403_FORBIDDEN,
            )
        return Response(build_contribute_options(profile))


class RepContributeFromMainAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from realestate_projects.services import contribute_from_main_account

        profile = request.user.profile
        if not profile.has_project(PROJECT_REP):
            return Response(
                {"detail": "You do not have access to Real Estate Projects."},
                status=status.HTTP_403_FORBIDDEN,
            )
        data = request.data or {}
        notes = (data.get("notes") or "").strip()
        try:
            amount = Decimal(str(data.get("amount") or "0").replace(",", ""))
            result = contribute_from_main_account(
                profile,
                project_id=data.get("projectId") or data.get("project_id"),
                amount=amount,
                notes=notes,
                created_by=request.user,
            )
        except (ValueError, ArithmeticError, DjangoValidationError) as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        project = result["project"]
        if result.get("fully_paid"):
            message = (
                f"UGX {result['amount']:,.0f} completed payment for {project.name} from Main Account. "
                f"Receipt {result['receipt']}."
            )
        else:
            message = (
                f"UGX {result['amount']:,.0f} moved from Main Account into {project.name}. "
                f"Receipt {result['receipt']}."
            )
        return Response(
            {
                "ok": True,
                "message": message,
                "contribution": {
                    "amount": money(result["amount"]),
                    "receipt": result["receipt"],
                    "projectId": project.pk,
                    "projectName": project.name,
                    "alreadyPaid": money(result["already_paid"]),
                    "remaining": money(result["remaining"])
                    if result.get("remaining") is not None
                    else None,
                    "fullyPaid": bool(result.get("fully_paid")),
                    "notes": result["notes"],
                },
                "contributeOptions": result["options"],
                "dashboard": build_rep_detail_payload(request.user, project),
            },
            status=status.HTTP_201_CREATED,
        )


class RepDetailAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def get(self, request, project_id):
        from realestate_projects.models import RealEstateProject

        profile = request.user.profile
        if not profile.has_project(PROJECT_REP):
            return Response(
                {"detail": "You do not have access to Real Estate Projects."},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            project = RealEstateProject.objects.get(pk=project_id)
        except (RealEstateProject.DoesNotExist, ValueError, TypeError):
            return Response({"detail": "Project not found."}, status=status.HTTP_404_NOT_FOUND)
        try:
            return Response(build_rep_detail_payload(request.user, project))
        except Exception:
            return Response(
                {
                    "detail": "Could not load this Real Estate project right now. Please try again shortly.",
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )


class RepRefundRequestAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, project_id):
        from realestate_projects.models import RealEstateProject
        from realestate_projects.services import create_refund_request

        profile = request.user.profile
        if not profile.has_project(PROJECT_REP):
            return Response(
                {"detail": "You do not have access to Real Estate Projects."},
                status=status.HTTP_403_FORBIDDEN,
            )
        try:
            project = RealEstateProject.objects.get(pk=project_id)
        except (RealEstateProject.DoesNotExist, ValueError, TypeError):
            return Response({"detail": "Project not found."}, status=status.HTTP_404_NOT_FOUND)

        try:
            refund_request = create_refund_request(
                request.user,
                project,
                amount=request.data.get("amount"),
                reason=(request.data.get("reason") or "").strip(),
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)
        except Exception:
            return Response(
                {
                    "detail": "Could not submit the refund request right now. Please try again shortly.",
                },
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        return Response(
            {
                "detail": (
                    "Refund request submitted. A staff member will get in touch with you "
                    "to confirm this request before it is processed."
                ),
                "request": {
                    "id": refund_request.pk,
                    "amount": money(refund_request.amount),
                    "status": refund_request.status,
                    "statusDisplay": refund_request.get_status_display(),
                },
            },
            status=status.HTTP_201_CREATED,
        )


class ProjectAccessRequestAPIView(APIView):
    """Dashboard 'Request access' for verified members (Django landing POST)."""

    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from accounts.project_access import (
            build_submission_messages,
            submit_project_access_requests,
        )

        profile = request.user.profile
        if not profile.is_verified:
            return Response(
                {
                    "detail": (
                        "Complete account verification before requesting project access."
                    )
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        data = request.data or {}
        project_ids = data.get("projectIds") or data.get("project_ids") or []
        member_notes = data.get("memberNotes") or data.get("member_notes") or ""
        if not isinstance(project_ids, (list, tuple)):
            project_ids = [project_ids]
        if not project_ids:
            return Response(
                {"detail": "Select a project to request access."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        result = submit_project_access_requests(profile, list(project_ids), member_notes)
        messages_out = [
            {"level": level, "text": text}
            for level, text in build_submission_messages(result)
        ]
        return Response(
            {
                "ok": bool(result.get("created")),
                "messages": messages_out,
                "createdCount": len(result.get("created") or []),
            },
            status=status.HTTP_200_OK,
        )


class VerificationPendingAPIView(APIView):
    """Match Django VerificationPendingView for unverified React members."""

    permission_classes = [permissions.IsAuthenticated]

    def _payload(self, request):
        from accounts.project_access import (
            get_member_project_access_requests,
            get_requestable_projects,
        )

        profile = request.user.profile
        is_verified = bool(profile.is_verified)
        return {
            "isVerified": is_verified,
            "user": {
                "username": request.user.username,
                "firstName": request.user.first_name or "",
                "lastName": request.user.last_name or "",
                "email": request.user.email or "",
                "fullName": profile.display_name,
                "accountNumber": profile.account_number or "Not assigned yet",
                "isVerified": is_verified,
            },
            "requestableProjects": [
                {"id": project.pk, "name": project.name}
                for project in get_requestable_projects(profile)
            ],
            "projectAccessRequests": [
                {
                    "id": f"par-{req.pk}",
                    "project": req.project.name,
                    "status": req.status,
                    "statusDisplay": req.get_status_display(),
                    "createdAt": date_display(req.created_at),
                    "adminNotes": req.admin_notes or "",
                }
                for req in get_member_project_access_requests(profile)[:30]
            ],
            "supportWhatsappUrl": "https://wa.me/256755142271",
            "supportPhone": "+256755142271",
        }

    def get(self, request):
        return Response(self._payload(request))

    def post(self, request):
        from accounts.project_access import (
            build_submission_messages,
            submit_project_access_requests,
        )

        profile = request.user.profile
        if profile.is_verified:
            return Response(
                {"detail": "Your account is already verified.", "isVerified": True},
                status=status.HTTP_400_BAD_REQUEST,
            )

        data = request.data or {}
        project_ids = data.get("projectIds") or data.get("project_ids") or []
        member_notes = data.get("memberNotes") or data.get("member_notes") or ""
        if not isinstance(project_ids, (list, tuple)):
            project_ids = [project_ids]

        if not project_ids:
            return Response(
                {"detail": "Select at least one MCS group you belong to."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        result = submit_project_access_requests(profile, list(project_ids), member_notes)
        messages_out = [
            {"level": level, "text": text}
            for level, text in build_submission_messages(result)
        ]
        payload = self._payload(request)
        payload["messages"] = messages_out
        payload["ok"] = bool(result.get("created"))
        return Response(payload, status=status.HTTP_200_OK)


class MainAccountWithdrawAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def _payout_options(self, profile):
        from main_account import services as ledger
        from main_account.models import MainAccountWithdrawal

        mobile = str(profile.whatsapp_number or "").strip()
        bank_name = (profile.bank_name or "").strip()
        bank_account = (profile.bank_account_number or "").strip()
        bank_holder = (profile.bank_account_name or "").strip()
        bank_ready = bool(bank_name and bank_account and bank_holder)
        return {
            "available": money(ledger.available_balance(profile)),
            "pendingWithdrawal": money(ledger.pending_withdrawal_total(profile)),
            "mobileMoney": {
                "method": MainAccountWithdrawal.PAYOUT_MOBILE_MONEY,
                "available": bool(mobile),
                "number": mobile,
                "label": f"Mobile money · {mobile}" if mobile else "Mobile money number not set",
            },
            "bank": {
                "method": MainAccountWithdrawal.PAYOUT_BANK,
                "available": bank_ready,
                "bankName": bank_name,
                "accountNumber": bank_account,
                "accountName": bank_holder,
                "label": (
                    f"{bank_name} · {bank_account} · {bank_holder}"
                    if bank_ready
                    else "Bank account details incomplete"
                ),
            },
        }

    def get(self, request):
        return Response(self._payout_options(request.user.profile))

    def post(self, request):
        from main_account import services as ledger
        from main_account.models import MainAccountWithdrawal

        profile = request.user.profile
        data = request.data or {}
        raw_amount = data.get("amount")
        payout_method = (data.get("payoutMethod") or data.get("payout_method") or "").strip()
        reason = (data.get("reason") or "").strip()

        try:
            amount = Decimal(str(raw_amount).replace(",", "").strip())
        except Exception:
            return Response({"amount": "Enter a valid withdrawal amount."}, status=status.HTTP_400_BAD_REQUEST)

        if payout_method not in {
            MainAccountWithdrawal.PAYOUT_MOBILE_MONEY,
            MainAccountWithdrawal.PAYOUT_BANK,
        }:
            return Response(
                {"payoutMethod": "Choose mobile money or bank account."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            withdrawal = ledger.create_withdrawal(
                profile,
                amount,
                reason=reason,
                payout_method=payout_method,
            )
        except ValueError as exc:
            return Response({"detail": str(exc)}, status=status.HTTP_400_BAD_REQUEST)

        return Response(
            {
                "ok": True,
                "message": "Withdrawal request submitted. It will be reviewed shortly.",
                "withdrawal": {
                    "id": withdrawal.pk,
                    "amount": money(withdrawal.amount),
                    "payoutMethod": withdrawal.payout_method,
                    "payoutDestination": withdrawal.payout_destination,
                    "status": withdrawal.status,
                    "reason": withdrawal.reason or "",
                },
                "mainAccount": {
                    "available": money(ledger.available_balance(profile)),
                    "posted": money(ledger.posted_balance(profile)),
                    "pendingWithdrawal": money(ledger.pending_withdrawal_total(profile)),
                },
            },
            status=status.HTTP_201_CREATED,
        )


class HelpVideosAPIView(APIView):
    permission_classes = [permissions.AllowAny]

    def get(self, request):
        videos = [
            {
                "id": f"hv-{video.pk}",
                "title": video.title,
                "description": video.description,
                "category": video.category,
                "categoryLabel": video.get_category_display(),
                "youtubeId": video.youtube_video_id,
                "embedUrl": video.embed_url,
                "thumbnailUrl": video.thumbnail_url,
            }
            for video in HelpVideo.objects.filter(is_published=True).order_by(
                "category", "sort_order", "-created_at"
            )
        ]
        categories = [{"id": "all", "label": "All"}] + [
            {"id": value, "label": label}
            for value, label in HelpVideo.Category.choices
        ]
        return Response({"categories": categories, "videos": videos})


class MemberNotificationsAPIView(APIView):
    """Member inbox for staff announcements (and future system notices)."""

    permission_classes = [permissions.IsAuthenticated]

    def get(self, request):
        from accounts.announcement_services import list_notifications_for_user

        try:
            limit = int(request.query_params.get("limit", 50))
        except (TypeError, ValueError):
            limit = 50
        return Response(list_notifications_for_user(request.user, limit=limit))


class MemberNotificationReadAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, notification_id: int):
        from accounts.announcement_services import (
            list_notifications_for_user,
            mark_notification_read,
        )

        notif = mark_notification_read(request.user, notification_id)
        if not notif:
            return Response(
                {"detail": "Notification not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        try:
            limit = int(request.data.get("limit") or request.query_params.get("limit", 200))
        except (TypeError, ValueError):
            limit = 200
        payload = list_notifications_for_user(request.user, limit=limit)
        payload["detail"] = "Marked as read."
        return Response(payload)


class MemberNotificationsReadAllAPIView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        from accounts.announcement_services import (
            list_notifications_for_user,
            mark_all_notifications_read,
        )

        updated = mark_all_notifications_read(request.user)
        try:
            limit = int(request.data.get("limit") or request.query_params.get("limit", 200))
        except (TypeError, ValueError):
            limit = 200
        payload = list_notifications_for_user(request.user, limit=limit)
        payload["detail"] = f"Marked {updated} notification(s) as read."
        return Response(payload)
