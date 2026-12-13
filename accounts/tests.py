from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from .models import User


class AuthenticationTests(APITestCase):
    def test_register_returns_token_and_user(self):
        response = self.client.post(
            reverse("register"),
            {
                "email": "Alice@Example.com",
                "full_name": "Alice Doe",
                "password": "StrongPass123!",
                "password_confirm": "StrongPass123!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertIn("token", response.data)
        self.assertEqual(response.data["user"]["email"], "alice@example.com")
        self.assertEqual(response.data["user"]["full_name"], "Alice Doe")
        self.assertTrue(
            User.objects.filter(email="alice@example.com").exists()
        )

    def test_register_rejects_duplicate_email(self):
        User.objects.create_user(
            email="alice@example.com",
            full_name="Alice Doe",
            password="StrongPass123!",
        )

        response = self.client.post(
            reverse("register"),
            {
                "email": "ALICE@example.com",
                "full_name": "Alice Again",
                "password": "StrongPass123!",
                "password_confirm": "StrongPass123!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("email", response.data)

    def test_login_with_email(self):
        user = User.objects.create_user(
            email="alice@example.com",
            full_name="Alice Doe",
            password="StrongPass123!",
        )

        response = self.client.post(
            reverse("login"),
            {"email": "ALICE@example.com", "password": "StrongPass123!"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIn("token", response.data)
        self.assertEqual(response.data["user"]["id"], user.id)

    def test_login_with_bad_password_is_rejected(self):
        User.objects.create_user(
            email="alice@example.com",
            full_name="Alice Doe",
            password="StrongPass123!",
        )

        response = self.client.post(
            reverse("login"),
            {"email": "alice@example.com", "password": "wrong-password"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_me_requires_authentication(self):
        response = self.client.get(reverse("me"))
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_me_returns_and_updates_profile(self):
        user = User.objects.create_user(
            email="alice@example.com",
            full_name="Alice Doe",
            password="StrongPass123!",
        )
        self.client.force_authenticate(user=user)

        response = self.client.get(reverse("me"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["email"], user.email)

        response = self.client.patch(
            reverse("me"),
            {"full_name": "Alice Smith"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["full_name"], "Alice Smith")

    def test_change_password(self):
        user = User.objects.create_user(
            email="alice@example.com",
            full_name="Alice Doe",
            password="StrongPass123!",
        )
        self.client.force_authenticate(user=user)

        response = self.client.post(
            reverse("change-password"),
            {
                "old_password": "StrongPass123!",
                "new_password": "EvenStronger456!",
                "confirm_password": "EvenStronger456!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertTrue(user.check_password("EvenStronger456!"))

    def test_user_search_excludes_current_user(self):
        alice = User.objects.create_user(
            email="alice@example.com",
            full_name="Alice Doe",
            password="StrongPass123!",
        )
        bob = User.objects.create_user(
            email="bob@example.com",
            full_name="Bob Smith",
            password="StrongPass123!",
        )
        self.client.force_authenticate(user=alice)

        response = self.client.get(reverse("user-search"), {"search": "bob"})

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(response.data), 1)
        self.assertEqual(response.data[0]["id"], bob.id)
