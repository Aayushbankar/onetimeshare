"""
serve_and_delete.py - Streaming decrypted file download with cleanup

Supports both local filesystem and cloud-native S3 / MinIO backends.
Streams decrypted chunks on-the-fly, then atomically purges from storage and Redis.
"""

import os
import logging
import base64
from typing import Optional
from flask import Response
from app.utils.encryption_utils import (
    decrypt_file_chunked,
    decrypt_stream_chunked,
    derive_key_from_password,
)

logger = logging.getLogger(__name__)


def serve_and_delete(
    uuid_file_name: str,
    original_file_name: str,
    directory_path: str,
    token: str,
    redis_service,
    password: Optional[str] = None,
    metadata: Optional[dict] = None,
    s3_service=None,
):
    """
    Stream decrypted file to client, then cleanup storage and metadata.

    Args:
        uuid_file_name: Token-based filename on disk or S3 object key.
        original_file_name: Original filename for download attachment header.
        directory_path: Upload folder path (for local storage).
        token: File token in Redis.
        redis_service: Redis service instance.
        password: Password for decryption (None if not password-protected).
        metadata: File metadata dictionary from Redis.
        s3_service: Optional S3Service instance for cloud storage backend.
    """
    if metadata is None:
        metadata = {}

    storage_backend = metadata.get("storage_backend", "local").lower()
    file_path = os.path.join(directory_path, uuid_file_name)

    # Derive or decode decryption key
    if metadata.get("encryption_salt"):
        salt = bytes.fromhex(metadata["encryption_salt"])
        key = derive_key_from_password(password, salt)
    else:
        key = base64.b64decode(metadata["encryption_key"])

    base_nonce = bytes.fromhex(metadata.get("encryption_nonce"))

    # Stream generator with guaranteed atomic cleanup in finally block
    def generate():
        try:
            if storage_backend == "s3" and s3_service is not None:
                # Stream ciphertext from S3 chunk-by-chunk and decrypt on the fly
                s3_stream = s3_service.get_object_stream(uuid_file_name)
                for chunk in decrypt_stream_chunked(s3_stream, key, base_nonce):
                    yield chunk
            else:
                # Stream from local disk
                for chunk in decrypt_file_chunked(file_path, key, base_nonce):
                    yield chunk
        finally:
            # 1. Atomic burn in Redis
            redis_service.atomic_delete(token)

            # 2. Storage cleanup
            if storage_backend == "s3" and s3_service is not None:
                try:
                    s3_service.delete_object(uuid_file_name)
                    logger.info(f"✅ Atomically burned S3 object: {uuid_file_name}")
                except Exception as e:
                    logger.error(f"Failed to delete S3 object {uuid_file_name}: {e}")
            else:
                if os.path.exists(file_path):
                    os.remove(file_path)
                    logger.info(f"✅ Deleted local file: {uuid_file_name}")

            # 3. Counters
            redis_service.increment_counter("downloads", 1)
            redis_service.increment_counter("deletions", 1)

    return Response(
        generate(),
        mimetype=metadata.get("content_type", "application/octet-stream"),
        headers={
            "Content-Disposition": f'attachment; filename="{original_file_name}"'
        },
    )
