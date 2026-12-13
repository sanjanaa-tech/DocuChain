from pathlib import Path

from django.conf import settings
from django.urls import reverse
from rest_framework import serializers

from accounts.serializers import UserSummarySerializer

from .models import ActivityLog, Document, DocumentShare, Folder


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

    class Meta:
        model = Document
        fields = (
            "id",
            "owner",
            "folder",
            "folder_name",
            "title",
            "description",
            "file",
            "file_url",
            "original_name",
            "file_size",
            "mime_type",
            "extension",
            "version",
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
        return super().create(validated_data)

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
