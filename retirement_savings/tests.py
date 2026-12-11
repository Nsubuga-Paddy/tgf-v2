from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from accounts.models import MemberNotification, Project, UserProfile
from main_account import services as main_ledger
from retirement_savings.models import RetirementLedgerEntry
from retirement_savings.services import (
    MIN_CONTRIBUTION,
    accrue_account_for_date,
    accrue_account_through,
    build_member_payload,
    contribute_from_main_account,
    earning_balance_for_date,
    interest_for_day,
    monthly_reminder_title,
    project_pot_balance,
    recent_activity,
    send_monthly_contribution_reminders,
)

User = get_user_model()


class RetirementAccountAdminAutocompleteTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser(
            username="rss_admin",
            email="admin@example.com",
            password="test-password",
        )
        self.member = User.objects.create_user(
            username="amina.musoke",
            first_name="Amina",
            last_name="Musoke",
        )
        self.client.force_login(self.admin_user)

    def test_member_autocomplete_searches_names_and_shows_name_with_username(self):
        response = self.client.get(
            reverse("admin:retirement_savings_retirementaccount_member_autocomplete"),
            {
                "app_label": "retirement_savings",
                "model_name": "retirementaccount",
                "field_name": "user",
                "term": "Amina Musoke",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json()["results"],
            [{"id": str(self.member.pk), "text": "Amina Musoke (amina.musoke)"}],
        )


class RetirementInterestMathTests(TestCase):
    def test_daily_interest_on_one_million(self):
        interest = interest_for_day(Decimal("1000000"), Decimal("12.47"))
        # 1,000,000 * 0.1247 / 365 ≈ 341.64
        self.assertEqual(interest, Decimal("341.64"))

    def test_projection_grows_with_contributions(self):
        one_year = project_pot_balance(
            Decimal("1000000"),
            Decimal("100000"),
            Decimal("12.47"),
            years=1,
        )
        five_year = project_pot_balance(
            Decimal("1000000"),
            Decimal("100000"),
            Decimal("12.47"),
            years=5,
        )
        self.assertGreater(one_year["balance"], Decimal("1000000") + Decimal("1200000"))
        self.assertGreater(five_year["balance"], one_year["balance"])
        self.assertEqual(one_year["totalContributed"], Decimal("1200000.00"))
        self.assertGreater(one_year["interestEarned"], Decimal("0.00"))


class RetirementContributionFlowTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="rss_member", password="x")
        UserProfile.objects.filter(user=self.user).delete()
        self.profile = UserProfile.objects.create(
            user=self.user,
            whatsapp_number="+256700000001",
        )
        Project.objects.get_or_create(name="Retirement Savings Scheme")
        self.profile.add_project_by_name("Retirement Savings Scheme")
        main_ledger.credit_member(
            self.profile,
            Decimal("2000000"),
            source_label="Test credit",
            description="Seed main account for RSS tests",
            created_by=self.user,
        )

    def test_deposit_earns_from_next_day(self):
        day0 = date(2026, 10, 15)
        result = contribute_from_main_account(
            self.profile,
            MIN_CONTRIBUTION,
            contribution_date=day0,
            created_by=self.user,
        )
        account = result["account"]
        self.assertEqual(account.cash_balance, MIN_CONTRIBUTION)

        # Same day: earning base is zero (deposit starts tomorrow).
        self.assertEqual(earning_balance_for_date(account, day0), Decimal("0.00"))
        interest_same = accrue_account_for_date(account, day0)
        self.assertEqual(interest_same, Decimal("0.00"))

        account.refresh_from_db()
        day1 = day0 + timedelta(days=1)
        self.assertEqual(earning_balance_for_date(account, day1), MIN_CONTRIBUTION)
        interest_next = accrue_account_for_date(account, day1)
        expected = interest_for_day(MIN_CONTRIBUTION, account.annual_rate)
        self.assertEqual(interest_next, expected)

        account.refresh_from_db()
        self.assertEqual(account.cash_balance, MIN_CONTRIBUTION + expected)
        self.assertEqual(
            RetirementLedgerEntry.objects.filter(
                account=account,
                entry_type=RetirementLedgerEntry.EntryType.INTEREST,
            ).count(),
            1,
        )

    def test_top_up_compounds_with_prior_interest(self):
        day0 = date(2026, 10, 1)
        contribute_from_main_account(
            self.profile,
            Decimal("500000"),
            contribution_date=day0,
            created_by=self.user,
        )
        # Accrue Oct 2–14 on first 500k
        account = self.user.retirement_account
        for offset in range(1, 15):
            accrue_account_for_date(account, day0 + timedelta(days=offset))
            account.refresh_from_db()

        before_topup = account.cash_balance
        topup_day = date(2026, 10, 15)
        contribute_from_main_account(
            self.profile,
            Decimal("500000"),
            contribution_date=topup_day,
            created_by=self.user,
        )
        account.refresh_from_db()
        self.assertEqual(account.cash_balance, before_topup + Decimal("500000"))

        # Oct 16 earns on full pot (prior balance + top-up).
        day_after = date(2026, 10, 16)
        base = earning_balance_for_date(account, day_after)
        self.assertEqual(base, account.cash_balance)
        interest = accrue_account_for_date(account, day_after)
        self.assertEqual(interest, interest_for_day(base, account.annual_rate))
        self.assertEqual(accrue_account_for_date(account, day_after), Decimal("0.00"))
        self.assertEqual(
            RetirementLedgerEntry.objects.filter(
                account=account,
                entry_type=RetirementLedgerEntry.EntryType.INTEREST,
                entry_date=day_after,
            ).count(),
            1,
        )

    def test_build_member_payload_lazy_accrues_and_buckets_interest(self):
        day0 = date(2026, 11, 4)
        contribute_from_main_account(
            self.profile,
            MIN_CONTRIBUTION,
            contribution_date=day0,
            created_by=self.user,
        )
        account = self.user.retirement_account
        # Simulate missed cron: catch-up happens when the member opens RSS.
        self.assertEqual(account.total_interest_earned, Decimal("0.00"))

        from unittest.mock import patch

        with patch(
            "retirement_savings.services.timezone.localdate",
            return_value=date(2026, 11, 8),
        ):
            payload = build_member_payload(self.user)

        account.refresh_from_db()
        interest_rows = list(
            RetirementLedgerEntry.objects.filter(
                account=account,
                entry_type=RetirementLedgerEntry.EntryType.INTEREST,
            ).order_by("entry_date")
        )
        # Earns Nov 5–8 (contribution on Nov 4 starts the next day).
        self.assertEqual(
            [row.entry_date for row in interest_rows],
            [date(2026, 11, d) for d in (5, 6, 7, 8)],
        )
        lifetime = sum((row.amount for row in interest_rows), Decimal("0.00"))
        today_amt = interest_rows[-1].amount
        self.assertEqual(account.total_interest_earned, lifetime)
        self.assertEqual(
            Decimal(str(payload["portfolio"]["totalInterestEarned"])),
            lifetime,
        )
        self.assertEqual(
            Decimal(str(payload["portfolio"]["interestToday"])),
            today_amt,
        )
        self.assertEqual(
            Decimal(str(payload["portfolio"]["interestThisMonth"])),
            lifetime,
        )
        self.assertEqual(payload["portfolio"]["lastInterestDate"], "2026-11-08")
        nov = next(m for m in payload["months"] if m["id"] == "2026-11")
        self.assertEqual(len(nov["days"]), 4)
        self.assertEqual(len(payload["balanceChart"]), 1)
        self.assertEqual(payload["balanceChart"][0]["id"], "2026-11")
        horizons = payload["projection"]["horizons"]
        self.assertEqual([h["years"] for h in horizons], [1, 5, 10])
        self.assertGreater(horizons[-1]["balance"], horizons[0]["balance"])
        self.assertEqual(len(payload["balanceChart"]), 1)
        self.assertEqual(payload["balanceChart"][0]["id"], "2026-11")
        self.assertEqual(len(payload["projection"]["horizons"]), 3)
        self.assertEqual(
            [h["years"] for h in payload["projection"]["horizons"]],
            [1, 5, 10],
        )
        self.assertGreater(
            payload["projection"]["horizons"][0]["balance"],
            float(account.cash_balance),
        )

    def test_recent_activity_collapses_daily_interest(self):
        day0 = date(2026, 11, 2)
        contribute_from_main_account(
            self.profile,
            MIN_CONTRIBUTION,
            contribution_date=day0,
            created_by=self.user,
        )
        account = self.user.retirement_account
        accrue_account_through(account, date(2026, 11, 8))
        account.refresh_from_db()

        activity = recent_activity(account, limit=12)
        interest_rows = [a for a in activity if a["type"] == "interest"]
        contribution_rows = [a for a in activity if a["type"] == "contribution"]
        self.assertEqual(len(contribution_rows), 1)
        # Several daily credits should collapse into fewer week rows.
        self.assertLess(len(interest_rows), 7)
        self.assertGreaterEqual(len(interest_rows), 1)

    def test_monthly_reminder_only_for_started_pots_without_month_contribution(self):
        # Started pot with contribution in October only.
        contribute_from_main_account(
            self.profile,
            MIN_CONTRIBUTION,
            contribution_date=date(2026, 10, 5),
            created_by=self.user,
        )

        # Never-started second user should not be reminded.
        other = User.objects.create_user(username="rss_new", password="x")
        UserProfile.objects.filter(user=other).delete()
        UserProfile.objects.create(user=other, whatsapp_number="+256700000099")

        as_of = date(2026, 11, 3)
        with patch(
            "retirement_savings.services.timezone.localdate",
            return_value=as_of,
        ):
            result = send_monthly_contribution_reminders(as_of=as_of)

        title = monthly_reminder_title(as_of)
        self.assertEqual(result["sent"], 1)
        self.assertEqual(result["skipped_contributed"], 0)
        note = MemberNotification.objects.get(user=self.user, title=title)
        self.assertEqual(note.source, MemberNotification.Source.SYSTEM)
        self.assertIn("top up your Retirement Savings pot", note.body)
        self.assertFalse(
            MemberNotification.objects.filter(user=other, title=title).exists()
        )

        # Second run same month is a no-op.
        again = send_monthly_contribution_reminders(as_of=as_of)
        self.assertEqual(again["sent"], 0)
        self.assertEqual(again["skipped_already"], 1)
        self.assertEqual(
            MemberNotification.objects.filter(user=self.user, title=title).count(),
            1,
        )

    def test_monthly_reminder_skips_when_already_contributed_this_month(self):
        contribute_from_main_account(
            self.profile,
            MIN_CONTRIBUTION,
            contribution_date=date(2026, 11, 2),
            created_by=self.user,
        )
        as_of = date(2026, 11, 10)
        result = send_monthly_contribution_reminders(as_of=as_of)
        self.assertEqual(result["sent"], 0)
        self.assertEqual(result["skipped_contributed"], 1)
        self.assertFalse(
            MemberNotification.objects.filter(
                user=self.user,
                title=monthly_reminder_title(as_of),
            ).exists()
        )
