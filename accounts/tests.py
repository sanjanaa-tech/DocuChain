import base64
import shutil
import tempfile

from django.contrib.auth.tokens import default_token_generator
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode
from rest_framework import status
from rest_framework.test import APITestCase

from .models import ContactMessage, User

# 1x1 transparent PNG.
PNG_BYTES = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk"
    "+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


def png_upload(name="avatar.png"):
    return SimpleUploadedFile(name, PNG_BYTES, content_type="image/png")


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
        self.assertEqual(response.data["user"]["role"], User.Role.USER)
        self.assertFalse(response.data["user"]["profile_completed"])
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

    def test_register_rejects_weak_password(self):
        response = self.client.post(
            reverse("register"),
            {
                "email": "weak@example.com",
                "full_name": "Weak User",
                "password": "12345678",
                "password_confirm": "12345678",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("password", response.data)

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

    def test_login_rejects_inactive_user(self):
        User.objects.create_user(
            email="inactive@example.com",
            full_name="Inactive User",
            password="StrongPass123!",
            is_active=False,
        )

        response = self.client.post(
            reverse("login"),
            {"email": "inactive@example.com", "password": "StrongPass123!"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_logout_deletes_token(self):
        from rest_framework.authtoken.models import Token

        user = User.objects.create_user(
            email="alice@example.com",
            full_name="Alice Doe",
            password="StrongPass123!",
        )
        token, _ = Token.objects.get_or_create(user=user)
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {token.key}")

        response = self.client.post(reverse("logout"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertFalse(Token.objects.filter(user=user).exists())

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
            {
                "full_name": "Alice Smith",
                "phone": "+91 90000 00000",
                "job_title": "Archivist",
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["full_name"], "Alice Smith")
        self.assertEqual(response.data["phone"], "+91 90000 00000")
        self.assertEqual(response.data["job_title"], "Archivist")

    def test_me_cannot_change_email_or_role(self):
        user = User.objects.create_user(
            email="alice@example.com",
            full_name="Alice Doe",
            password="StrongPass123!",
        )
        self.client.force_authenticate(user=user)

        response = self.client.patch(
            reverse("me"),
            {"email": "hacker@example.com", "role": User.Role.ADMIN},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        user.refresh_from_db()
        self.assertEqual(user.email, "alice@example.com")
        self.assertEqual(user.role, User.Role.USER)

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

    def test_change_password_rejects_wrong_old_password(self):
        user = User.objects.create_user(
            email="alice@example.com",
            full_name="Alice Doe",
            password="StrongPass123!",
        )
        self.client.force_authenticate(user=user)

        response = self.client.post(
            reverse("change-password"),
            {
                "old_password": "NotMyPassword1!",
                "new_password": "EvenStronger456!",
                "confirm_password": "EvenStronger456!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("old_password", response.data)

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

    def test_user_search_requires_query(self):
        alice = User.objects.create_user(
            email="alice@example.com",
            full_name="Alice Doe",
            password="StrongPass123!",
        )
        User.objects.create_user(
            email="bob@example.com",
            full_name="Bob Smith",
            password="StrongPass123!",
        )
        self.client.force_authenticate(user=alice)

        response = self.client.get(reverse("user-search"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data, [])


class ProfileSetupTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="alice@example.com",
            full_name="Alice Doe",
            password="StrongPass123!",
        )
        self.client.force_authenticate(user=self.user)
        self.media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media_root, True)
        settings_override = override_settings(MEDIA_ROOT=self.media_root)
        settings_override.enable()
        self.addCleanup(settings_override.disable)

    def test_profile_setup_completes_profile(self):
        response = self.client.post(
            reverse("profile-setup"),
            {
                "full_name": "Alice Doe",
                "phone": "+91 90000 00000",
                "bio": "Digital archivist",
                "job_title": "Archivist",
                "organization": "DocuChain",
                "location": "Kolkata",
                "website": "https://example.com",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["profile_completed"])
        self.assertEqual(response.data["organization"], "DocuChain")

        self.user.refresh_from_db()
        self.assertTrue(self.user.profile_completed)
        self.assertEqual(self.user.location, "Kolkata")

    def test_profile_setup_requires_full_name(self):
        response = self.client.post(
            reverse("profile-setup"),
            {"full_name": "   ", "phone": "123"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("full_name", response.data)

    def test_avatar_upload_get_and_delete(self):
        response = self.client.post(
            reverse("profile-avatar"),
            {"avatar": png_upload()},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(response.data["avatar_url"])

        self.user.refresh_from_db()
        self.assertTrue(self.user.avatar)

        response = self.client.get(reverse("profile-avatar"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response["Content-Type"], "image/png")
        response.close()

        response = self.client.delete(reverse("profile-avatar"))
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)

        self.user.refresh_from_db()
        self.assertFalse(self.user.avatar)
        self.assertEqual(
            self.client.get(reverse("profile-avatar")).status_code,
            status.HTTP_404_NOT_FOUND,
        )

    def test_avatar_rejects_non_image(self):
        response = self.client.post(
            reverse("profile-avatar"),
            {
                "avatar": SimpleUploadedFile(
                    "notes.txt",
                    b"not an image",
                    content_type="text/plain",
                )
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("avatar", response.data)


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    FRONTEND_URL="http://frontend.test",
)
class PasswordResetTests(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            email="alice@example.com",
            full_name="Alice Doe",
            password="StrongPass123!",
        )

    def test_forgot_password_sends_link(self):
        response = self.client.post(
            reverse("forgot-password"),
            {"email": "ALICE@example.com"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("http://frontend.test/forgot-password.html", mail.outbox[0].body)
        self.assertIn("uid=", mail.outbox[0].body)
        self.assertIn("token=", mail.outbox[0].body)

    def test_forgot_password_hides_unknown_email(self):
        response = self.client.post(
            reverse("forgot-password"),
            {"email": "nobody@example.com"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(len(mail.outbox), 0)

    def _reset_payload(self, user, token=None):
        return {
            "uid": urlsafe_base64_encode(force_bytes(user.pk)),
            "token": token or default_token_generator.make_token(user),
            "new_password": "BrandNewPass789!",
            "confirm_password": "BrandNewPass789!",
        }

    def test_reset_password_with_valid_token(self):
        response = self.client.post(
            reverse("reset-password"),
            self._reset_payload(self.user),
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("BrandNewPass789!"))

    def test_reset_password_rejects_bad_token(self):
        response = self.client.post(
            reverse("reset-password"),
            self._reset_payload(self.user, token="bad-token"),
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("StrongPass123!"))


class ContactMessageTests(APITestCase):
    def test_anonymous_can_send_contact_message(self):
        response = self.client.post(
            reverse("contact"),
            {
                "name": "Visitor",
                "email": "Visitor@Example.com",
                "subject": "Pricing question",
                "message": "Do you offer a team plan?",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        message = ContactMessage.objects.get()
        self.assertEqual(message.email, "visitor@example.com")
        self.assertIsNone(message.user)
        self.assertEqual(message.status, ContactMessage.Status.NEW)

    def test_authenticated_message_links_user(self):
        user = User.objects.create_user(
            email="alice@example.com",
            full_name="Alice Doe",
            password="StrongPass123!",
        )
        self.client.force_authenticate(user=user)

        response = self.client.post(
            reverse("contact"),
            {
                "name": "Alice Doe",
                "email": "alice@example.com",
                "subject": "Feedback",
                "message": "Great product!",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(ContactMessage.objects.get().user, user)

    def test_contact_message_validation(self):
        response = self.client.post(
            reverse("contact"),
            {
                "name": " ",
                "email": "not-an-email",
                "subject": "",
                "message": "",
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        for field in ("name", "email", "subject", "message"):
            self.assertIn(field, response.data)

    def test_only_admins_can_read_contact_inbox(self):
        user = User.objects.create_user(
            email="alice@example.com",
            full_name="Alice Doe",
            password="StrongPass123!",
        )
        ContactMessage.objects.create(
            name="Visitor",
            email="visitor@example.com",
            subject="Hello",
            message="Hi there",
        )
        self.client.force_authenticate(user=user)

        response = self.client.get(reverse("contact-message-list"))
        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

        user.role = User.Role.ADMIN
        user.save(update_fields=["role"])

        response = self.client.get(reverse("contact-message-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)

    def test_admin_can_mark_message_as_read(self):
        admin = User.objects.create_user(
            email="admin@example.com",
            full_name="Admin User",
            password="StrongPass123!",
            role=User.Role.ADMIN,
        )
        message = ContactMessage.objects.create(
            name="Visitor",
            email="visitor@example.com",
            subject="Hello",
            message="Hi there",
        )
        self.client.force_authenticate(user=admin)

        response = self.client.patch(
            reverse("contact-message-detail", args=[message.id]),
            {"status": ContactMessage.Status.READ},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        message.refresh_from_db()
        self.assertEqual(message.status, ContactMessage.Status.READ)


class UserManagerTests(APITestCase):
    def test_create_superuser_gets_admin_role(self):
        user = User.objects.create_superuser(
            email="root@example.com",
            full_name="Root User",
            password="StrongPass123!",
        )

        self.assertTrue(user.is_staff)
        self.assertTrue(user.is_superuser)
        self.assertEqual(user.role, User.Role.ADMIN)
        self.assertTrue(user.is_admin_role)
