import mimetypes

from django.contrib.auth import login as django_login
from django.contrib.auth import logout as django_logout
from django.contrib.auth.models import update_last_login
from django.contrib.auth.tokens import default_token_generator
from django.db.models import Q
from django.http import FileResponse
from django.utils.encoding import force_str
from django.utils.http import urlsafe_base64_decode
from rest_framework import generics, status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.exceptions import ValidationError
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from common.permissions import IsAdminRole

from .emails import notify_contact_message, send_password_reset_email
from .models import ContactMessage, User
from .serializers import (
    AvatarUploadSerializer,
    ChangePasswordSerializer,
    ContactMessageCreateSerializer,
    ContactMessageSerializer,
    ForgotPasswordSerializer,
    LoginSerializer,
    ProfileSetupSerializer,
    RegisterSerializer,
    ResetPasswordSerializer,
    UserSerializer,
    UserSummarySerializer,
)


def auth_response(user, token, request=None):
    return {
        "token": token.key,
        "user": UserSerializer(
            user,
            context={"request": request},
        ).data,
    }


class RegisterView(generics.CreateAPIView):
    permission_classes = [AllowAny]
    serializer_class = RegisterSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        token, _ = Token.objects.get_or_create(user=user)
        return Response(
            auth_response(user, token, request),
            status=status.HTTP_201_CREATED,
        )


class LoginView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        serializer = LoginSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        token, _ = Token.objects.get_or_create(user=user)
        # Also create a Django session so the static frontend can use
        # session cookies (it never stores the DRF token in localStorage).
        django_login(request, user)
        update_last_login(None, user)
        return Response(auth_response(user, token, request))


class LogoutView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        if isinstance(request.auth, Token):
            request.auth.delete()
        django_logout(request)
        return Response({"detail": "Logged out successfully."})


class MeView(generics.RetrieveUpdateAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = UserSerializer

    def get_object(self):
        return self.request.user


class ProfileSetupView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ProfileSetupSerializer(
            request.user,
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(
            UserSerializer(user, context={"request": request}).data,
        )


class ProfileAvatarView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        user = request.user
        if not user.avatar:
            return Response(
                {"detail": "No avatar has been uploaded."},
                status=status.HTTP_404_NOT_FOUND,
            )

        content_type = (
            mimetypes.guess_type(user.avatar.name)[0]
            or "application/octet-stream"
        )
        return FileResponse(
            user.avatar.open("rb"),
            content_type=content_type,
            filename=user.avatar.name.split("/")[-1],
        )

    def post(self, request):
        serializer = AvatarUploadSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        old_avatar = request.user.avatar
        request.user.avatar = serializer.validated_data["avatar"]
        request.user.save(update_fields=["avatar"])

        if old_avatar and old_avatar.name != request.user.avatar.name:
            old_avatar.delete(save=False)

        return Response(
            UserSerializer(request.user, context={"request": request}).data,
        )

    def delete(self, request):
        if request.user.avatar:
            request.user.avatar.delete(save=False)
            request.user.avatar = None
            request.user.save(update_fields=["avatar"])

        return Response(status=status.HTTP_204_NO_CONTENT)


class ChangePasswordView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        serializer = ChangePasswordSerializer(
            data=request.data,
            context={"request": request},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response({"detail": "Password changed successfully."})


class ForgotPasswordView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        serializer = ForgotPasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = User.objects.filter(
            email__iexact=serializer.validated_data["email"],
            is_active=True,
        ).first()

        if user:
            send_password_reset_email(user)

        return Response(
            {
                "detail": (
                    "If that email is registered, "
                    "a password reset link has been sent."
                )
            }
        )


class ResetPasswordView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    def post(self, request):
        uid = request.data.get("uid")
        token = request.data.get("token")

        if not uid or not token:
            raise ValidationError(
                {"detail": "uid and token are required."}
            )

        try:
            user_id = force_str(urlsafe_base64_decode(uid))
            user = User.objects.get(pk=user_id, is_active=True)
        except (TypeError, ValueError, OverflowError, User.DoesNotExist):
            raise ValidationError(
                {"detail": "This password reset link is invalid."}
            )

        if not default_token_generator.check_token(user, token):
            raise ValidationError(
                {
                    "detail": (
                        "This password reset link is invalid or has expired."
                    )
                }
            )

        serializer = ResetPasswordSerializer(
            data=request.data,
            context={"user": user},
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()

        # Force a fresh login after a password reset.
        Token.objects.filter(user=user).delete()

        return Response(
            {
                "detail": (
                    "Password reset successfully. "
                    "Please log in with your new password."
                )
            }
        )


class UserSearchView(generics.ListAPIView):
    """Small user directory used by the "share document" dialog."""

    permission_classes = [IsAuthenticated]
    serializer_class = UserSummarySerializer
    pagination_class = None

    def get_queryset(self):
        query = self.request.query_params.get("search", "").strip()
        queryset = User.objects.filter(is_active=True).exclude(
            id=self.request.user.id
        )

        if not query:
            return queryset.none()

        return queryset.filter(
            Q(email__icontains=query) | Q(full_name__icontains=query)
        ).order_by("full_name", "email")[:10]


class ContactMessageCreateView(generics.CreateAPIView):
    permission_classes = [AllowAny]
    serializer_class = ContactMessageCreateSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = request.user if request.user.is_authenticated else None
        contact_message = serializer.save(user=user)
        notify_contact_message(contact_message)

        return Response(
            {
                "id": contact_message.id,
                "detail": "Message sent successfully.",
            },
            status=status.HTTP_201_CREATED,
        )


class ContactMessageViewSet(viewsets.ModelViewSet):
    """Staff-only inbox for messages submitted through the contact page."""

    queryset = ContactMessage.objects.select_related("user").all()
    serializer_class = ContactMessageSerializer
    permission_classes = [IsAuthenticated, IsAdminRole]
    http_method_names = ["get", "patch", "head", "options"]
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["name", "email", "subject", "message"]
    ordering_fields = ["created_at", "status"]
    ordering = ["-created_at"]
