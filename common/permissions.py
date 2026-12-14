from rest_framework.permissions import BasePermission


def is_admin_user(user):
    """Return True for DocuChain admins, Django staff, or superusers."""

    return bool(
        user
        and user.is_authenticated
        and (
            getattr(user, "role", "") == "admin"
            or user.is_staff
            or user.is_superuser
        )
    )


class IsAdminRole(BasePermission):
    message = "Administrator access is required."

    def has_permission(self, request, view):
        return is_admin_user(request.user)


class IsOwner(BasePermission):
    message = "Only the owner can access this object."

    def has_object_permission(self, request, view, obj):
        owner = getattr(obj, "owner", None) or getattr(obj, "user", None)
        return owner == request.user


class IsOwnerOrAdmin(BasePermission):
    message = "You do not have permission to access this object."
    owner_field = "owner"

    def has_object_permission(self, request, view, obj):
        if is_admin_user(request.user):
            return True
        owner = getattr(obj, self.owner_field, None)
        return owner == request.user


class IsSelfOrAdmin(BasePermission):
    message = "You can only access your own account."

    def has_object_permission(self, request, view, obj):
        return is_admin_user(request.user) or obj == request.user
