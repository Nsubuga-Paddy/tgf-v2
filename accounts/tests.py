from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from rest_framework.test import APIClient

from .models import UserProfile


User = get_user_model()


class MemberTinProfileTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(username="tin_member", password="test-password")
        UserProfile.objects.filter(user=self.user).delete()
        self.profile = UserProfile.objects.create(
            user=self.user,
            whatsapp_number="+256700000123",
        )
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.profile_url = reverse("api_profile")

    def test_profile_api_reads_and_updates_tin_number(self):
        response = self.client.get(self.profile_url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["profile"]["tinNumber"], "")

        response = self.client.patch(
            self.profile_url,
            {"tinNumber": "  ab12345678  "},
            format="json",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["profile"]["tinNumber"], "AB12345678")
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.tin_number, "AB12345678")

    def test_profile_api_rejects_a_tin_already_assigned_to_another_member(self):
        other_user = User.objects.create_user(username="other_tin_member", password="test-password")
        UserProfile.objects.filter(user=other_user).delete()
        UserProfile.objects.create(
            user=other_user,
            whatsapp_number="+256700000124",
            tin_number="AB12345678",
        )

        response = self.client.patch(
            self.profile_url,
            {"tinNumber": "ab12345678"},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
