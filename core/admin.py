from django.contrib import admin

from .models import ActivityLog, Document, DocumentShare, Folder


@admin.register(Folder)
class FolderAdmin(admin.ModelAdmin):
    list_display = ("name", "owner", "parent", "created_at")
    list_filter = ("created_at",)
    search_fields = ("name", "owner__email", "owner__full_name")
    raw_id_fields = ("owner", "parent")


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    list_display = (
        "title",
        "owner",
        "folder",
        "file_size",
        "version",
        "is_trashed",
        "created_at",
    )
    list_filter = ("is_trashed", "mime_type", "created_at")
    search_fields = ("title", "original_name", "owner__email")
    raw_id_fields = ("owner", "folder")
    readonly_fields = ("file_size", "mime_type", "version", "trashed_at")


@admin.register(DocumentShare)
class DocumentShareAdmin(admin.ModelAdmin):
    list_display = ("document", "shared_with", "permission", "shared_by", "created_at")
    list_filter = ("permission", "created_at")
    search_fields = (
        "document__title",
        "shared_with__email",
        "shared_by__email",
    )
    raw_id_fields = ("document", "shared_with", "shared_by")


@admin.register(ActivityLog)
class ActivityLogAdmin(admin.ModelAdmin):
    list_display = ("user", "action", "document", "folder", "created_at")
    list_filter = ("action", "created_at")
    search_fields = ("user__email", "description", "document__title")
    raw_id_fields = ("user", "document", "folder")
    readonly_fields = (
        "user",
        "action",
        "document",
        "folder",
        "description",
        "created_at",
    )

    def has_add_permission(self, request):
        return False
