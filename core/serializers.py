from pathlib import Path

from django.conf import settings
from django.urls import reverse
from rest_framework import serializers

from accounts.serializers import UserSummarySerializer

from .hashing import sha256_of_stored_file
from .models import (
    ActivityLog,
    Document,
    DocumentShare,
    Folder,
    Notification,
    VerificationRecord,
)


class FolderSerializer(serializers.ModelSerializer):
    document_count = serializers.SerializerMethodField()
    children_count = serializers.SerializerMethodField()
    parent_name = serializers.CharField(source="parent.name", read_only=True)
    parent = serializers.PrimaryKeyRelatedField(
        queryset=Folder.objects.all(),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = Folder
        fields = (
            "id",
            "name",
            "parent",
            "parent_name",
            "document_count",
            "children_count",
            "created_at",
            "updated_at",
        )
        read_only_fields = ("id", "created_at", "updated_at")

    def get_document_count(self, obj):
        return obj.documents.filter(is_trashed=False).count()

    def get_children_count(self, obj):
        return obj.children.count()

    def validate(self, attrs):
        request = self.context["request"]
        user = request.user
        name = attrs.get("name", getattr(self.instance, "name", "")).strip()
        parent = attrs.get("parent", getattr(self.instance, "parent", None))

        if not name:
            raise serializers.ValidationError({"name": "Folder name cannot be empty."})

        if not parent and "parent" in attrs:
            parent = None

        if parent and parent.owner_id != user.id:
            raise serializers.ValidationError(
                {"parent": "You can only use your own folders as a parent."}
            )

        if self.instance:
            if parent and parent.pk == self.instance.pk:
                raise serializers.ValidationError(
                    {"parent": "A folder cannot be its own parent."}
                )

            current = parent
            while current:
                if current.pk == self.instance.pk:
                    raise serializers.ValidationError(
                        {"parent": "This move would create a folder loop."}
                    )
                current = current.parent

        duplicate = Folder.objects.filter(
            owner=user,
            parent=parent,
            name__iexact=name,
        )
        if self.instance:
            duplicate = duplicate.exclude(pk=self.instance.pk)
        if duplicate.exists():
            raise serializers.ValidationError(
                {"name": "A folder with this name already exists here."}
            )

        attrs["name"] = name
        return attrs


class DocumentSerializer(serializers.ModelSerializer):
    owner = UserSummarySerializer(read_only=True)
    folder = serializers.PrimaryKeyRelatedField(
        queryset=Folder.objects.all(),
        required=False,
        allow_null=True,
    )
    folder_name = serializers.CharField(source="folder.name", read_only=True)
    file = serializers.FileField(write_only=True, required=False)
    file_url = serializers.SerializerMethodField()
    extension = serializers.CharField(read_only=True)
    permission = serializers.SerializerMethodField()
    shares_count = serializers.SerializerMethodField()
    title = serializers.CharField(required=False, allow_blank=True)
    category_label = serializers.CharField(
        source="get_category_display",
        read_only=True,
    )

    class Meta:
        model = Document
        fields = (
            "id",
            "owner",
            "folder",
            "folder_name",
            "title",
            "description",
            "category",
            "category_label",
            "reference",
            "file",
            "file_url",
            "original_name",
            "file_size",
            "mime_type",
            "extension",
            "version",
            "sha256",
            "permission",
            "shares_count",
            "is_trashed",
            "trashed_at",
            "created_at",
            "updated_at",
        )
        read_only_fields = (
            "id",
            "owner",
            "folder_name",
            "file_url",
            "original_name",
            "file_size",
            "mime_type",
            "extension",
            "version",
            "sha256",
            "permission",
            "shares_count",
            "is_trashed",
            "trashed_at",
            "created_at",
            "updated_at",
        )

    def get_file_url(self, obj):
        if not obj.file:
            return None
        # Files are served through the authenticated download endpoint
        # instead of exposing the media directory directly.
        path = reverse("document-download", kwargs={"pk": obj.pk})
        request = self.context.get("request")
        return request.build_absolute_uri(path) if request else path

    def get_permission(self, obj):
        request = self.context.get("request")
        if not request or not request.user.is_authenticated:
            return None
        if obj.owner_id == request.user.id:
            return "owner"
        share = obj.shares.filter(shared_with=request.user).first()
        return share.permission if share else None

    def get_shares_count(self, obj):
        return obj.shares.count()

    def validate_file(self, value):
        if value.size == 0:
            raise serializers.ValidationError("The uploaded file is empty.")
        if value.size > settings.MAX_DOCUMENT_UPLOAD_SIZE:
            limit_mb = settings.MAX_DOCUMENT_UPLOAD_SIZE // (1024 * 1024)
            raise serializers.ValidationError(
                f"File is too large. The maximum size is {limit_mb} MB."
            )
        return value

    def validate(self, attrs):
        request = self.context["request"]
        folder = attrs.get("folder")
        file = attrs.get("file")
        title = attrs.get("title")

        if folder and folder.owner_id != request.user.id:
            raise serializers.ValidationError(
                {"folder": "You can only store documents in your own folders."}
            )

        # A shared editor may update the file/title, but only the owner can
        # move the document between folders.
        if (
            self.instance
            and self.instance.owner_id != request.user.id
            and "folder" in attrs
            and attrs["folder"] != self.instance.folder
        ):
            raise serializers.ValidationError(
                {"folder": "Only the owner can move this document."}
            )

        if not self.instance and not file:
            raise serializers.ValidationError({"file": "A file is required."})

        if self.instance and "title" in attrs and not title.strip():
            raise serializers.ValidationError({"title": "Title cannot be blank."})

        if not title and file:
            attrs["title"] = Path(file.name).stem[:255]

        if not self.instance and not attrs.get("title"):
            raise serializers.ValidationError({"title": "A title is required."})

        return attrs

    def create(self, validated_data):
        file = validated_data.get("file")
        if file:
            validated_data["original_name"] = Path(file.name).name[:255]
            validated_data["file_size"] = file.size
            validated_data["mime_type"] = (
                getattr(file, "content_type", None)
                or "application/octet-stream"
            )
        document = super().create(validated_data)
        fingerprint = sha256_of_stored_file(document.file)
        if fingerprint:
            document.sha256 = fingerprint
            document.save(update_fields=["sha256"])
        return document

    def update(self, instance, validated_data):
        old_file = instance.file if instance.file else None
        file = validated_data.get("file")
        if file:
            validated_data["version"] = instance.version + 1
            validated_data["original_name"] = Path(file.name).name[:255]
            validated_data["file_size"] = file.size
            validated_data["mime_type"] = (
                getattr(file, "content_type", None)
                or "application/octet-stream"
            )

        document = super().update(instance, validated_data)

        if file:
            fingerprint = sha256_of_stored_file(document.file)
            if fingerprint:
                document.sha256 = fingerprint
                document.save(update_fields=["sha256"])

        if file and old_file and old_file.name != document.file.name:
            old_file.delete(save=False)

        return document


class DocumentShareSerializer(serializers.ModelSerializer):
    user = UserSummarySerializer(source="shared_with", read_only=True)
    shared_by = UserSummarySerializer(read_only=True)

    class Meta:
        model = DocumentShare
        fields = ("id", "user", "shared_by", "permission", "created_at")
        read_only_fields = fields


class ActivityLogSerializer(serializers.ModelSerializer):
    user = UserSummarySerializer(read_only=True)
    document_title = serializers.SerializerMethodField()
    folder_name = serializers.SerializerMethodField()
    action_label = serializers.CharField(source="get_action_display", read_only=True)

    class Meta:
        model = ActivityLog
        fields = (
            "id",
            "user",
            "action",
            "action_label",
            "document",
            "document_title",
            "folder",
            "folder_name",
            "description",
            "created_at",
        )
        read_only_fields = fields

    def get_document_title(self, obj):
        return obj.document.title if obj.document else None

    def get_folder_name(self, obj):
        return obj.folder.name if obj.folder else None


class VerifyDocumentSerializer(serializers.Serializer):
    """Optional file for comparing an external copy against the document."""

    file = serializers.FileField(required=False, allow_null=True)
    note = serializers.CharField(
        required=False,
        allow_blank=True,
        max_length=255,
        default="",
    )

    def validate_file(self, value):
        if value is None:
            return value

        if value.size == 0:
            raise serializers.ValidationError("The uploaded file is empty.")

        if value.size > settings.MAX_DOCUMENT_UPLOAD_SIZE:
            limit_mb = settings.MAX_DOCUMENT_UPLOAD_SIZE // (1024 * 1024)
            raise serializers.ValidationError(
                f"File is too large. The maximum size is {limit_mb} MB."
            )
        return value


class VerificationRecordSerializer(serializers.ModelSerializer):
    requested_by = UserSummarySerializer(read_only=True)
    document_title = serializers.SerializerMethodField()
    status_label = serializers.CharField(
        source="get_status_display",
        read_only=True,
    )
    source_label = serializers.CharField(
        source="get_source_display",
        read_only=True,
    )

    class Meta:
        model = VerificationRecord
        fields = (
            "id",
            "document",
            "document_title",
            "requested_by",
            "status",
            "status_label",
            "source",
            "source_label",
            "expected_hash",
            "actual_hash",
            "file_name",
            "note",
            "blockchain_tx_hash",
            "created_at",
        )
        read_only_fields = fields

    def get_document_title(self, obj):
        return obj.document.title if obj.document else None


class NotificationSerializer(serializers.ModelSerializer):
    type_label = serializers.CharField(
        source="get_type_display",
        read_only=True,
    )
    document_title = serializers.SerializerMethodField()

    class Meta:
        model = Notification
        fields = (
            "id",
            "type",
            "type_label",
            "title",
            "message",
            "document",
            "document_title",
            "is_read",
            "read_at",
            "created_at",
        )
        read_only_fields = (
            "id",
            "type",
            "type_label",
            "title",
            "message",
            "document",
            "document_title",
            "read_at",
            "created_at",
        )

    def get_document_title(self, obj):
        return obj.document.title if obj.document else None


# ---------------------------------------------------------------------------
# Frontend compatibility serializers
#
# The static frontend in GitHub/DocuChain/Frontend uses a slightly different
# vocabulary ("name", "size", "status", "read", ...) than the core API. These
# serializers add that vocabulary without changing the canonical serializers
# above, so the existing API and tests keep working.
# ---------------------------------------------------------------------------


def format_file_size(value):
    """Return a human readable file size such as ``2.4 MB``."""

    try:
        size = float(value or 0)
    except (TypeError, ValueError):
        return ""

    if size <= 0:
        return ""

    units = ("B", "KB", "MB", "GB", "TB")
    index = 0
    while size >= 1024 and index < len(units) - 1:
        size /= 1024.0
        index += 1

    if index == 0:
        return f"{int(size)} B"
    return f"{size:.1f} {units[index]}"


def dashboard_status_for_document(obj):
    """Map the latest stored-file verification to the dashboard vocabulary.

    ``verified`` means the stored bytes still match the fingerprint.
    ``rejected`` means the latest stored-file check found a mismatch or a
    missing file. Everything else (never checked, or the file was replaced
    after the last check) is ``pending``.
    """

    has_annotation = hasattr(obj, "latest_verification_status")
    status = getattr(obj, "latest_verification_status", None)
    expected = getattr(obj, "latest_verification_expected_hash", None)

    if not has_annotation:
        record = (
            obj.verifications.filter(
                source=VerificationRecord.Source.STORED_FILE
            )
            .order_by("-created_at")
            .first()
        )
        status = record.status if record else None
        expected = record.expected_hash if record else None

    if status == VerificationRecord.Status.VERIFIED:
        if not expected or expected == obj.sha256:
            return "verified"

    if status in (
        VerificationRecord.Status.TAMPERED,
        VerificationRecord.Status.MISSING,
    ):
        return "rejected"

    return "pending"


class DashboardDocumentSerializer(DocumentSerializer):
    """Document shape consumed by dashboard/upload/my-documents pages."""

    ALLOWED_EXTENSIONS = {"pdf", "png", "jpg", "jpeg"}
    ALLOWED_CONTENT_TYPES = {
        "",
        "application/octet-stream",
        "application/pdf",
        "image/png",
        "image/jpeg",
    }

    name = serializers.SerializerMethodField()
    file_type = serializers.CharField(source="extension", read_only=True)
    size = serializers.IntegerField(source="file_size", read_only=True)
    size_label = serializers.SerializerMethodField()
    status = serializers.SerializerMethodField()
    uploaded_at = serializers.DateTimeField(
        source="created_at",
        read_only=True,
        format="iso-8601",
    )
    detail_url = serializers.SerializerMethodField()
    download_url = serializers.SerializerMethodField()

    class Meta(DocumentSerializer.Meta):
        fields = DocumentSerializer.Meta.fields + (
            "name",
            "file_type",
            "size",
            "size_label",
            "status",
            "uploaded_at",
            "detail_url",
            "download_url",
        )
        read_only_fields = DocumentSerializer.Meta.read_only_fields + (
            "name",
            "file_type",
            "size",
            "size_label",
            "status",
            "uploaded_at",
            "detail_url",
            "download_url",
        )

    def get_name(self, obj):
        return (
            obj.title
            or obj.original_name
            or Path(obj.file.name).name
            or "Untitled document"
        )

    def get_size_label(self, obj):
        return format_file_size(obj.file_size)

    def get_status(self, obj):
        return dashboard_status_for_document(obj)

    def get_detail_url(self, obj):
        return f"document-details.html?id={obj.pk}"

    def get_download_url(self, obj):
        if not obj.file:
            return None
        path = reverse("document-download", kwargs={"pk": obj.pk})
        request = self.context.get("request")
        return request.build_absolute_uri(path) if request else path

    def validate_file(self, value):
        value = super().validate_file(value)
        extension = Path(value.name).suffix.lower().lstrip(".")
        if extension not in self.ALLOWED_EXTENSIONS:
            raise serializers.ValidationError(
                "Upload a PDF, PNG or JPG file."
            )

        content_type = (getattr(value, "content_type", "") or "").lower()
        if content_type not in self.ALLOWED_CONTENT_TYPES:
            raise serializers.ValidationError(
                "That file type is not supported."
            )

        limit = getattr(
            settings,
            "FRONTEND_MAX_DOCUMENT_UPLOAD_SIZE",
            10 * 1024 * 1024,
        )
        if value.size > limit:
            limit_mb = limit // (1024 * 1024)
            raise serializers.ValidationError(
                f"File is too large. The maximum size is {limit_mb} MB."
            )

        return value

    def validate(self, attrs):
        attrs = super().validate(attrs)

        category = attrs.get("category")
        if not self.instance and not category:
            attrs["category"] = Document.Category.OTHER

        if category and category not in Document.Category.values:
            raise serializers.ValidationError(
                {"category": "Choose a valid document type."}
            )

        return attrs


class DashboardNotificationSerializer(NotificationSerializer):
    """Notification shape consumed by the dashboard popover."""

    TYPE_MAP = {
        Notification.Type.VERIFICATION_PASSED: "verified",
        Notification.Type.VERIFICATION_FAILED: "rejected",
        Notification.Type.VERIFICATION_MISSING: "rejected",
        Notification.Type.DOCUMENT_SHARED: "shared",
        Notification.Type.SYSTEM: "pending",
    }

    MESSAGE_MAP = {
        Notification.Type.VERIFICATION_PASSED: (
            "was verified successfully."
        ),
        Notification.Type.VERIFICATION_FAILED: (
            "failed verification \u2014 the hash does not match."
        ),
        Notification.Type.VERIFICATION_MISSING: (
            "could not be verified because the file is missing."
        ),
        Notification.Type.DOCUMENT_SHARED: "was shared with you.",
        Notification.Type.SYSTEM: "has a new update.",
    }

    type = serializers.SerializerMethodField()
    notification_type = serializers.CharField(source="type", read_only=True)
    document_name = serializers.SerializerMethodField()
    read = serializers.BooleanField(source="is_read", read_only=True)
    message = serializers.SerializerMethodField()
    detail = serializers.CharField(source="message", read_only=True)
    created_at = serializers.DateTimeField(
        read_only=True,
        format="iso-8601",
    )
    time_label = serializers.SerializerMethodField()

    class Meta(NotificationSerializer.Meta):
        fields = NotificationSerializer.Meta.fields + (
            "notification_type",
            "document_name",
            "read",
            "detail",
            "time_label",
        )
        read_only_fields = fields

    def get_type(self, obj):
        return self.TYPE_MAP.get(obj.type, "pending")

    def get_document_name(self, obj):
        if obj.document:
            return obj.document.title
        return "DocuChain"

    def get_message(self, obj):
        return self.MESSAGE_MAP.get(obj.type, obj.message or "has a new update.")

    def get_time_label(self, obj):
        return ""


class DashboardActivitySerializer(ActivityLogSerializer):
    """Activity shape consumed by the dashboard activity panel."""

    TYPE_MAP = {
        ActivityLog.Action.DOCUMENT_VERIFIED: "verified",
        ActivityLog.Action.DOCUMENT_TAMPERED: "rejected",
        ActivityLog.Action.DOCUMENT_SHARED: "shared",
        ActivityLog.Action.DOCUMENT_UPLOADED: "pending",
        ActivityLog.Action.DOCUMENT_UPDATED: "pending",
    }

    MESSAGE_MAP = {
        ActivityLog.Action.DOCUMENT_UPLOADED: (
            "was uploaded and is waiting for verification."
        ),
        ActivityLog.Action.DOCUMENT_UPDATED: "was updated.",
        ActivityLog.Action.DOCUMENT_VERIFIED: (
            "was verified \u2014 the SHA-256 fingerprint matches."
        ),
        ActivityLog.Action.DOCUMENT_TAMPERED: (
            "failed verification \u2014 the hash does not match."
        ),
        ActivityLog.Action.DOCUMENT_SHARED: "was shared.",
        ActivityLog.Action.DOCUMENT_DOWNLOADED: "was downloaded.",
        ActivityLog.Action.DOCUMENT_TRASHED: "was moved to trash.",
        ActivityLog.Action.DOCUMENT_RESTORED: "was restored.",
        ActivityLog.Action.DOCUMENT_DELETED: "was permanently deleted.",
        ActivityLog.Action.SHARE_REMOVED: "is no longer shared with someone.",
    }

    type = serializers.SerializerMethodField()
    document_name = serializers.SerializerMethodField()
    message = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(
        read_only=True,
        format="iso-8601",
    )

    class Meta(ActivityLogSerializer.Meta):
        fields = ActivityLogSerializer.Meta.fields + (
            "type",
            "document_name",
            "message",
        )
        read_only_fields = fields

    def get_type(self, obj):
        return self.TYPE_MAP.get(obj.action, "pending")

    def get_document_name(self, obj):
        return obj.document.title if obj.document else "DocuChain"

    def get_message(self, obj):
        return self.MESSAGE_MAP.get(
            obj.action,
            obj.description or "was updated.",
        )


class DashboardVerificationSerializer(VerificationRecordSerializer):
    """Verification shape consumed by history/verify/document-details pages."""

    document_name = serializers.SerializerMethodField()
    checked_at = serializers.DateTimeField(
        source="created_at",
        read_only=True,
        format="iso-8601",
    )
    ui_status = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField(
        read_only=True,
        format="iso-8601",
    )

    class Meta(VerificationRecordSerializer.Meta):
        fields = VerificationRecordSerializer.Meta.fields + (
            "document_name",
            "checked_at",
            "ui_status",
        )
        read_only_fields = fields

    def get_document_name(self, obj):
        return obj.document.title if obj.document else None

    def get_ui_status(self, obj):
        if obj.status == VerificationRecord.Status.VERIFIED:
            return "verified"
        if obj.status in (
            VerificationRecord.Status.TAMPERED,
            VerificationRecord.Status.MISSING,
        ):
            return "rejected"
        return "pending"
