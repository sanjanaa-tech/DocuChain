"""Document verification workflow.

Verification compares the SHA-256 fingerprint recorded at upload time with the
current bytes of the stored file (or with a file the user uploads for
comparison). Every attempt is stored as a :class:`VerificationRecord` so the
verification-history page has a full audit trail.

Blockchain anchoring belongs to Person C. When an anchor exists, the same
comparison can use the on-chain hash; ``blockchain_tx_hash`` is already on the
record for that integration.
"""

from .hashing import sha256_of_stored_file, sha256_stream
from .models import (
    ActivityLog,
    Notification,
    VerificationRecord,
    log_activity,
    notify,
)


def _expected_hash(document):
    """Return the stored fingerprint, backfilling legacy documents once."""

    if document.sha256:
        return document.sha256

    computed = sha256_of_stored_file(document.file)
    if computed:
        document.sha256 = computed
        document.save(update_fields=["sha256"])
    return computed


def verify_document(document, *, user, uploaded_file=None, note=""):
    expected = _expected_hash(document)

    if uploaded_file is not None:
        actual = sha256_stream(uploaded_file)
        source = VerificationRecord.Source.UPLOADED_FILE
        file_name = (getattr(uploaded_file, "name", "") or "")[:255]
    else:
        actual = sha256_of_stored_file(document.file)
        source = VerificationRecord.Source.STORED_FILE
        file_name = (document.original_name or "")[:255]

    if not expected or not actual:
        status = VerificationRecord.Status.MISSING
    elif actual == expected:
        status = VerificationRecord.Status.VERIFIED
    else:
        status = VerificationRecord.Status.TAMPERED

    record = VerificationRecord.objects.create(
        document=document,
        requested_by=user,
        status=status,
        source=source,
        expected_hash=expected,
        actual_hash=actual,
        file_name=file_name,
        note=(note or "")[:255],
    )

    verified = status == VerificationRecord.Status.VERIFIED
    log_activity(
        user,
        (
            ActivityLog.Action.DOCUMENT_VERIFIED
            if verified
            else ActivityLog.Action.DOCUMENT_TAMPERED
        ),
        document=document,
        description=(
            f'Verified "{document.title}"'
            if verified
            else f'Verification failed for "{document.title}"'
        ),
    )

    if verified:
        notify(
            user,
            type=Notification.Type.VERIFICATION_PASSED,
            title="Document verified",
            message=(
                f'"{document.title}" matches its stored SHA-256 fingerprint.'
            ),
            document=document,
        )
    elif status == VerificationRecord.Status.MISSING:
        notify(
            user,
            type=Notification.Type.VERIFICATION_MISSING,
            title="Document file missing",
            message=f'Could not read the stored file for "{document.title}".',
            document=document,
        )
    else:
        notify(
            user,
            type=Notification.Type.VERIFICATION_FAILED,
            title="Document verification failed",
            message=(
                f'"{document.title}" does not match its stored SHA-256 '
                "fingerprint."
            ),
            document=document,
        )

    # Let the owner know when someone else finds a problem.
    if (
        not verified
        and user is not None
        and document.owner_id != user.id
    ):
        notify(
            document.owner,
            type=(
                Notification.Type.VERIFICATION_MISSING
                if status == VerificationRecord.Status.MISSING
                else Notification.Type.VERIFICATION_FAILED
            ),
            title="Shared document failed verification",
            message=(
                f"{user.full_name or user.email} verified "
                f'"{document.title}" and it did not pass.'
            ),
            document=document,
        )

    return record
