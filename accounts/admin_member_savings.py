"""Read-only GWC and 52WSC member summaries for Django admin."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

from django.db.models import Sum
from django.utils import timezone


def money_label(value) -> str:
    return f"UGX {Decimal(value or 0):,.0f}"


def build_member_savings_overview(profile):
    """Build the GWC and 52WSC overview without changing member records."""
    from gwc.models import GWCFixedDeposit
    from gwc.services import deposit_to_display, portfolio_summary_for_user
    from savings_52_weeks.cycle_service import (
        latest_balance_forward,
        weeks_completed_for_cycle,
    )
    from savings_52_weeks.interest_utils import (
        calculate_unfixed_interest_ytd,
        get_unfixed_balance_as_of,
    )
    from savings_52_weeks.models import Investment, SavingsCycle, SavingsTransaction

    today = timezone.localdate()

    gwc_deposits = []
    for deposit in GWCFixedDeposit.objects.filter(user=profile.user).order_by(
        "-start_date", "-pk"
    ):
        display = deposit_to_display(deposit, as_of=today)
        ledger = display["interest_ledger"]
        ledger["months"] = [
            {
                **month,
                "earned_label": money_label(month["earned"]),
                "transferred_label": money_label(month["transferred"]),
                "carry_label": money_label(month["carry"]),
            }
            for month in ledger["months"]
        ]
        gwc_deposits.append(
            {
                "deposit": deposit,
                "display": display,
                "ledger": ledger,
                "principal_label": money_label(deposit.principal_amount),
                "accrued_label": money_label(display["accrued_interest"]),
                "maturity_interest_label": money_label(display["net_interest"]),
                "maturity_value_label": money_label(display["projected_maturity_amount"]),
                "redeemable_label": money_label(ledger["redeemable"]),
                "redeemed_label": money_label(ledger["total_redeemed"]),
                "earned_label": money_label(ledger["total_earned"]),
            }
        )

    gwc_summary = portfolio_summary_for_user(profile.user, as_of=today)
    gwc_totals = {
        key: money_label(value) for key, value in gwc_summary.items()
    }

    cycles = []
    for cycle in (
        SavingsCycle.objects.filter(user_profile=profile)
        .prefetch_related("transactions")
        .order_by("-cycle_number")
    ):
        cycle_transactions = list(cycle.transactions.all())
        deposits = sum(
            (tx.amount for tx in cycle_transactions if tx.transaction_type == "deposit"),
            Decimal("0.00"),
        )
        withdrawals = sum(
            (tx.amount for tx in cycle_transactions if tx.transaction_type == "withdrawal"),
            Decimal("0.00"),
        )
        gwc_transfers = sum(
            (tx.amount for tx in cycle_transactions if tx.transaction_type == "gwc_contribution"),
            Decimal("0.00"),
        )
        net_saved = cycle.opening_balance + deposits - withdrawals - gwc_transfers
        cycles.append(
            {
                "cycle": cycle,
                "weeks_completed": weeks_completed_for_cycle(cycle),
                "saved_label": money_label(
                    cycle.amount_saved
                    if cycle.status != SavingsCycle.STATUS_ACTIVE
                    else net_saved
                ),
                "deposits_label": money_label(deposits),
                "withdrawals_label": money_label(withdrawals),
                "gwc_transfers_label": money_label(gwc_transfers),
                "opening_balance_label": money_label(cycle.opening_balance),
                "balance_forward_label": money_label(
                    latest_balance_forward(cycle)
                    if cycle.status == SavingsCycle.STATUS_ACTIVE
                    else cycle.balance_brought_forward
                ),
                "interest_label": money_label(cycle.interest_earned),
                "matured_total_label": money_label(cycle.matured_pot),
            }
        )

    investments = []
    investment_qs = Investment.objects.filter(user_profile=profile).order_by(
        "-start_date", "-pk"
    )
    for investment in investment_qs:
        investments.append(
            {
                "investment": investment,
                "principal_label": money_label(investment.amount_invested),
                "earned_label": money_label(investment.interest_gained_so_far),
                "expected_label": money_label(investment.total_interest_expected),
            }
        )

    current_year = today.year
    posted_interest = SavingsTransaction.objects.filter(
        user_profile=profile,
        transaction_type="deposit",
        receipt_number=f"UNFIXED-INT-{current_year}",
    ).aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    unfixed_balance = get_unfixed_balance_as_of(profile, today + timedelta(days=1))
    unfixed_interest_estimate = calculate_unfixed_interest_ytd(profile, current_year)
    savings_transactions = [
        {"transaction": item, "amount_label": money_label(item.amount)}
        for item in (
        SavingsTransaction.objects.filter(user_profile=profile)
        .select_related("cycle")
        .order_by("-transaction_date", "-created_at", "-pk")[:25]
        )
    ]

    return {
        "as_of": today,
        "gwc_deposits": gwc_deposits,
        "gwc_totals": gwc_totals,
        "gwc_lot_count": len(gwc_deposits),
        "cycles": cycles,
        "investments": investments,
        "unfixed_balance_label": money_label(unfixed_balance),
        "unfixed_interest_estimate_label": money_label(unfixed_interest_estimate),
        "posted_interest_label": money_label(posted_interest),
        "posted_interest_exists": SavingsTransaction.objects.filter(
            user_profile=profile,
            transaction_type="deposit",
            receipt_number=f"UNFIXED-INT-{current_year}",
        ).exists(),
        "fixed_interest_accrued_label": money_label(
            sum(
                (item["investment"].interest_gained_so_far for item in investments),
                Decimal("0.00"),
            )
        ),
        "savings_transactions": savings_transactions,
        "savings_transaction_count": SavingsTransaction.objects.filter(
            user_profile=profile
        ).count(),
    }
