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
        self.assertIn("Correct member, amount, receipt, or date", add_message.call_args.args[2])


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
            corrected_receipt_number=contribution.receipt_number,
            corrected_user_profile=self.profile,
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
        self.assertIn("corrected_user_profile", response.context["form"].fields)
        self.assertIn("corrected_amount", response.context["form"].fields)
        self.assertIn("corrected_receipt_number", response.context["form"].fields)
        self.assertIn("corrected_date", response.context["form"].fields)

        response = self.client.post(
            url,
            {
                "corrected_user_profile": self.profile.pk,
                "corrected_amount": "125000.00",
                "corrected_receipt_number": "",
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
            corrected_receipt_number=contribution.receipt_number,
            corrected_user_profile=self.profile,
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
            corrected_receipt_number=contribution.receipt_number,
            corrected_user_profile=self.profile,
            reason="Corrected under-recorded amount",
            actor=self.user,
        )

        lot.refresh_from_db()
        self.assertEqual(lot.principal, Decimal("1300000.00"))

    def test_receipt_and_member_can_be_corrected_with_history(self):
        contribution = self.make_contribution("100000.00")
        other_user = get_user_model().objects.create_user(username="fixed_savings_correct_owner")
        UserProfile.objects.filter(user=other_user).delete()
        other_profile = UserProfile.objects.create(
            user=other_user,
            whatsapp_number="+256700000322",
        )

        correction = correct_contribution(
            contribution=contribution,
            corrected_amount=contribution.amount,
            corrected_date=contribution.transaction_date,
            corrected_receipt_number="RCPT-UPDATED",
            corrected_user_profile=other_profile,
            reason="Receipt and member were entered incorrectly",
            actor=self.user,
        )

        contribution.refresh_from_db()
        self.assertEqual(contribution.user_profile_id, self.profile.pk)
        self.assertEqual(contribution.receipt_number, "")
        self.assertEqual(contribution.effective_user_profile_id, other_profile.pk)
        self.assertEqual(contribution.effective_receipt_number, "RCPT-UPDATED")
        self.assertEqual(correction.previous_user_profile_id, self.profile.pk)
        self.assertEqual(correction.corrected_user_profile_id, other_profile.pk)
        self.assertEqual(correction.previous_receipt_number, "")
        self.assertEqual(correction.corrected_receipt_number, "RCPT-UPDATED")

    def test_member_correction_updates_owner_of_single_contribution_lot(self):
        contribution = self.make_contribution("1200000.00")
        lot = FixedSavingsLot.objects.create(
            user_profile=self.profile,
            principal=contribution.amount,
            start_date=contribution.transaction_date,
            created_by=self.user,
        )
        contribution.lot = lot
        contribution.save(update_fields=("lot",))
        other_user = get_user_model().objects.create_user(username="fixed_savings_lot_owner")
        UserProfile.objects.filter(user=other_user).delete()
        other_profile = UserProfile.objects.create(
            user=other_user,
            whatsapp_number="+256700000323",
        )

        correct_contribution(
            contribution=contribution,
            corrected_amount=contribution.amount,
            corrected_date=contribution.transaction_date,
            corrected_receipt_number=contribution.receipt_number,
            corrected_user_profile=other_profile,
            reason="Contribution was assigned to the wrong member",
            actor=self.user,
        )

        lot.refresh_from_db()
        self.assertEqual(lot.user_profile_id, other_profile.pk)

    def test_member_correction_moves_deposit_out_of_shared_lot(self):
        first = self.make_contribution("700000.00", date(2026, 11, 30))
        second = self.make_contribution("500000.00", date(2026, 12, 1))
        lot = FixedSavingsLot.objects.create(
            user_profile=self.profile,
            principal=Decimal("1200000.00"),
            start_date=second.transaction_date,
            created_by=self.user,
        )
        FixedSavingsContribution.objects.filter(pk__in=(first.pk, second.pk)).update(lot=lot)
        other_user = get_user_model().objects.create_user(username="fixed_savings_shared_owner")
        UserProfile.objects.filter(user=other_user).delete()
        other_profile = UserProfile.objects.create(
            user=other_user,
            whatsapp_number="+256700000324",
        )

        correct_contribution(
            contribution=second,
            corrected_amount=second.amount,
            corrected_date=second.transaction_date,
            corrected_receipt_number=second.receipt_number,
            corrected_user_profile=other_profile,
            reason="Deposit belongs to another member",
            actor=self.user,
        )

        first.refresh_from_db()
        second.refresh_from_db()
        lot.refresh_from_db()
        self.assertEqual(first.lot_id, lot.pk)
        self.assertIsNone(second.lot_id)
        self.assertEqual(lot.principal, Decimal("700000.00"))
        self.assertEqual(lot.start_date, first.transaction_date)
        self.assertEqual(second.effective_user_profile_id, other_profile.pk)

    def test_admin_member_statement_includes_unfixed_contributions_and_lot_maturity(self):
        unfixed = self.make_contribution("250000.00", date(2026, 12, 2))
        fixed = self.make_contribution("1200000.00", date(2026, 12, 3))
        lot = FixedSavingsLot.objects.create(
            user_profile=self.profile,
            principal=fixed.amount,
            start_date=fixed.transaction_date,
            created_by=self.user,
        )
        fixed.lot = lot
        fixed.save(update_fields=("lot",))
        url = reverse(
            "admin:fixed_savings_fixedsavingscontribution_member_statement",
            args=(self.profile.pk,),
        )

        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["statement"]["unfixed_total"], Decimal("250000.00"))
        self.assertEqual(response.context["unfixed_contributions"], [unfixed])
        self.assertEqual(response.context["lot_rows"][0]["lot"].maturity_date, date(2027, 12, 3))
        self.assertContains(response, "Expected maturity")
