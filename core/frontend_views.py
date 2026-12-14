"""Frontend compatibility endpoints.

The static frontend in ``GitHub/DocuChain/Frontend`` calls a small set of
no-trailing-slash URLs and expects flatter response shapes than the canonical
DRF API (see ``Frontend/js/api.js`` and ``Frontend/DASHBOARD-API.md``).

These thin adapters reuse the existing models, permission rules and hashing
workflow. They do not replace the canonical endpoints; both stay available.
"""

from django.contrib.auth import logout as django_logout
from django.core.paginator import EmptyPage, PageNotAnInteger, Paginator
from django.db.models import Q, OuterRef, Subquery
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import (
    ActivityLog,
    Document,
    DocumentShare,
    Notification,
    VerificationRecord,
    log_activity,
)
from .permissions import IsDocumentAccess, IsDocumentVerificationAccess
from .serializers import (
    DashboardActivitySerializer,
    DashboardDocumentSerializer,
    DashboardNotificationSerializer,
    DashboardVerificationSerializer,
    VerifyDocumentSerializer,
    dashboard_status_for_document,
)
from .verification import verify_document


def _owned_documents(user):
    """Active documents owned by ``user`` with the latest check annotated."""

    latest = VerificationRecord.objects.filter(
        document=OuterRef("pk"),
        source=VerificationRecord.Source.STORED_FILE,
    ).order_by("-created_at")

    return (
        Document.objects.filter(owner=user, is_trashed=False)
        .select_related("owner", "folder")
        .annotate(
            latest_verification_status=Subquery(latest.values("status")[:1]),
            latest_verification_expected_hash=Subquery(
                latest.values("expected_hash")[:1]
            ),
        )
        .order_by("-created_at")
    )


def _status_counts(user):
    counts = {
        "total": 0,
        "verified": 0,
        "pending": 0,
        "rejected": 0,
    }

    for document in _owned_documents(user):
        counts["total"] += 1
        counts[dashboard_status_for_document(document)] += 1

    return counts


def _page_number(value, default=1):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return max(1, number)


def _page_size(value, default=20):
    try:
        number = int(value)
    except (TypeError, ValueError):
        return default
    return min(max(1, number), 100)


class FrontendMeView(APIView):
    """``GET /api/me`` -> ``{name, email, workspace}`` plus profile extras."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        return Response(
            {
                "id": user.pk,
                "name": user.full_name or user.email,
                "full_name": user.full_name,
                "email": user.email,
                "workspace": user.organization or "Personal workspace",
                "role": user.role,
            }
        )


class FrontendLogoutView(APIView):
    """``POST /api/auth/logout`` -> 204 after clearing session and token."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        if isinstance(request.auth, Token):
            request.auth.delete()
        django_logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class FrontendDocumentListView(APIView):
    """``GET /api/documents`` and ``POST /api/documents``."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        queryset = _owned_documents(request.user)

        search = (request.query_params.get("search") or "").strip()
        if search:
            queryset = queryset.filter(
                Q(title__icontains=search)
                | Q(description__icontains=search)
                | Q(original_name__icontains=search)
            )

        wanted_status = (
            request.query_params.get("status") or "all"
        ).strip().lower()

        documents = list(queryset)
        if wanted_status in {"verified", "pending", "rejected"}:
            documents = [
                document
                for document in documents
                if dashboard_status_for_document(document) == wanted_status
            ]
        elif wanted_status not in {"", "all"}:
            return Response(
                {
                    "detail": (
                        "Use status=all, verified, pending or rejected."
                    )
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        page_number = _page_number(request.query_params.get("page"))
        page_size = _page_size(request.query_params.get("page_size"))
        paginator = Paginator(documents, page_size)

        try:
            page = paginator.page(page_number)
        except PageNotAnInteger:
            page = paginator.page(1)
        except EmptyPage:
            page = paginator.page(paginator.num_pages or 1)

        serializer = DashboardDocumentSerializer(
            page.object_list,
            many=True,
            context={"request": request},
        )
        return Response(
            {
                "items": serializer.data,
                "total": paginator.count,
                "page": page.number,
                "page_size": page_size,
            }
        )

    def post(self, request):
        serializer = DashboardDocumentSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        document = serializer.save(owner=request.user)

        log_activity(
            request.user,
            ActivityLog.Action.DOCUMENT_UPLOADED,
            document=document,
            description=f'Uploaded "{document.title}"',
        )

        return Response(
            DashboardDocumentSerializer(
                document,
                context={"request": request},
            ).data,
            status=status.HTTP_201_CREATED,
        )


class FrontendDocumentStatsView(APIView):
    """``GET /api/documents/stats`` -> ``{total, verified, pending, shared}``."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        counts = _status_counts(request.user)
        shared_by_me = (
            DocumentShare.objects.filter(
                shared_by=request.user,
                document__is_trashed=False,
            )
            .values("document")
            .distinct()
            .count()
        )
        shared_with_me = DocumentShare.objects.filter(
            shared_with=request.user,
            document__is_trashed=False,
        ).count()

        return Response(
            {
                "total": counts["total"],
                "verified": counts["verified"],
                "pending": counts["pending"],
                "rejected": counts["rejected"],
                "shared": shared_by_me,
                "shared_by_me": shared_by_me,
                "shared_with_me": shared_with_me,
            }
        )


def _accessible_documents(user):
    return (
        Document.objects.filter(
            Q(owner=user) | Q(shares__shared_with=user)
        )
        .select_related("owner", "folder")
        .distinct()
    )


class FrontendDocumentDetailView(APIView):
    """``GET /api/documents/<id>`` for document-details.html."""

    permission_classes = [IsAuthenticated, IsDocumentAccess]

    def get(self, request, pk):
        document = get_object_or_404(_accessible_documents(request.user), pk=pk)
        self.check_object_permissions(request, document)
        return Response(
            DashboardDocumentSerializer(
                document,
                context={"request": request},
            ).data
        )


class FrontendDocumentVerifyView(APIView):
    """``POST /api/documents/<id>/verify`` used by verify.html."""

    permission_classes = [IsAuthenticated, IsDocumentVerificationAccess]

    def post(self, request, pk):
        document = get_object_or_404(_accessible_documents(request.user), pk=pk)
        self.check_object_permissions(request, document)

        serializer = VerifyDocumentSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        record = verify_document(
            document,
            user=request.user,
            uploaded_file=serializer.validated_data.get("file"),
            note=serializer.validated_data.get("note", ""),
        )
        return Response(DashboardVerificationSerializer(record).data)


class FrontendVerificationHistoryView(APIView):
    """``GET /api/verifications`` for verification-history.html."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        queryset = (
            VerificationRecord.objects.filter(
                Q(document__owner=request.user)
                | Q(document__shares__shared_with=request.user)
            )
            .select_related("document", "requested_by")
            .distinct()
            .order_by("-created_at")
        )

        document = request.query_params.get("document")
        if document:
            queryset = queryset.filter(document_id=document)

        status_filter = request.query_params.get("status")
        if status_filter in VerificationRecord.Status.values:
            queryset = queryset.filter(status=status_filter)

        page_number = _page_number(request.query_params.get("page"))
        page_size = _page_size(request.query_params.get("page_size"))
        paginator = Paginator(queryset, page_size)

        try:
            page = paginator.page(page_number)
        except PageNotAnInteger:
            page = paginator.page(1)
        except EmptyPage:
            page = paginator.page(paginator.num_pages or 1)

        return Response(
            {
                "items": DashboardVerificationSerializer(
                    page.object_list,
                    many=True,
                ).data,
                "total": paginator.count,
                "page": page.number,
                "page_size": page_size,
            }
        )


class FrontendNotificationListView(APIView):
    """``GET /api/notifications`` -> plain array for the dashboard popover."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        queryset = (
            Notification.objects.filter(user=request.user)
            .select_related("document")
            .order_by("-created_at")[:50]
        )
        return Response(
            DashboardNotificationSerializer(queryset, many=True).data
        )


class FrontendNotificationReadView(APIView):
    """``POST /api/notifications/read`` marks every notification read."""

    permission_classes = [IsAuthenticated]

    def post(self, request):
        Notification.objects.filter(
            user=request.user,
            is_read=False,
        ).update(is_read=True, read_at=timezone.now())
        return Response(status=status.HTTP_204_NO_CONTENT)


class FrontendActivityListView(APIView):
    """``GET /api/activity`` -> plain array for the activity panel."""

    permission_classes = [IsAuthenticated]

    def get(self, request):
        queryset = (
            ActivityLog.objects.filter(
                Q(user=request.user) | Q(document__owner=request.user)
            )
            .select_related("user", "document", "folder")
            .order_by("-created_at")[:20]
        )
        return Response(
            DashboardActivitySerializer(queryset, many=True).data
        )
