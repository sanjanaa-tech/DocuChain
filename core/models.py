import mimetypes
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.db import models
from django.utils import timezone


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class Folder(TimeStampedModel):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="folders",
    )
    name = models.CharField(max_length=255)
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name="children",
    )

    class Meta:
        ordering = ("name",)
        indexes = [
            models.Index(fields=("owner", "parent")),
        ]

    def __str__(self):
        return self.name


def document_upload_path(instance, filename):
    suffix = Path(filename).suffix.lower()[:20]
    owner_id = instance.owner_id or "unknown"
    now = timezone.now()
    return (
        f"documents/{owner_id}/{now:%Y/%m}/"
        f"{uuid4().hex}{suffix}"
    )


class Document(TimeStampedModel):
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="documents",
    )
    folder = models.ForeignKey(
        Folder,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="documents",
    )
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    file = models.FileField(upload_to=document_upload_path)
    original_name = models.CharField(max_length=255, blank=True, default="")
    file_size = models.PositiveBigIntegerField(default=0)
    mime_type = models.CharField(max_length=100, blank=True, default="")
    version = models.PositiveIntegerField(default=1)
    is_trashed = models.BooleanField(default=False)
    trashed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("owner", "is_trashed")),
            models.Index(fields=("folder", "is_trashed")),
        ]

    def __str__(self):
        return self.title

    @property
    def extension(self):
        return Path(self.original_name or self.file.name).suffix.lower().lstrip(".")

    def save(self, *args, **kwargs):
        if self.file and not self.original_name:
            self.original_name = Path(self.file.name).name
        if self.file and not self.mime_type:
            self.mime_type = (
                mimetypes.guess_type(self.original_name or self.file.name)[0]
                or "application/octet-stream"
            )
        super().save(*args, **kwargs)


class DocumentShare(models.Model):
    class Permission(models.TextChoices):
        VIEW = "view", "View"
        EDIT = "edit", "Edit"

    document = models.ForeignKey(
        Document,
        on_delete=models.CASCADE,
        related_name="shares",
    )
    shared_with = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="shared_documents",
    )
    shared_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        related_name="shares_created",
    )
    permission = models.CharField(
        max_length=10,
        choices=Permission.choices,
        default=Permission.VIEW,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        constraints = [
            models.UniqueConstraint(
                fields=("document", "shared_with"),
                name="unique_document_share",
            )
        ]

    def __str__(self):
        return f"{self.document} -> {self.shared_with} ({self.permission})"


class ActivityLog(models.Model):
    class Action(models.TextChoices):
        DOCUMENT_UPLOADED = "document_uploaded", "Document uploaded"
        DOCUMENT_UPDATED = "document_updated", "Document updated"
        DOCUMENT_TRASHED = "document_trashed", "Document moved to trash"
        DOCUMENT_RESTORED = "document_restored", "Document restored"
        DOCUMENT_DELETED = "document_deleted", "Document permanently deleted"
        DOCUMENT_DOWNLOADED = "document_downloaded", "Document downloaded"
        DOCUMENT_SHARED = "document_shared", "Document shared"
        SHARE_REMOVED = "share_removed", "Share removed"
        FOLDER_CREATED = "folder_created", "Folder created"
        FOLDER_UPDATED = "folder_updated", "Folder updated"
        FOLDER_DELETED = "folder_deleted", "Folder deleted"

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="activities",
    )
    action = models.CharField(max_length=30, choices=Action.choices)
    document = models.ForeignKey(
        Document,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="activities",
    )
    folder = models.ForeignKey(
        Folder,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="activities",
    )
    description = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("user", "created_at")),
        ]

    def __str__(self):
        return f"{self.user} - {self.action}"


def log_activity(user, action, *, document=None, folder=None, description=""):
    return ActivityLog.objects.create(
        user=user,
        action=action,
        document=document,
        folder=folder,
        description=description[:255],
    )
