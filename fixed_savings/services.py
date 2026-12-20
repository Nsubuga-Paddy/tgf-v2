from decimal import Decimal

from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from django.core.exceptions import ValidationError

from .models import (
    ANNUAL_INTEREST_RATE,
    MINIMUM_FIX_AMOUNT,
    FixedSavingsContribution,
    FixedSavingsContributionDateCorrection,
    FixedSavingsLot,
    FixedSavingsRedemption,
    money,
)


@transaction.atomic
def record_confirmed_deposit(
    *,
    user_profile,
    amount,
    transaction_date,
    receipt_number="",
    notes="",
    actor=None,
    source=FixedSavingsContribution.Source.ADMIN_EXTERNAL,
    main_account_transaction=None,
    request_key=None,
):
    """Record a confirmed deposit and fix all currently accumulated funds once eligible."""
    amount = money(Decimal(str(amount)))
    if amount <= 0:
        raise ValidationError("Deposit amount must be greater than zero.")

    # Serialize deposits for a member to prevent two simultaneous deposits from
    # creating separate or duplicate lots at the threshold.
    type(user_profile).objects.select_for_update().get(pk=user_profile.pk)
    contribution = FixedSavingsContribution.objects.create(
        user_profile=user_profile,
        amount=amount,
        transaction_date=transaction_date,
        source=source,
        main_account_transaction=main_account_transaction,
        request_key=request_key,
        receipt_number=(receipt_number or "").strip(),
        notes=(notes or "").strip(),
        recorded_by=actor,
    )

    pending = FixedSavingsContribution.objects.filter(user_profile=user_profile, lot__isnull=True)
    pending_total = pending.aggregate(total=Sum("amount"))["total"] or Decimal("0.00")
    lot = None
    if pending_total >= MINIMUM_FIX_AMOUNT:
        lot = FixedSavingsLot.objects.create(
            user_profile=user_profile,
            principal=money(pending_total),
            interest_rate=ANNUAL_INTEREST_RATE,
            start_date=transaction_date,
            created_by=actor,
        )
        pending.update(lot=lot)

    contribution.refresh_from_db()
    return contribution, lot


@transaction.atomic
def correct_contribution_date(*, contribution, corrected_date, reason, actor):
    """Record an audited date correction without changing the original deposit."""
    locked = (
        FixedSavingsContribution.objects.select_for_update()
        .select_related("lot")
        .get(pk=contribution.pk)
    )
    if locked.source == FixedSavingsContribution.Source.MAIN_ACCOUNT:
        raise ValidationError(
            "Main Account contributions use the ledger posting date and cannot be date-corrected here."
        )

    previous_date = locked.effective_transaction_date
    if corrected_date == previous_date:
        raise ValidationError("Choose a date different from the current effective date.")
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Enter a reason for the date correction.")

    lot = locked.lot
    if lot:
        lot = FixedSavingsLot.objects.select_for_update().get(pk=lot.pk)
        if hasattr(lot, "redemption"):
            raise ValidationError(
                "This contribution belongs to a redeemed lot. Contact a supervisor to correct it."
            )

    correction = FixedSavingsContributionDateCorrection.objects.create(
        contribution=locked,
        previous_date=previous_date,
        corrected_date=corrected_date,
        reason=reason,
        corrected_by=actor,
    )

    # The last contribution recorded into a lot is the one that caused the
    # accumulated balance to cross the fixing threshold and set its start date.
    if lot:
        trigger = lot.contributions.order_by("-recorded_at", "-pk").first()
        if trigger and trigger.pk == locked.pk:
            lot.start_date = corrected_date
            lot.save(update_fields=("start_date",))

    return correction


@transaction.atomic
def contribute_from_main_account(*, user_profile, amount, request_key, actor):
    """Atomically debit Main Account and post the matching Fixed Savings deposit."""
    from main_account import services as main_ledger

    try:
        amount = money(Decimal(str(amount)))
    except (ArithmeticError, ValueError, TypeError) as exc:
        raise ValidationError("Enter a valid contribution amount.") from exc
    if amount <= 0:
        raise ValidationError("Enter a contribution amount greater than zero.")
    if not request_key:
        raise ValidationError("A request key is required for this transfer.")

    # Serialize all Main Account ledger writes for this member before checking
    # the available balance or looking up an earlier submission.
    type(user_profile).objects.select_for_update().get(pk=user_profile.pk)
    previous = (
        FixedSavingsContribution.objects.select_related("lot", "main_account_transaction")
        .filter(user_profile=user_profile, request_key=request_key)
        .first()
    )
    if previous:
        if previous.amount != amount:
            raise ValidationError("This request key was already used for another amount.")
        return previous, previous.lot

    available = main_ledger.available_balance(user_profile)
    if amount > available:
        raise ValidationError("Amount exceeds your Main Account available balance.")

    main_transaction = main_ledger.invest_to_project(
        user_profile,
        "Fixed Savings Account",
        amount,
        description=f"Fixed Savings contribution of UGX {amount:,.0f} from Main Account.",
        created_by=actor,
    )
    contribution, lot = record_confirmed_deposit(
        user_profile=user_profile,
        amount=amount,
        transaction_date=timezone.localdate(),
        receipt_number=main_transaction.reference,
        notes="Transferred from Main Account.",
        actor=actor,
        source=FixedSavingsContribution.Source.MAIN_ACCOUNT,
        main_account_transaction=main_transaction,
        request_key=request_key,
    )
    return contribution, lot


@transaction.atomic
def record_redemption(*, lot, actor, reference="", notes=""):
    """Record a matured lot's payout once; funds transfer itself is handled by MCS."""
    locked_lot = FixedSavingsLot.objects.select_for_update().get(pk=lot.pk)
    if locked_lot.status == "redeemed":
        raise ValidationError("This fixed savings lot has already been redeemed.")
    if not locked_lot.is_matured:
        raise ValidationError("This fixed savings lot has not reached its maturity date.")
    redemption = FixedSavingsRedemption.objects.create(
        lot=locked_lot,
        payout_amount=locked_lot.expected_payout,
        redeemed_at=timezone.now(),
        reference=(reference or "").strip(),
        notes=(notes or "").strip(),
        recorded_by=actor,
    )
    return redemption
