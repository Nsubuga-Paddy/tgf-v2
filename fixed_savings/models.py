from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from accounts.models import UserProfile


MINIMUM_FIX_AMOUNT = Decimal("1200000.00")
ANNUAL_INTEREST_RATE = Decimal("15.00")
TERM_MONTHS = 12


def add_one_year(value: date) -> date:
    """Add one calendar year, clamping leap day to February 28 when needed."""
    try:
        return value.replace(year=value.year + 1)
    except ValueError:
        return value.replace(year=value.year + 1, day=28)


def money(value: Decimal) -> Decimal:
    return Decimal(value or 0).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


class FixedSavingsLot(models.Model):
    """A member's fixed savings principal, locked for one year."""

    user_profile = models.ForeignKey(
        UserProfile, on_delete=models.PROTECT, related_name="fixed_savings_lots"
    )
    principal = models.DecimalField(max_digits=14, decimal_places=2)
    interest_rate = models.DecimalField(max_digits=5, decimal_places=2, default=ANNUAL_INTEREST_RATE)
    start_date = models.DateField(default=timezone.localdate)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="fixed_savings_lots_created",
    )

    class Meta:
        ordering = ("-start_date", "-pk")
        indexes = [
            models.Index(fields=("user_profile", "start_date")),
            models.Index(fields=("start_date",)),
        ]

    def __str__(self):
        return f"{self.user_profile} · UGX {self.principal:,.2f} · {self.start_date}"

    @property
    def maturity_date(self) -> date:
        return add_one_year(self.start_date)

    @property
    def expected_interest(self) -> Decimal:
        return money(self.principal * self.interest_rate / Decimal("100"))

    @property
    def expected_payout(self) -> Decimal:
        return money(self.principal + self.expected_interest)

    @property
    def is_matured(self) -> bool:
        return timezone.localdate() >= self.maturity_date

    @property
    def status(self) -> str:
        if hasattr(self, "redemption"):
            return "redeemed"
        return "matured" if self.is_matured else "growing"


class FixedSavingsRedemption(models.Model):
    """Auditable record that an MCS administrator processed a matured payout."""

    lot = models.OneToOneField(
        FixedSavingsLot, on_delete=models.PROTECT, related_name="redemption"
    )
    payout_amount = models.DecimalField(max_digits=14, decimal_places=2)
    reference = models.CharField(max_length=64, blank=True)
    notes = models.TextField(blank=True)
    redeemed_at = models.DateTimeField(default=timezone.now)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="fixed_savings_redemptions_recorded",
    )

    class Meta:
        ordering = ("-redeemed_at", "-pk")

    def __str__(self):
        return f"Lot {self.lot_id} · UGX {self.payout_amount:,.2f}"


class FixedSavingsContribution(models.Model):
    """A Fixed Savings deposit from Main Account or confirmed external funds."""

    class Source(models.TextChoices):
        ADMIN_EXTERNAL = "admin_external", "External deposit recorded by MCS"
        MAIN_ACCOUNT = "main_account", "Transfer from Main Account"

    user_profile = models.ForeignKey(
        UserProfile, on_delete=models.PROTECT, related_name="fixed_savings_contributions"
    )
    amount = models.DecimalField(
        max_digits=14,
        decimal_places=2,
        validators=[MinValueValidator(Decimal("0.01"))],
    )
    source = models.CharField(
        max_length=24,
        choices=Source.choices,
        default=Source.ADMIN_EXTERNAL,
    )
    main_account_transaction = models.OneToOneField(
        "main_account.MainAccountTransaction",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="fixed_savings_contribution",
    )
    request_key = models.UUIDField(null=True, blank=True)
    transaction_date = models.DateField(default=timezone.localdate)
    receipt_number = models.CharField(max_length=64, blank=True)
    notes = models.TextField(blank=True)
    lot = models.ForeignKey(
        FixedSavingsLot,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="contributions",
        help_text="Assigned automatically when the unfixed balance reaches UGX 1.2M.",
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="fixed_savings_contributions_recorded",
    )

    class Meta:
        ordering = ("-transaction_date", "-pk")
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(
                        source="main_account",
                        main_account_transaction__isnull=False,
                        request_key__isnull=False,
                    )
                    | models.Q(
                        source="admin_external",
                        main_account_transaction__isnull=True,
                        request_key__isnull=True,
                    )
                ),
                name="fsa_source_link_check",
            ),
            models.UniqueConstraint(
                fields=("user_profile", "request_key"),
                condition=models.Q(request_key__isnull=False),
                name="uniq_fs_profile_reqkey",
            ),
        ]
        indexes = [
            models.Index(fields=("user_profile", "transaction_date")),
            models.Index(fields=("lot",)),
        ]

    def __str__(self):
        return f"{self.user_profile} · UGX {self.effective_amount:,.2f} · {self.effective_transaction_date}"

    @property
    def effective_amount(self):
        correction = next(
            (item for item in self.corrections.all() if item.corrected_amount is not None),
            None,
        )
        return correction.corrected_amount if correction else self.amount

    @property
    def effective_transaction_date(self):
        correction = next(
            (item for item in self.corrections.all() if item.corrected_date is not None),
            None,
        )
        return correction.corrected_date if correction else self.transaction_date

    @property
    def effective_receipt_number(self):
        correction = next(
            (item for item in self.corrections.all() if item.corrected_receipt_number is not None),
            None,
        )
        return correction.corrected_receipt_number if correction else self.receipt_number

    @property
    def effective_user_profile(self):
        correction = next(
            (item for item in self.corrections.all() if item.corrected_user_profile_id is not None),
            None,
        )
        return correction.corrected_user_profile if correction else self.user_profile

    @property
    def effective_user_profile_id(self):
        correction = next(
            (item for item in self.corrections.all() if item.corrected_user_profile_id is not None),
            None,
        )
        return correction.corrected_user_profile_id if correction else self.user_profile_id


class FixedSavingsContributionCorrection(models.Model):
    """Append-only audit record for corrections to a contribution's amount or date."""

    contribution = models.ForeignKey(
        FixedSavingsContribution,
        on_delete=models.PROTECT,
        related_name="corrections",
    )
    previous_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    corrected_amount = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    previous_receipt_number = models.CharField(max_length=64, null=True, blank=True)
    corrected_receipt_number = models.CharField(max_length=64, null=True, blank=True)
    previous_date = models.DateField(null=True, blank=True)
    corrected_date = models.DateField(null=True, blank=True)
    previous_user_profile = models.ForeignKey(
        UserProfile,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="fixed_savings_contribution_corrections_from",
    )
    corrected_user_profile = models.ForeignKey(
        UserProfile,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="fixed_savings_contribution_corrections_to",
    )
    reason = models.TextField()
    corrected_at = models.DateTimeField(default=timezone.now)
    corrected_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="fixed_savings_contribution_corrections",
    )

    class Meta:
        ordering = ("-corrected_at", "-pk")

    def __str__(self):
        return f"Contribution {self.contribution_id} corrected {self.corrected_at}"
