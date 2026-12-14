from urllib.parse import urlencode

from django.conf import settings
from django.core.mail import send_mail


def absolute_url(request, path):
    return request.build_absolute_uri(path) if request else path


def build_frontend_url(page, **params):
    """Build a frontend URL such as http://localhost:5173/profile.html?..."""

    base = settings.FRONTEND_URL.rstrip("/")
    query = f"?{urlencode(params)}" if params else ""
    return f"{base}/{page.lstrip('/')}{query}"


def send_email_safe(subject, message, recipients, from_email=None):
    """Send an email without letting a mail failure break the API request."""

    recipients = [email for email in recipients if email]
    if not recipients:
        return 0

    return send_mail(
        subject,
        message,
        from_email or settings.DEFAULT_FROM_EMAIL,
        recipients,
        fail_silently=True,
    )
