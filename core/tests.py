import hashlib
import os
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User

from .models import (
    ActivityLog,
    Document,
    DocumentShare,
    Folder,
    Notification,
    VerificationRecord,
)

TEST_MEDIA_ROOT = tempfile.mkdtemp(prefix="docuchain-test-media-")


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
class DocumentApiTests(APITestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEST_MEDIA_ROOT, ignore_errors=True)

    def setUp(self):
        self.alice = User.objects.create_user(
            email="alice@example.com",
            full_name="Alice Doe",
            password="StrongPass123!",
        )
        self.bob = User.objects.create_user(
            email="bob@example.com",
            full_name="Bob Smith",
            password="StrongPass123!",
        )
        self.client.force_authenticate(user=self.alice)

    def upload_document(self, *, title="Quarterly report", folder=None):
        data = {
            "title": title,
            "description": "Internal report",
            "file": SimpleUploadedFile(
                "report.pdf",
                b"%PDF-1.4 test file",
                content_type="application/pdf",
            ),
        }
        if folder:
            data["folder"] = folder.id
        return self.client.post(
            reverse("document-list"),
            data,
            format="multipart",
        )

    def test_upload_and_list_document(self):
        folder = Folder.objects.create(owner=self.alice, name="Reports")

        response = self.upload_document(folder=folder)

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["title"], "Quarterly report")
        self.assertEqual(response.data["original_name"], "report.pdf")
        self.assertEqual(response.data["permission"], "owner")
        self.assertEqual(response.data["folder"], folder.id)
        self.assertTrue(
            response.data["file_url"].startswith(
                "http://testserver/api/documents/"
            )
        )
        self.assertTrue(Document.objects.filter(owner=self.alice).exists())

        response = self.client.get(reverse("document-list"))
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)

    def test_title_defaults_to_file_name(self):
        response = self.client.post(
            reverse("document-list"),
            {
                "file": SimpleUploadedFile(
                    "meeting-notes.txt",
                    b"hello",
                    content_type="text/plain",
                )
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["title"], "meeting-notes")

    def test_replacing_file_increments_version_and_removes_old_file(self):
        response = self.upload_document()
        document = Document.objects.get(id=response.data["id"])
        old_path = document.file.path
        self.assertTrue(os.path.exists(old_path))

        response = self.client.patch(
            reverse("document-detail", kwargs={"pk": document.id}),
            {
                "file": SimpleUploadedFile(
                    "report-v2.pdf",
                    b"%PDF-1.5 replacement",
                    content_type="application/pdf",
                )
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["version"], 2)
        self.assertEqual(response.data["original_name"], "report-v2.pdf")
        self.assertFalse(os.path.exists(old_path))

    def test_other_users_cannot_see_documents(self):
        document = Document.objects.create(
            owner=self.alice,
            title="Private",
            file=SimpleUploadedFile("private.txt", b"secret"),
            original_name="private.txt",
            file_size=6,
            mime_type="text/plain",
        )

        self.client.force_authenticate(user=self.bob)

        detail = self.client.get(
            reverse("document-detail", kwargs={"pk": document.id})
        )
        listing = self.client.get(reverse("document-list"))

        self.assertEqual(detail.status_code, status.HTTP_404_NOT_FOUND)
        self.assertEqual(listing.data["count"], 0)

    def test_share_document_view_then_edit(self):
        document = Document.objects.create(
            owner=self.alice,
            title="Shared plan",
            file=SimpleUploadedFile("plan.txt", b"plan"),
            original_name="plan.txt",
            file_size=4,
            mime_type="text/plain",
        )

        response = self.client.post(
            reverse("document-shares", kwargs={"pk": document.id}),
            {"email": self.bob.email, "permission": "view"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertEqual(response.data["user"]["email"], self.bob.email)

        self.client.force_authenticate(user=self.bob)

        listing = self.client.get(
            reverse("document-list"),
            {"scope": "shared"},
        )
        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        self.assertEqual(listing.data["count"], 1)
        self.assertEqual(listing.data["results"][0]["permission"], "view")

        detail = self.client.get(
            reverse("document-detail", kwargs={"pk": document.id})
        )
        self.assertEqual(detail.status_code, status.HTTP_200_OK)

        update = self.client.patch(
            reverse("document-detail", kwargs={"pk": document.id}),
            {"title": "Renamed by viewer"},
            format="json",
        )
        self.assertEqual(update.status_code, status.HTTP_403_FORBIDDEN)

        self.client.force_authenticate(user=self.alice)
        update_share = self.client.post(
            reverse("document-shares", kwargs={"pk": document.id}),
            {"email": self.bob.email, "permission": "edit"},
            format="json",
        )
        self.assertEqual(update_share.status_code, status.HTTP_200_OK)

        self.client.force_authenticate(user=self.bob)
        update = self.client.patch(
            reverse("document-detail", kwargs={"pk": document.id}),
            {"title": "Renamed by editor"},
            format="json",
        )
        self.assertEqual(update.status_code, status.HTTP_200_OK)
        document.refresh_from_db()
        self.assertEqual(document.title, "Renamed by editor")

    def test_download_document(self):
        document = Document.objects.create(
            owner=self.alice,
            title="Download me",
            file=SimpleUploadedFile("download.txt", b"file contents"),
            original_name="download.txt",
            file_size=13,
            mime_type="text/plain",
        )

        response = self.client.get(
            reverse("document-download", kwargs={"pk": document.id})
        )
        content = b"".join(response.streaming_content)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(content, b"file contents")
        self.assertTrue(
            ActivityLog.objects.filter(
                action=ActivityLog.Action.DOCUMENT_DOWNLOADED,
                document=document,
            ).exists()
        )

    def test_trash_restore_and_purge(self):
        document = Document.objects.create(
            owner=self.alice,
            title="Temporary",
            file=SimpleUploadedFile("temp.txt", b"temp"),
            original_name="temp.txt",
            file_size=4,
            mime_type="text/plain",
        )

        response = self.client.delete(
            reverse("document-detail", kwargs={"pk": document.id})
        )
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        document.refresh_from_db()
        self.assertTrue(document.is_trashed)

        self.assertEqual(self.client.get(reverse("document-list")).data["count"], 0)
        trashed = self.client.get(reverse("document-list"), {"trashed": "true"})
        self.assertEqual(trashed.data["count"], 1)

        response = self.client.post(
            reverse("document-restore", kwargs={"pk": document.id})
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        document.refresh_from_db()
        self.assertFalse(document.is_trashed)

        self.client.delete(reverse("document-detail", kwargs={"pk": document.id}))
        response = self.client.delete(
            reverse("document-purge", kwargs={"pk": document.id})
        )
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(Document.objects.filter(id=document.id).exists())

    def test_stats(self):
        Document.objects.create(
            owner=self.alice,
            title="One",
            file=SimpleUploadedFile("one.txt", b"one"),
            original_name="one.txt",
            file_size=3,
            mime_type="text/plain",
        )
        Folder.objects.create(owner=self.alice, name="Work")
        DocumentShare.objects.create(
            document=Document.objects.create(
                owner=self.bob,
                title="Bob's doc",
                file=SimpleUploadedFile("bob.txt", b"bob"),
                original_name="bob.txt",
                file_size=3,
                mime_type="text/plain",
            ),
            shared_with=self.alice,
            shared_by=self.bob,
        )

        response = self.client.get(reverse("document-stats"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["documents"], 1)
        self.assertEqual(response.data["folders"], 1)
        self.assertEqual(response.data["shared_with_me"], 1)
        self.assertEqual(response.data["storage_used"], 3)
        self.assertEqual(len(response.data["recent_documents"]), 1)


@override_settings(MEDIA_ROOT=TEST_MEDIA_ROOT)
class FolderApiTests(APITestCase):
    def setUp(self):
        self.alice = User.objects.create_user(
            email="alice@example.com",
            full_name="Alice Doe",
            password="StrongPass123!",
        )
        self.bob = User.objects.create_user(
            email="bob@example.com",
            full_name="Bob Smith",
            password="StrongPass123!",
        )
        self.client.force_authenticate(user=self.alice)

    def test_folder_crud_and_isolation(self):
        response = self.client.post(
            reverse("folder-list"),
            {"name": "Reports"},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        folder_id = response.data["id"]

        duplicate = self.client.post(
            reverse("folder-list"),
            {"name": "reports"},
            format="json",
        )
        self.assertEqual(duplicate.status_code, status.HTTP_400_BAD_REQUEST)

        self.client.force_authenticate(user=self.bob)
        listing = self.client.get(reverse("folder-list"))
        detail = self.client.get(
            reverse("folder-detail", kwargs={"pk": folder_id})
        )
        self.assertEqual(listing.data["count"], 0)
        self.assertEqual(detail.status_code, status.HTTP_404_NOT_FOUND)

    def test_cannot_create_folder_inside_someone_elses_folder(self):
        folder = Folder.objects.create(owner=self.bob, name="Bob's folder")

        response = self.client.post(
            reverse("folder-list"),
            {"name": "Sneaky", "parent": folder.id},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("parent", response.data)

    def test_folder_with_documents_cannot_be_deleted(self):
        folder = Folder.objects.create(owner=self.alice, name="Reports")
        Document.objects.create(
            owner=self.alice,
            folder=folder,
            title="Report",
            file=SimpleUploadedFile("report.txt", b"report"),
            original_name="report.txt",
            file_size=6,
            mime_type="text/plain",
        )

        response = self.client.delete(
            reverse("folder-detail", kwargs={"pk": folder.id})
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(Folder.objects.filter(id=folder.id).exists())


class IsolatedMediaMixin:
    @classmethod
    def setUpClass(cls):
        cls._media_root = tempfile.mkdtemp(prefix="docuchain-b-media-")
        cls._media_override = override_settings(MEDIA_ROOT=cls._media_root)
        cls._media_override.enable()
        super().setUpClass()

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        cls._media_override.disable()
        shutil.rmtree(cls._media_root, ignore_errors=True)


class DocumentVerificationTests(IsolatedMediaMixin, APITestCase):
    CONTENT = b"%PDF-1.4 test file"

    def setUp(self):
        self.alice = User.objects.create_user(
            email="alice@example.com",
            full_name="Alice Doe",
            password="StrongPass123!",
        )
        self.bob = User.objects.create_user(
            email="bob@example.com",
            full_name="Bob Smith",
            password="StrongPass123!",
        )
        self.client.force_authenticate(user=self.alice)

    def upload(self, content=CONTENT, name="report.pdf"):
        response = self.client.post(
            reverse("document-list"),
            {
                "title": "Quarterly report",
                "file": SimpleUploadedFile(
                    name,
                    content,
                    content_type="application/pdf",
                ),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        return Document.objects.get(id=response.data["id"])

    def verify(self, document, **data):
        fmt = "multipart" if "file" in data else "json"
        return self.client.post(
            reverse("document-verify", kwargs={"pk": document.id}),
            data,
            format=fmt,
        )

    def test_upload_stores_sha256(self):
        expected = hashlib.sha256(self.CONTENT).hexdigest()

        document = self.upload()

        self.assertEqual(document.sha256, expected)
        detail = self.client.get(
            reverse("document-detail", kwargs={"pk": document.id})
        )
        self.assertEqual(detail.data["sha256"], expected)

    def test_replacing_file_updates_sha256(self):
        document = self.upload()
        old_hash = document.sha256
        new_content = b"%PDF-1.5 replacement"

        response = self.client.patch(
            reverse("document-detail", kwargs={"pk": document.id}),
            {
                "file": SimpleUploadedFile(
                    "report-v2.pdf",
                    new_content,
                    content_type="application/pdf",
                )
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        document.refresh_from_db()
        self.assertEqual(
            document.sha256,
            hashlib.sha256(new_content).hexdigest(),
        )
        self.assertNotEqual(document.sha256, old_hash)

    def test_verify_stored_file_passes(self):
        document = self.upload()

        response = self.verify(document)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "verified")
        self.assertEqual(response.data["source"], "stored_file")
        self.assertEqual(response.data["actual_hash"], document.sha256)

        record = VerificationRecord.objects.get(document=document)
        self.assertEqual(record.requested_by, self.alice)
        self.assertTrue(
            Notification.objects.filter(
                user=self.alice,
                type=Notification.Type.VERIFICATION_PASSED,
            ).exists()
        )
        self.assertTrue(
            ActivityLog.objects.filter(
                user=self.alice,
                action=ActivityLog.Action.DOCUMENT_VERIFIED,
                document=document,
            ).exists()
        )

    def test_verify_detects_tampering(self):
        document = self.upload()
        tampered = b"tampered bytes"
        with open(document.file.path, "wb") as handle:
            handle.write(tampered)

        response = self.verify(document)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "tampered")
        self.assertEqual(
            response.data["actual_hash"],
            hashlib.sha256(tampered).hexdigest(),
        )
        self.assertTrue(
            Notification.objects.filter(
                user=self.alice,
                type=Notification.Type.VERIFICATION_FAILED,
            ).exists()
        )
        self.assertTrue(
            ActivityLog.objects.filter(
                user=self.alice,
                action=ActivityLog.Action.DOCUMENT_TAMPERED,
                document=document,
            ).exists()
        )

    def test_verify_missing_file(self):
        document = self.upload()
        os.remove(document.file.path)

        response = self.verify(document)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "missing")
        self.assertTrue(
            Notification.objects.filter(
                user=self.alice,
                type=Notification.Type.VERIFICATION_MISSING,
            ).exists()
        )

    def test_verify_with_matching_uploaded_copy(self):
        document = self.upload()

        response = self.verify(
            document,
            file=SimpleUploadedFile(
                "copy.pdf",
                self.CONTENT,
                content_type="application/pdf",
            ),
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "verified")
        self.assertEqual(response.data["source"], "uploaded_file")
        self.assertEqual(response.data["file_name"], "copy.pdf")

    def test_verify_with_wrong_uploaded_copy(self):
        document = self.upload()

        response = self.verify(
            document,
            file=SimpleUploadedFile(
                "copy.pdf",
                b"different bytes",
                content_type="application/pdf",
            ),
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "tampered")

    def test_legacy_document_hash_is_backfilled(self):
        document = Document.objects.create(
            owner=self.alice,
            title="Legacy",
            file=SimpleUploadedFile("legacy.txt", b"legacy bytes"),
            original_name="legacy.txt",
            file_size=12,
            mime_type="text/plain",
        )
        self.assertEqual(document.sha256, "")

        response = self.verify(document)

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], "verified")
        document.refresh_from_db()
        self.assertEqual(
            document.sha256,
            hashlib.sha256(b"legacy bytes").hexdigest(),
        )

    def test_verification_requires_authentication(self):
        document = self.upload()
        self.client.force_authenticate(user=None)

        response = self.verify(document)

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_verification_history_is_scoped_to_access(self):
        document = self.upload()
        self.verify(document)
        self.verify(document)

        history = self.client.get(reverse("verification-list"))
        self.assertEqual(history.status_code, status.HTTP_200_OK)
        self.assertEqual(history.data["count"], 2)

        self.client.force_authenticate(user=self.bob)
        self.assertEqual(
            self.client.get(reverse("verification-list")).data["count"],
            0,
        )
        self.assertEqual(
            self.client.get(
                reverse(
                    "document-verifications",
                    kwargs={"pk": document.id},
                )
            ).status_code,
            status.HTTP_404_NOT_FOUND,
        )

        self.client.force_authenticate(user=self.alice)
        self.client.post(
            reverse("document-shares", kwargs={"pk": document.id}),
            {"email": self.bob.email, "permission": "view"},
            format="json",
        )

        self.client.force_authenticate(user=self.bob)
        per_document = self.client.get(
            reverse("document-verifications", kwargs={"pk": document.id})
        )
        self.assertEqual(per_document.status_code, status.HTTP_200_OK)
        self.assertEqual(per_document.data["count"], 2)
        self.assertEqual(
            self.client.get(reverse("verification-list")).data["count"],
            2,
        )

        # Shared viewers may verify but still cannot edit the document.
        self.assertEqual(self.verify(document).status_code, status.HTTP_200_OK)
        self.assertEqual(
            self.client.patch(
                reverse("document-detail", kwargs={"pk": document.id}),
                {"title": "Renamed"},
                format="json",
            ).status_code,
            status.HTTP_403_FORBIDDEN,
        )

    def test_history_filters_by_status_and_document(self):
        document = self.upload()
        self.verify(document)
        with open(document.file.path, "wb") as handle:
            handle.write(b"tampered")
        self.verify(document)

        verified = self.client.get(
            reverse("verification-list"),
            {"status": "verified", "document": document.id},
        )
        tampered = self.client.get(
            reverse("verification-list"),
            {"status": "tampered"},
        )

        self.assertEqual(verified.data["count"], 1)
        self.assertEqual(tampered.data["count"], 1)

    def test_share_creates_notification_for_recipient(self):
        document = self.upload()

        response = self.client.post(
            reverse("document-shares", kwargs={"pk": document.id}),
            {"email": self.bob.email, "permission": "view"},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        notification = Notification.objects.get(user=self.bob)
        self.assertEqual(
            notification.type,
            Notification.Type.DOCUMENT_SHARED,
        )
        self.assertEqual(notification.document, document)
        self.assertIn("Quarterly report", notification.message)


class NotificationTests(IsolatedMediaMixin, APITestCase):
    def setUp(self):
        self.alice = User.objects.create_user(
            email="alice@example.com",
            full_name="Alice Doe",
            password="StrongPass123!",
        )
        self.bob = User.objects.create_user(
            email="bob@example.com",
            full_name="Bob Smith",
            password="StrongPass123!",
        )
        self.client.force_authenticate(user=self.alice)

    def make_notification(self, user=None, **overrides):
        data = {
            "user": user or self.alice,
            "type": Notification.Type.SYSTEM,
            "title": "System update",
            "message": "Something happened.",
        }
        data.update(overrides)
        return Notification.objects.create(**data)

    def test_list_only_returns_own_notifications(self):
        mine = self.make_notification(title="Mine")
        self.make_notification(user=self.bob, title="Bob's")

        response = self.client.get(reverse("notification-list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(response.data["results"][0]["id"], mine.id)

    def test_detail_of_another_users_notification_is_hidden(self):
        theirs = self.make_notification(user=self.bob)

        response = self.client.get(
            reverse("notification-detail", args=[theirs.id])
        )

        self.assertEqual(response.status_code, status.HTTP_404_NOT_FOUND)

    def test_unread_filter_and_count(self):
        self.make_notification(title="One")
        self.make_notification(title="Two")
        self.make_notification(title="Read", is_read=True)

        unread = self.client.get(
            reverse("notification-list"),
            {"is_read": "false"},
        )
        count = self.client.get(reverse("notification-unread-count"))

        self.assertEqual(unread.data["count"], 2)
        self.assertEqual(count.data["unread"], 2)

    def test_mark_read_sets_timestamp(self):
        notification = self.make_notification()

        response = self.client.post(
            reverse("notification-mark-read", kwargs={"pk": notification.id})
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertTrue(response.data["is_read"])
        self.assertIsNotNone(response.data["read_at"])

    def test_patch_can_toggle_read_state(self):
        notification = self.make_notification()

        response = self.client.patch(
            reverse("notification-detail", args=[notification.id]),
            {"is_read": True},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNotNone(response.data["read_at"])

        response = self.client.patch(
            reverse("notification-detail", args=[notification.id]),
            {"is_read": False},
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertIsNone(response.data["read_at"])

    def test_mark_all_read(self):
        self.make_notification(title="One")
        self.make_notification(title="Two")
        self.make_notification(title="Already", is_read=True)

        response = self.client.post(reverse("notification-mark-all-read"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["updated"], 2)
        self.assertEqual(
            Notification.objects.filter(
                user=self.alice,
                is_read=False,
            ).count(),
            0,
        )

    def test_delete_own_notification(self):
        notification = self.make_notification()

        response = self.client.delete(
            reverse("notification-detail", args=[notification.id])
        )

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.assertFalse(
            Notification.objects.filter(id=notification.id).exists()
        )


class FrontendContractTests(IsolatedMediaMixin, APITestCase):
    """The no-trailing-slash contract used by GitHub/DocuChain/Frontend."""

    CONTENT = b"%PDF-1.4 frontend contract"

    def setUp(self):
        self.alice = User.objects.create_user(
            email="frontend@example.com",
            full_name="Frontend User",
            password="StrongPass123!",
        )
        self.client.force_login(self.alice)

    def upload(self, name="frontend.pdf", content=None):
        response = self.client.post(
            reverse("frontend-document-list"),
            {
                "title": "Frontend upload",
                "category": "education",
                "reference": "REF-42",
                "description": "Uploaded through the dashboard form.",
                "file": SimpleUploadedFile(
                    name,
                    content or self.CONTENT,
                    content_type="application/pdf",
                ),
            },
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        return response, Document.objects.get(pk=response.data["id"])

    def verify(self, document):
        return self.client.post(
            reverse("document-verify", kwargs={"pk": document.id}),
            {},
            format="json",
        )

    def test_me_matches_frontend_shape(self):
        response = self.client.get(reverse("frontend-me"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["name"], "Frontend User")
        self.assertEqual(response.data["email"], "frontend@example.com")
        self.assertIn("workspace", response.data)

    def test_frontend_endpoints_require_authentication(self):
        self.client.logout()

        for url in (
            reverse("frontend-me"),
            reverse("frontend-document-list"),
            reverse("frontend-document-stats"),
            reverse("frontend-notification-list"),
            reverse("frontend-activity-list"),
        ):
            response = self.client.get(url)
            self.assertIn(
                response.status_code,
                (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
                url,
            )

    def test_upload_and_list_contract(self):
        response, document = self.upload()

        self.assertEqual(document.category, "education")
        self.assertEqual(document.reference, "REF-42")
        self.assertTrue(document.sha256)

        for field in (
            "id",
            "name",
            "file_type",
            "size",
            "size_label",
            "status",
            "uploaded_at",
            "detail_url",
        ):
            self.assertIn(field, response.data)

        self.assertEqual(response.data["name"], "Frontend upload")
        self.assertEqual(response.data["file_type"], "pdf")
        self.assertEqual(response.data["size"], len(self.CONTENT))
        self.assertEqual(response.data["status"], "pending")
        self.assertIn(f"id={document.id}", response.data["detail_url"])

        listing = self.client.get(
            reverse("frontend-document-list"),
            {"search": "frontend", "status": "all", "page": 1, "page_size": 8},
        )

        self.assertEqual(listing.status_code, status.HTTP_200_OK)
        self.assertEqual(listing.data["total"], 1)
        self.assertEqual(listing.data["page"], 1)
        self.assertEqual(listing.data["page_size"], 8)
        self.assertEqual(listing.data["items"][0]["status"], "pending")

        pending = self.client.get(
            reverse("frontend-document-list"),
            {"status": "pending"},
        )
        self.assertEqual(pending.data["total"], 1)

    def test_verified_document_and_stats(self):
        _, document = self.upload()

        verification = self.verify(document)
        self.assertEqual(verification.status_code, status.HTTP_200_OK)
        self.assertEqual(verification.data["status"], "verified")

        listing = self.client.get(
            reverse("frontend-document-list"),
            {"status": "verified"},
        )
        self.assertEqual(listing.data["total"], 1)
        self.assertEqual(listing.data["items"][0]["status"], "verified")

        stats = self.client.get(reverse("frontend-document-stats"))
        self.assertEqual(stats.data["total"], 1)
        self.assertEqual(stats.data["verified"], 1)
        self.assertEqual(stats.data["pending"], 0)
        self.assertEqual(stats.data["rejected"], 0)
        self.assertIn("shared", stats.data)

    def test_tampered_document_is_rejected(self):
        _, document = self.upload()
        self.verify(document)

        with open(document.file.path, "wb") as handle:
            handle.write(b"%PDF tampered bytes")

        verification = self.verify(document)
        self.assertEqual(verification.data["status"], "tampered")

        listing = self.client.get(
            reverse("frontend-document-list"),
            {"status": "rejected"},
        )
        self.assertEqual(listing.data["total"], 1)
        self.assertEqual(listing.data["items"][0]["status"], "rejected")

    def test_notifications_and_activity_contract(self):
        _, document = self.upload()
        self.verify(document)

        notifications = self.client.get(
            reverse("frontend-notification-list")
        )
        self.assertIsInstance(notifications.data, list)
        verified = [
            item
            for item in notifications.data
            if item["type"] == "verified"
        ]
        self.assertTrue(verified)
        self.assertEqual(verified[0]["document_name"], "Frontend upload")
        self.assertFalse(verified[0]["read"])
        self.assertEqual(
            verified[0]["message"],
            "was verified successfully.",
        )

        activity = self.client.get(reverse("frontend-activity-list"))
        self.assertIsInstance(activity.data, list)
        types = {item["type"] for item in activity.data}
        self.assertIn("verified", types)
        self.assertIn("pending", types)
        self.assertTrue(
            all("document_name" in item for item in activity.data)
        )

        marked = self.client.post(reverse("frontend-notification-read"))
        self.assertEqual(marked.status_code, status.HTTP_204_NO_CONTENT)

        refreshed = self.client.get(reverse("frontend-notification-list"))
        self.assertTrue(all(item["read"] for item in refreshed.data))

    def test_upload_rejects_unsupported_file_type(self):
        response = self.client.post(
            reverse("frontend-document-list"),
            {
                "title": "Notes",
                "category": "other",
                "file": SimpleUploadedFile(
                    "notes.txt",
                    b"plain text",
                    content_type="text/plain",
                ),
            },
            format="multipart",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("file", response.data)

    def test_logout_clears_the_session(self):
        response = self.client.post(reverse("frontend-logout"))

        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        me = self.client.get(reverse("frontend-me"))
        self.assertIn(
            me.status_code,
            (status.HTTP_401_UNAUTHORIZED, status.HTTP_403_FORBIDDEN),
        )

    def test_detail_verify_and_history_endpoints(self):
        _, document = self.upload()

        detail = self.client.get(
            reverse(
                "frontend-document-detail",
                kwargs={"pk": document.id},
            )
        )
        self.assertEqual(detail.status_code, status.HTTP_200_OK)
        self.assertEqual(detail.data["id"], document.id)
        self.assertEqual(detail.data["status"], "pending")

        verification = self.client.post(
            reverse(
                "frontend-document-verify",
                kwargs={"pk": document.id},
            ),
            {},
            format="json",
        )
        self.assertEqual(verification.status_code, status.HTTP_200_OK)
        self.assertEqual(verification.data["status"], "verified")
        self.assertEqual(verification.data["ui_status"], "verified")
        self.assertIn("checked_at", verification.data)

        history = self.client.get(
            reverse("frontend-verification-list"),
            {"document": document.id},
        )
        self.assertEqual(history.status_code, status.HTTP_200_OK)
        self.assertEqual(history.data["total"], 1)
        self.assertEqual(history.data["items"][0]["status"], "verified")
        self.assertEqual(
            history.data["items"][0]["document_name"],
            "Frontend upload",
        )
