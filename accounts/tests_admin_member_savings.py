from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from gwc.models import GWCFixedDeposit
from savings_52_weeks.models import Investment, SavingsCycle

from .models import UserProfile


User = get_user_model()


class MemberSavingsOverviewAdminTests(TestCase):
    def setUp(self):
        self.admin_user = User.objects.create_superuser(
            username="savings_overview_admin",
            email="admin@example.com",
            password="test-password",
        )
        self.member = User.objects.create_user(
            username="savings_overview_member",
            first_name="Amina",
            last_name="Member",
            password="test-password",
        )
        UserProfile.objects.filter(user=self.member).delete()
        self.profile = UserProfile.objects.create(
            user=self.member,
            whatsapp_number="+256700000456",
        )
        self.client.force_login(self.admin_user)
        self.url = reverse(
            "admin:accounts_userprofile_savings_overview",
            args=(self.profile.pk,),
        )

    def test_overview_renders_gwc_and_52wsc_sections(self):
        today = timezone.localdate()
        start = today - timedelta(days=45)
        GWCFixedDeposit.objects.create(
            user=self.member,
            receipt_number="GWC-REC-100",
            principal_amount=Decimal("12000000.00"),
            transaction_date=start,
            start_date=start,
            maturity_date=start + timedelta(days=365),
        )
        SavingsCycle.objects.create(
            user_profile=self.profile,
            cycle_number=1,
            start_date=start,
            end_date=start + timedelta(days=364),
            status=SavingsCycle.STATUS_ACTIVE,
        )
        Investment.objects.create(
            user_profile=self.profile,
            amount_invested=Decimal("1000000.00"),
            interest_rate=Decimal("25.00"),
            maturity_months=6,
            start_date=start,
            status="fixed",
        )

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Generational Wealth Creation (GWC)")
        self.assertContains(response, "52 Weeks Saving Challenge (52WSC)")
        self.assertContains(response, "GWC-REC-100")
        self.assertContains(response, "Cycle 1")
        self.assertContains(response, "52WSC fixed investments")

    def test_member_profile_links_to_read_only_overview(self):
        response = self.client.get(
            reverse("admin:accounts_userprofile_change", args=(self.profile.pk,))
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, self.url)
        self.assertContains(response, "Open GWC &amp; 52WSC overview")

    def test_staff_without_member_profile_permission_cannot_open_overview(self):
        staff_user = User.objects.create_user(
            username="limited_savings_staff",
            password="test-password",
            is_staff=True,
        )
        self.client.force_login(staff_user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)

    def test_profile_view_permission_alone_does_not_expose_financial_details(self):
        staff_user = User.objects.create_user(
            username="profile_only_staff",
            password="test-password",
            is_staff=True,
        )
        profile_permission = Permission.objects.get(
            content_type__app_label="accounts",
            codename="view_userprofile",
        )
        staff_user.user_permissions.add(profile_permission)
        self.client.force_login(staff_user)

        response = self.client.get(self.url)

        self.assertEqual(response.status_code, 404)
