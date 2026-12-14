from rest_framework.permissions import SAFE_METHODS, BasePermission

from .models import DocumentShare


class IsDocumentAccess(BasePermission):
    """Owners can do anything; shared users can view/download/edit."""

    message = "You do not have permission to access this document."

    def has_object_permission(self, request, view, obj):
        user = request.user

        if obj.owner_id == user.id:
            return True

        if request.method in SAFE_METHODS:
            return obj.shares.filter(shared_with=user).exists()

        if request.method in ("PUT", "PATCH"):
            return obj.shares.filter(
                shared_with=user,
                permission=DocumentShare.Permission.EDIT,
            ).exists()

        return False


class IsDocumentVerificationAccess(BasePermission):
    """Owner or any shared user may run a verification."""

    message = "You do not have access to verify this document."

    def has_object_permission(self, request, view, obj):
        user = request.user
        return (
            obj.owner_id == user.id
            or obj.shares.filter(shared_with=user).exists()
        )
