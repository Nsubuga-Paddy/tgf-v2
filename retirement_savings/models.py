"""
Retirement Savings Scheme — liquid cash pot with daily compounding interest.
"""
from __future__ import annotations

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone


class RetirementAccount(models.Model):
    """One retirement cash pot per member."""

    class Status(models.TextChoices):
        ACTIVE = "active", "Active"
        CLOSED = "closed", "Closed"

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="retirement_account",
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.ACTIVE,
        db_index=True,
    )
    cash_balance = models.DecimalField(
        max_digits=16,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Current pot balance (contributions + compounded interest).",
    )
    total_contributed = models.DecimalField(
        max_digits=16,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    total_interest_earned = models.DecimalField(
        max_digits=16,
        decimal_places=2,
        default=Decimal("0.00"),
    )
    monthly_pledge = models.DecimalField(
        max_digits=16,
        decimal_places=2,
        default=Decimal("0.00"),
        help_text="Member's intended monthly contribution (UGX). 0 = not set.",
    )
    annual_rate = models.DecimalField(
        max_digits=7,
        decimal_places=4,
        default=Decimal("12.47"),
        help_text="Nominal annual interest rate (%). Daily rate = annual / 365.",
    )
    opened_on = models.DateField(null=True, blank=True, db_index=True)
    last_interest_date = models.DateField(
        null=True,
        blank=True,
        db_index=True,
        help_text="Last calendar date for which daily interest was credited.",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name = "Retirement account"
        verbose_name_plural = "Retirement accounts"

    def __str__(self) -> str:
        return f"RSS · {self.user} · {self.cash_balance}"

    @property
    def is_started(self) -> bool:
        return self.total_contributed > 0 or self.cash_balance > 0


class RetirementLedgerEntry(models.Model):
    """Append-only ledger for contributions and daily interest credits."""

    class EntryType(models.TextChoices):
        CONTRIBUTION = "contribution", "Contribution"
        INTEREST = "interest", "Daily interest"

    class EntrySource(models.TextChoices):
        MAIN_ACCOUNT = "main_account", "Member · Main Account"
        ADMIN = "admin", "Admin recorded"
        AUTOMATIC = "automatic", "Automatic interest"

    account = models.ForeignKey(
        RetirementAccount,
        on_delete=models.CASCADE,
        related_name="entries",
    )
    entry_type = models.CharField(
        max_length=20,
        choices=EntryType.choices,
        db_index=True,
    )
    entry_source = models.CharField(
        max_length=20,
        choices=EntrySource.choices,
        db_index=True,
        default=EntrySource.AUTOMATIC,
    )
    amount = models.DecimalField(max_digits=16, decimal_places=2)
    entry_date = models.DateField(db_index=True)
    balance_after = models.DecimalField(max_digits=16, decimal_places=2)
    reference = models.CharField(max_length=64, blank=True, default="")
    notes = models.CharField(max_length=255, blank=True, default="")
    main_account_transaction = models.ForeignKey(
        "main_account.MainAccountTransaction",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="retirement_ledger_entries",
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="retirement_ledger_entries_recorded",
    )
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-entry_date", "-created_at", "-pk"]
        verbose_name = "Retirement ledger entry"
        verbose_name_plural = "Retirement ledger entries"
        constraints = [
            models.UniqueConstraint(
                fields=["account", "entry_date"],
                condition=models.Q(entry_type="interest"),
                name="uniq_rss_interest_per_day",
            ),
        ]
        indexes = [
            models.Index(fields=["account", "entry_date"]),
            models.Index(fields=["account", "entry_type", "entry_date"]),
        ]

    def __str__(self) -> str:
        return f"{self.get_entry_type_display()} {self.amount} on {self.entry_date}"


class RetirementInterestLedgerEntry(RetirementLedgerEntry):
    class Meta:
        proxy = True
        verbose_name = "Daily interest ledger entry"
        verbose_name_plural = "Daily interest ledger"


class RetirementContributionLedgerEntry(RetirementLedgerEntry):
    class Meta:
        proxy = True
        verbose_name = "Retirement contribution"
        verbose_name_plural = "Retirement contributions ledger"
