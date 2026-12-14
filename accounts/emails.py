import logging

from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.utils.encoding import force_bytes
from django.utils.http import urlsafe_base64_encode

from common.utils import build_frontend_url, send_email_safe

logger = logging.getLogger(__name__)


def send_password_reset_email(user):
    uid = urlsafe_base64_encode(force_bytes(user.pk))
    token = default_token_generator.make_token(user)
    link = build_frontend_url(
        "forgot-password.html",
        uid=uid,
        token=token,
        mode="reset",
    )
    message = (
        f"Hi {user.full_name},\n\n"
        "We received a request to reset your DocuChain password. "
        "Open the link below to choose a new password:\n\n"
        f"{link}\n\n"
        "This link will expire soon. If you did not request a password reset, "
        "you can ignore this email."
    )
    try:
        send_email_safe(
            "Reset your DocuChain password",
            message,
            [user.email],
        )
    except Exception:
        logger.exception("Could not send password reset email to %s", user.email)


def notify_contact_message(contact_message):
    subject = f"[DocuChain contact] {contact_message.subject}"
    body = (
        "New contact message\n\n"
        f"Name: {contact_message.name}\n"
        f"Email: {contact_message.email}\n"
        f"User ID: {contact_message.user_id or 'anonymous'}\n\n"
        f"{contact_message.message}"
    )
    try:
        send_email_safe(subject, body, [settings.CONTACT_EMAIL])
    except Exception:
        logger.exception("Could not send contact notification email")
