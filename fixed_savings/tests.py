from unittest.mock import patch
from datetime import date
from decimal import Decimal

from django.contrib.admin.sites import AdminSite
from django.contrib.auth import get_user_model
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.urls import reverse
from accounts.models import UserProfile

from .admin import FixedSavingsContributionAdmin
from .models import FixedSavingsContribution, FixedSavingsLot
from .services import correct_contribution


class FixedSavingsContributionAdminTests(SimpleTestCase):
    def test_regular_edit_post_redirects_with_immutable_record_guidance(self):
        request = RequestFactory().post("/admin/fixed_savings/fixedsavingscontribution/2/change/")
        model_admin = FixedSavingsContributionAdmin(FixedSavingsContribution, AdminSite())

        with patch("fixed_savings.admin.messages.add_message") as add_message:
            response = model_admin.change_view(request, "2")

        self.assertEqual(response.status_code, 302)
        self.assertEqual(
            response.url,
            reverse(
                "admin:fixed_savings_fixedsavingscontribution_change",
                args=(2,),
            ),
        )
        self.assertIn("Recorded deposits are immutable", add_message.call_args.args[2])
        self.assertIn("Correct contribution amount or date", add_message.call_args.args[2])


class FixedSavingsContributionCorrectionTests(TestCase):
    def setUp(self):
        user_model = get_user_model()
        self.user = user_model.objects.create_superuser(
            username="fixed_savings_correction",
            password="x",
            email="fixed-savings-correction@example.com",
        )
        UserProfile.objects.filter(user=self.user).delete()
        self.profile = UserProfile.objects.create(
            user=self.user,
            whatsapp_number="+256700000321",
        )
        self.client.force_login(self.user)

    def make_contribution(self, amount, transaction_date=date(2026, 12, 1)):
        return FixedSavingsContribution.objects.create(
            user_profile=self.profile,
            amount=Decimal(amount),
            transaction_date=transaction_date,
        )

    def test_amount_and_date_correction_preserve_original_values_and_audit_changes(self):
        contribution = self.make_contribution("100000.00")

        correction = correct_contribution(
            contribution=contribution,
            corrected_amount=Decimal("125000.00"),
            corrected_date=date(2026, 12, 2),
            reason="Corrected entry mistake",
            actor=self.user,
        )

        contribution.refresh_from_db()
        self.assertEqual(contribution.amount, Decimal("100000.00"))
        self.assertEqual(contribution.transaction_date, date(2026, 12, 1))
        self.assertEqual(contribution.effective_amount, Decimal("125000.00"))
        self.assertEqual(contribution.effective_transaction_date, date(2026, 12, 2))
        self.assertEqual(correction.previous_amount, Decimal("100000.00"))
        self.assertEqual(correction.corrected_amount, Decimal("125000.00"))
        self.assertEqual(correction.previous_date, date(2026, 12, 1))
        self.assertEqual(correction.corrected_date, date(2026, 12, 2))

    def test_admin_correction_form_saves_amount_and_date(self):
        contribution = self.make_contribution("100000.00")
        url = reverse(
            "admin:fixed_savings_fixedsavingscontribution_correct_contribution",
            args=(contribution.pk,),
        )

        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertIn("corrected_amount", response.context["form"].fields)
        self.assertIn("corrected_date", response.context["form"].fields)

        response = self.client.post(
            url,
            {
                "corrected_amount": "125000.00",
                "corrected_date": "2026-12-02",
                "reason": "Corrected entry mistake",
            },
        )

        self.assertEqual(response.status_code, 302)
        contribution.refresh_from_db()
        self.assertEqual(contribution.effective_amount, Decimal("125000.00"))
        self.assertEqual(contribution.effective_transaction_date, date(2026, 12, 2))

    def test_amount_correction_can_fix_pending_balance_into_a_lot(self):
        contribution = self.make_contribution("600000.00")

        correct_contribution(
            contribution=contribution,
            corrected_amount=Decimal("1200000.00"),
            corrected_date=contribution.transaction_date,
            reason="Corrected under-recorded amount",
            actor=self.user,
        )

        contribution.refresh_from_db()
        self.assertIsNotNone(contribution.lot_id)
        lot = FixedSavingsLot.objects.get(pk=contribution.lot_id)
        self.assertEqual(lot.principal, Decimal("1200000.00"))

    def test_amount_correction_updates_existing_lot_principal(self):
        contribution = self.make_contribution("1200000.00")
        lot = FixedSavingsLot.objects.create(
            user_profile=self.profile,
            principal=Decimal("1200000.00"),
            start_date=contribution.transaction_date,
            created_by=self.user,
        )
        contribution.lot = lot
        contribution.save(update_fields=("lot",))

        correct_contribution(
            contribution=contribution,
            corrected_amount=Decimal("1300000.00"),
            corrected_date=contribution.transaction_date,
            reason="Corrected under-recorded amount",
            actor=self.user,
        )

        lot.refresh_from_db()
        self.assertEqual(lot.principal, Decimal("1300000.00"))
