import os
import shutil
import tempfile

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import User

from .models import ActivityLog, Document, DocumentShare, Folder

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
