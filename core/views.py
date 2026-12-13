from django.db.models import Q, Sum
from django.http import FileResponse
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User

from .models import (
    ActivityLog,
    Document,
    DocumentShare,
    Folder,
    log_activity,
)
from .permissions import IsDocumentAccess
from .serializers import (
    ActivityLogSerializer,
    DocumentSerializer,
    DocumentShareSerializer,
    FolderSerializer,
)


class HealthCheckView(APIView):
    permission_classes = []
    authentication_classes = []

    def get(self, request):
        return Response(
            {
                "status": "success",
                "message": "DocuChain REST API is working successfully!",
                "project": "DocuChain",
            }
        )


class FolderViewSet(viewsets.ModelViewSet):
    serializer_class = FolderSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["name"]
    ordering_fields = ["name", "created_at", "updated_at"]
    ordering = ["name"]

    def get_queryset(self):
        return (
            Folder.objects.filter(owner=self.request.user)
            .select_related("parent")
            .prefetch_related("children")
        )

    def perform_create(self, serializer):
        folder = serializer.save(owner=self.request.user)
        log_activity(
            self.request.user,
            ActivityLog.Action.FOLDER_CREATED,
            folder=folder,
            description=f'Created folder "{folder.name}"',
        )

    def perform_update(self, serializer):
        folder = serializer.save()
        log_activity(
            self.request.user,
            ActivityLog.Action.FOLDER_UPDATED,
            folder=folder,
            description=f'Updated folder "{folder.name}"',
        )

    def destroy(self, request, *args, **kwargs):
        folder = self.get_object()

        if folder.children.exists():
            return Response(
                {"detail": "Delete or move the subfolders first."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if folder.documents.exists():
            return Response(
                {"detail": "Move or permanently delete the documents first."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        log_activity(
            request.user,
            ActivityLog.Action.FOLDER_DELETED,
            folder=folder,
            description=f'Deleted folder "{folder.name}"',
        )
        folder.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class DocumentViewSet(viewsets.ModelViewSet):
    serializer_class = DocumentSerializer
    permission_classes = [IsAuthenticated, IsDocumentAccess]
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["title", "description", "original_name"]
    ordering_fields = ["title", "created_at", "updated_at", "file_size"]
    ordering = ["-created_at"]

    def get_queryset(self):
        user = self.request.user
        queryset = Document.objects.select_related("owner", "folder").filter(
            Q(owner=user) | Q(shares__shared_with=user)
        )

        if self.action in {"restore", "purge"}:
            # These actions operate on documents that are already in the trash.
            queryset = queryset.filter(owner=user, is_trashed=True)
        else:
            trashed = self.request.query_params.get("trashed", "false").lower()
            if trashed in {"1", "true", "yes"}:
                # Only the owner can see trashed documents.
                queryset = queryset.filter(owner=user, is_trashed=True)
            else:
                queryset = queryset.filter(is_trashed=False)

        scope = self.request.query_params.get("scope")
        if scope is None:
            # The main list is "my documents"; detail/actions also need to
            # resolve documents shared with the current user.
            scope = "owned" if self.action == "list" else "all"
        scope = scope.lower()

        if scope == "owned":
            queryset = queryset.filter(owner=user)
        elif scope == "shared":
            queryset = queryset.filter(shares__shared_with=user)
        elif scope != "all":
            raise ValidationError(
                {"scope": "Use one of: owned, shared, all."}
            )

        folder = self.request.query_params.get("folder")
        if folder:
            if folder.lower() in {"root", "none", "null"}:
                queryset = queryset.filter(folder__isnull=True)
            else:
                queryset = queryset.filter(folder_id=folder)

        return queryset.distinct()

    def perform_create(self, serializer):
        document = serializer.save(owner=self.request.user)
        log_activity(
            self.request.user,
            ActivityLog.Action.DOCUMENT_UPLOADED,
            document=document,
            description=f'Uploaded "{document.title}"',
        )

    def perform_update(self, serializer):
        document = serializer.save()
        log_activity(
            self.request.user,
            ActivityLog.Action.DOCUMENT_UPDATED,
            document=document,
            description=f'Updated "{document.title}"',
        )

    def destroy(self, request, *args, **kwargs):
        """DELETE moves a document to the trash. Use purge to remove it."""
        document = self.get_object()

        if not document.is_trashed:
            document.is_trashed = True
            document.trashed_at = timezone.now()
            document.save(update_fields=["is_trashed", "trashed_at", "updated_at"])
            log_activity(
                request.user,
                ActivityLog.Action.DOCUMENT_TRASHED,
                document=document,
                description=f'Moved "{document.title}" to trash',
            )

        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["post"])
    def trash(self, request, pk=None):
        document = self.get_object()
        if not document.is_trashed:
            document.is_trashed = True
            document.trashed_at = timezone.now()
            document.save(update_fields=["is_trashed", "trashed_at", "updated_at"])
            log_activity(
                request.user,
                ActivityLog.Action.DOCUMENT_TRASHED,
                document=document,
                description=f'Moved "{document.title}" to trash',
            )
        return Response(self.get_serializer(document).data)

    @action(detail=True, methods=["post"])
    def restore(self, request, pk=None):
        document = self.get_object()
        if document.is_trashed:
            document.is_trashed = False
            document.trashed_at = None
            document.save(update_fields=["is_trashed", "trashed_at", "updated_at"])
            log_activity(
                request.user,
                ActivityLog.Action.DOCUMENT_RESTORED,
                document=document,
                description=f'Restored "{document.title}"',
            )
        return Response(self.get_serializer(document).data)

    @action(detail=True, methods=["delete"])
    def purge(self, request, pk=None):
        document = self.get_object()
        if not document.is_trashed:
            raise ValidationError(
                {"detail": "Move the document to trash before deleting it permanently."}
            )

        title = document.title
        log_activity(
            request.user,
            ActivityLog.Action.DOCUMENT_DELETED,
            description=f'Permanently deleted "{title}"',
        )
        document.file.delete(save=False)
        document.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=True, methods=["get"])
    def download(self, request, pk=None):
        document = self.get_object()

        if not document.file or not document.file.storage.exists(document.file.name):
            return Response(
                {"detail": "The stored file could not be found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        log_activity(
            request.user,
            ActivityLog.Action.DOCUMENT_DOWNLOADED,
            document=document,
            description=f'Downloaded "{document.title}"',
        )

        return FileResponse(
            document.file.open("rb"),
            as_attachment=True,
            filename=document.original_name or document.file.name.split("/")[-1],
            content_type=document.mime_type or "application/octet-stream",
        )

    @action(detail=True, methods=["get", "post"], url_path="shares")
    def shares(self, request, pk=None):
        document = self.get_object()

        if document.owner_id != request.user.id:
            raise PermissionDenied("Only the owner can manage sharing.")

        if request.method == "GET":
            shares = document.shares.select_related(
                "shared_with", "shared_by"
            ).all()
            return Response(DocumentShareSerializer(shares, many=True).data)

        email = str(request.data.get("email", "")).strip().lower()
        permission = request.data.get(
            "permission",
            DocumentShare.Permission.VIEW,
        )

        if permission not in DocumentShare.Permission.values:
            raise ValidationError(
                {"permission": "Use one of: view, edit."}
            )

        if not email:
            raise ValidationError({"email": "Email is required."})

        user = User.objects.filter(email__iexact=email, is_active=True).first()
        if not user:
            raise ValidationError(
                {"email": "No active DocuChain account uses this email."}
            )

        if user.id == document.owner_id:
            raise ValidationError(
                {"email": "The document owner already has access."}
            )

        share, created = DocumentShare.objects.update_or_create(
            document=document,
            shared_with=user,
            defaults={
                "shared_by": request.user,
                "permission": permission,
            },
        )

        if created:
            log_activity(
                request.user,
                ActivityLog.Action.DOCUMENT_SHARED,
                document=document,
                description=f'Shared "{document.title}" with {user.email}',
            )

        return Response(
            DocumentShareSerializer(share).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @action(detail=True, methods=["post"], url_path="unshare")
    def unshare(self, request, pk=None):
        document = self.get_object()

        if document.owner_id != request.user.id:
            raise PermissionDenied("Only the owner can manage sharing.")

        share_id = request.data.get("share_id")
        email = str(request.data.get("email", "")).strip().lower()

        shares = document.shares.all()
        if share_id:
            shares = shares.filter(id=share_id)
        elif email:
            shares = shares.filter(shared_with__email__iexact=email)
        else:
            raise ValidationError(
                {"detail": "Provide share_id or email."}
            )

        share = shares.first()
        if not share:
            return Response(
                {"detail": "Share not found."},
                status=status.HTTP_404_NOT_FOUND,
            )

        email = share.shared_with.email
        share.delete()
        log_activity(
            request.user,
            ActivityLog.Action.SHARE_REMOVED,
            document=document,
            description=f'Removed access for {email}',
        )
        return Response(status=status.HTTP_204_NO_CONTENT)

    @action(detail=False, methods=["get"])
    def stats(self, request):
        documents = Document.objects.filter(owner=request.user)
        active = documents.filter(is_trashed=False)
        storage = active.aggregate(total=Sum("file_size"))["total"] or 0

        recent = (
            active.select_related("owner", "folder")
            .order_by("-created_at")[:5]
        )

        return Response(
            {
                "documents": active.count(),
                "folders": Folder.objects.filter(owner=request.user).count(),
                "trash": documents.filter(is_trashed=True).count(),
                "shared_with_me": DocumentShare.objects.filter(
                    shared_with=request.user,
                    document__is_trashed=False,
                ).count(),
                "shared_by_me": DocumentShare.objects.filter(
                    shared_by=request.user,
                    document__is_trashed=False,
                )
                .values("document")
                .distinct()
                .count(),
                "storage_used": storage,
                "recent_documents": self.get_serializer(recent, many=True).data,
            }
        )


class ActivityLogViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = ActivityLogSerializer
    permission_classes = [IsAuthenticated]
    filter_backends = [OrderingFilter]
    ordering_fields = ["created_at"]
    ordering = ["-created_at"]

    def get_queryset(self):
        user = self.request.user
        return (
            ActivityLog.objects.filter(
                Q(user=user) | Q(document__owner=user)
            )
            .select_related("user", "document", "folder")
            .distinct()
        )
