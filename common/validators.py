from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError

ALLOWED_AVATAR_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}


def validate_avatar(file):
    """Validate avatar file size, extension, and content type."""

    max_size = getattr(settings, "MAX_AVATAR_UPLOAD_SIZE", 2 * 1024 * 1024)
    if file.size > max_size:
        limit_mb = max_size / (1024 * 1024)
        raise ValidationError(
            f"Avatar must be smaller than {limit_mb:g} MB."
        )

    suffix = Path(file.name).suffix.lower()
    if suffix not in ALLOWED_AVATAR_EXTENSIONS:
        raise ValidationError("Avatar must be a JPG, PNG, WEBP, or GIF image.")

    content_type = getattr(file, "content_type", "") or ""
    if content_type and not content_type.startswith("image/"):
        raise ValidationError("Uploaded file is not an image.")

    return file
