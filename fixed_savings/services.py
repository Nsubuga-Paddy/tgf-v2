from decimal import Decimal

from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.core.exceptions import ValidationError

from accounts.models import UserProfile

from .models import (
    ANNUAL_INTEREST_RATE,
    MINIMUM_FIX_AMOUNT,
    FixedSavingsContribution,
    FixedSavingsContributionCorrection,
    FixedSavingsLot,
    FixedSavingsRedemption,
    money,
)


def contribution_total(contributions):
    """Sum effective amounts, including audited corrections."""
    if hasattr(contributions, "prefetch_related"):
        contributions = contributions.prefetch_related("corrections")
    return sum(
        (contribution.effective_amount for contribution in contributions),
        Decimal("0.00"),
    )


def contributions_for_profile(profile, *, unfixed_only=False):
    """Get deposits currently attributed to a member, including corrected owners."""
    candidates = (
        FixedSavingsContribution.objects.filter(
            Q(user_profile_id=profile.pk)
            | Q(corrections__corrected_user_profile_id=profile.pk)
        )
        .distinct()
        .select_related("lot", "user_profile")
        .prefetch_related("corrections")
    )
    return [
        contribution
        for contribution in candidates
        if contribution.effective_user_profile_id == profile.pk
        and (not unfixed_only or contribution.lot_id is None)
    ]


def fix_pending_if_eligible(profile, *, actor, start_date):
    pending = contributions_for_profile(profile, unfixed_only=True)
    pending_total = contribution_total(pending)
    if pending_total < MINIMUM_FIX_AMOUNT:
        return None
    lot = FixedSavingsLot.objects.create(
        user_profile=profile,
        principal=money(pending_total),
        interest_rate=ANNUAL_INTEREST_RATE,
        start_date=start_date,
        created_by=actor,
    )
    FixedSavingsContribution.objects.filter(pk__in=[item.pk for item in pending]).update(lot=lot)
    return lot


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

    lot = fix_pending_if_eligible(user_profile, actor=actor, start_date=transaction_date)

    contribution.refresh_from_db()
    return contribution, lot


@transaction.atomic
def correct_contribution(
    *, contribution, corrected_amount, corrected_date, corrected_receipt_number,
    corrected_user_profile, reason, actor,
):
    """Record an audited contribution correction without changing its original values."""
    locked = (
        FixedSavingsContribution.objects.select_for_update()
        .get(pk=contribution.pk)
    )
    if locked.source == FixedSavingsContribution.Source.MAIN_ACCOUNT:
        raise ValidationError(
            "Main Account contributions are linked to an immutable ledger transaction and cannot be corrected here."
        )

    corrected_amount = money(Decimal(str(corrected_amount)))
    if corrected_amount <= 0:
        raise ValidationError("Contribution amount must be greater than zero.")
    previous_date = locked.effective_transaction_date
    previous_amount = locked.effective_amount
    previous_receipt_number = locked.effective_receipt_number
    previous_user_profile_id = locked.effective_user_profile_id
    amount_changed = corrected_amount != previous_amount
    date_changed = corrected_date != previous_date
    corrected_receipt_number = (corrected_receipt_number or "").strip()
    receipt_changed = corrected_receipt_number != previous_receipt_number
    if not corrected_user_profile or not corrected_user_profile.pk:
        raise ValidationError("Choose the correct member.")
    user_changed = corrected_user_profile.pk != previous_user_profile_id
    if not any((amount_changed, date_changed, receipt_changed, user_changed)):
        raise ValidationError("Change at least one contribution value before saving a correction.")
    if corrected_date > timezone.localdate():
        raise ValidationError("A contribution date cannot be in the future.")
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("Enter a reason for the correction.")

    lot = locked.lot
    if lot:
        lot = FixedSavingsLot.objects.select_for_update().get(pk=lot.pk)
        if hasattr(lot, "redemption") and any((amount_changed, date_changed, user_changed)):
            raise ValidationError(
                "Amount, date, or member corrections on a redeemed lot need a payout adjustment."
            )

    locked_profiles = list(
        UserProfile.objects.select_for_update()
        .filter(pk__in={previous_user_profile_id, corrected_user_profile.pk})
        .order_by("pk")
    )
    profile_by_id = {profile.pk: profile for profile in locked_profiles}
    old_profile = profile_by_id[previous_user_profile_id]
    corrected_user_profile = profile_by_id[corrected_user_profile.pk]

    correction = FixedSavingsContributionCorrection.objects.create(
        contribution=locked,
        previous_amount=previous_amount if amount_changed else None,
        corrected_amount=corrected_amount if amount_changed else None,
        previous_receipt_number=previous_receipt_number if receipt_changed else None,
        corrected_receipt_number=corrected_receipt_number if receipt_changed else None,
        previous_date=previous_date if date_changed else None,
        corrected_date=corrected_date if date_changed else None,
        previous_user_profile=old_profile if user_changed else None,
        corrected_user_profile=corrected_user_profile if user_changed else None,
        reason=reason,
        corrected_by=actor,
    )

    # The last contribution recorded into a lot is the one that caused the
    # accumulated balance to cross the fixing threshold and set its start date.
    if lot and user_changed and lot.contributions.exclude(pk=locked.pk).exists():
        trigger = lot.contributions.order_by("-recorded_at", "-pk").first()
        locked.lot = None
        locked.save(update_fields=("lot",))
        remaining = list(lot.contributions.all().prefetch_related("corrections"))
        lot.principal = money(contribution_total(remaining))
        update_fields = ["principal"]
        if trigger and trigger.pk == locked.pk and remaining:
            next_trigger = max(remaining, key=lambda item: (item.recorded_at, item.pk))
            lot.start_date = next_trigger.effective_transaction_date
            update_fields.append("start_date")
        lot.save(update_fields=update_fields)
        lot = None

    if lot:
        trigger = lot.contributions.order_by("-recorded_at", "-pk").first()
        update_fields = []
        if user_changed:
            lot.user_profile = corrected_user_profile
            update_fields.append("user_profile")
        if amount_changed:
            lot.principal = money(contribution_total(lot.contributions.all()))
            update_fields.append("principal")
        if date_changed and trigger and trigger.pk == locked.pk:
            lot.start_date = corrected_date
            update_fields.append("start_date")
        if update_fields:
            lot.save(update_fields=update_fields)
    elif amount_changed or user_changed:
        current_date = locked.effective_transaction_date
        for profile in {old_profile, corrected_user_profile}:
            fix_pending_if_eligible(profile, actor=actor, start_date=current_date)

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
