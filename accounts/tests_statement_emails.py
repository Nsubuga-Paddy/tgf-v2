from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core import mail
from django.test import TestCase, override_settings

from accounts.models import (
    MemberEmailNotification,
    MemberNotification,
    Project,
    UserProfile,
)
from accounts.statement_emails import (
    send_monthly_investment_statements,
    send_statement_for_profile,
)
from accounts.statement_pdf import (
    build_monthly_statement_pdf,
    pdf_password_from_birthdate,
)
from accounts.statement_preferences import update_statement_email_preferences
from main_account import services as main_ledger
from retirement_savings.services import MIN_CONTRIBUTION, contribute_from_main_account

User = get_user_model()


class MonthlyStatementEmailTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="stmt_member",
            password="x",
            email="member@example.com",
        )
        UserProfile.objects.filter(user=self.user).delete()
        self.profile = UserProfile.objects.create(
            user=self.user,
            whatsapp_number="+256700000088",
            birthdate=date(1990, 3, 15),
        )
        self.rss, _ = Project.objects.get_or_create(name="Retirement Savings Scheme")
        self.profile.projects.add(self.rss)
        self.profile.add_project_by_name("Retirement Savings Scheme")
        main_ledger.credit_member(
            self.profile,
            Decimal("2000000"),
            source_label="Test credit",
            description="Seed",
            created_by=self.user,
        )
        contribute_from_main_account(
            self.profile,
            MIN_CONTRIBUTION,
            contribution_date=date(2026, 10, 5),
            created_by=self.user,
        )
        update_statement_email_preferences(
            self.profile,
            enabled=True,
            project_ids=[self.rss.pk],
            include_main_account=True,
        )

    def test_password_from_birthdate(self):
        self.assertEqual(pdf_password_from_birthdate(date(1990, 3, 15)), "15031990")

    def test_build_encrypted_pdf_bytes(self):
        pdf = build_monthly_statement_pdf(
            self.profile,
            year=2026,
            month=10,
            password="15031990",
        )
        self.assertGreater(len(pdf), 500)
        self.assertTrue(pdf.startswith(b"%PDF"))

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_send_statement_creates_email_inbox_and_dedupes(self):
        result = send_statement_for_profile(self.profile, year=2026, month=10)
        self.assertEqual(result["status"], "sent")
        self.assertEqual(len(mail.outbox), 1)
        message = mail.outbox[0]
        self.assertIn("monthly investment statement", message.subject.lower())
        self.assertEqual(len(message.attachments), 1)
        self.assertTrue(
            MemberEmailNotification.objects.filter(
                user=self.user,
                event_type=MemberEmailNotification.EventType.STATEMENT_MONTHLY,
                event_key="statement:2026-10",
            ).exists()
        )
        self.assertTrue(
            MemberNotification.objects.filter(
                user=self.user,
                title__contains="Monthly investment statement",
            ).exists()
        )

        again = send_statement_for_profile(self.profile, year=2026, month=10)
        self.assertEqual(again["status"], "skipped")
        self.assertEqual(again["reason"], "already_sent")
        self.assertEqual(len(mail.outbox), 1)

    def test_skips_without_birthdate(self):
        self.profile.birthdate = None
        self.profile.save(update_fields=["birthdate"])
        result = send_statement_for_profile(self.profile, year=2026, month=10)
        self.assertEqual(result["status"], "skipped")
        self.assertEqual(result["reason"], "no_birthdate")

    def test_batch_dry_run_force(self):
        result = send_monthly_investment_statements(
            as_of=date(2026, 11, 15),
            year=2026,
            month=10,
            dry_run=True,
            force_day=True,
        )
        self.assertFalse(result["deferred"])
        self.assertEqual(result["dry_run_count"], 1)
        self.assertEqual(len(mail.outbox), 0)
