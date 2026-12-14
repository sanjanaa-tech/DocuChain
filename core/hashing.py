"""SHA-256 helpers used for document fingerprints.

The hash is computed over the raw bytes of the file. It is stored on the
document at upload time and is the value Person C will anchor on chain.
"""

import hashlib

CHUNK_SIZE = 1024 * 1024


def sha256_stream(file_obj, *, reset=True):
    """Return the SHA-256 hex digest of an open file-like object."""

    if reset:
        file_obj.seek(0)

    digest = hashlib.sha256()
    for chunk in iter(lambda: file_obj.read(CHUNK_SIZE), b""):
        digest.update(chunk)

    if reset:
        file_obj.seek(0)

    return digest.hexdigest()


def sha256_of_stored_file(field_file):
    """Hash a Django FieldFile from storage, or return "" if unavailable."""

    if not field_file or not field_file.name:
        return ""

    try:
        handle = field_file.storage.open(field_file.name, "rb")
    except (FileNotFoundError, OSError):
        return ""

    try:
        return sha256_stream(handle, reset=False)
    finally:
        handle.close()
