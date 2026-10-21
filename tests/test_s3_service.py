"""
test_s3_service.py - Comprehensive Unit Tests for S3Service

Uses moto to mock AWS S3 APIs locally, validating bucket creation,
streaming uploads, chunked downloads, atomic deletions, and error cases.
"""

import io
import pytest
from moto import mock_aws
from app.services.s3_service import S3Service, S3ServiceError, S3ObjectNotFoundError


@pytest.fixture
def s3_service():
    """Fixture providing an S3Service instance bound to a mocked S3 environment."""
    with mock_aws():
        service = S3Service(
            endpoint_url="",  # Empty string disables custom endpoint so moto intercepts
            access_key="testing",
            secret_key="testing",
            bucket_name="test-vault-bucket",
            region="us-east-1",
            use_ssl=False,
        )
        service.ensure_bucket()
        yield service


def test_ensure_bucket_creates_and_idempotent(s3_service):
    """Verify bucket creation succeeds and is idempotent."""
    # Already created in fixture
    assert s3_service.ensure_bucket() is True
    # Call again should succeed without error
    assert s3_service.ensure_bucket() is True


def test_upload_and_stream_bytes(s3_service):
    """Test uploading raw bytes and streaming them back in chunks."""
    payload = b"Hello Cloud World! " * 5000  # ~95 KB
    object_key = "test-blob-01.bin"

    s3_service.upload_file(
        file_data=payload,
        object_name=object_key,
        content_type="application/octet-stream",
        metadata={"author": "Aayush", "purpose": "Testing"},
    )

    assert s3_service.object_exists(object_key) is True

    # Stream back in 16KB chunks
    chunks = list(s3_service.get_object_stream(object_key, chunk_size=16 * 1024))
    assert len(chunks) > 1
    reconstructed = b"".join(chunks)
    assert reconstructed == payload


def test_upload_and_stream_file_object(s3_service):
    """Test uploading from a file-like stream (BytesIO)."""
    data = b"Streaming binary content for cloud data center test." * 1000
    stream = io.BytesIO(data)
    object_key = "streamed-blob.bin"

    s3_service.upload_file(
        file_data=stream,
        object_name=object_key,
        content_type="text/plain",
    )

    assert s3_service.object_exists(object_key) is True

    downloaded = b"".join(s3_service.get_object_stream(object_key))
    assert downloaded == data


def test_delete_object_and_non_existence(s3_service):
    """Test atomic deletion and subsequent existence check."""
    object_key = "ephemeral-burn-target.bin"
    s3_service.upload_file(b"Destroy immediately after reading", object_key)
    assert s3_service.object_exists(object_key) is True

    # Atomic delete
    deleted = s3_service.delete_object(object_key)
    assert deleted is True

    # Verify gone
    assert s3_service.object_exists(object_key) is False

    # Attempting to stream deleted object must raise S3ObjectNotFoundError
    with pytest.raises(S3ObjectNotFoundError):
        list(s3_service.get_object_stream(object_key))


def test_get_object_metadata(s3_service):
    """Test metadata and content length extraction."""
    payload = b"Sample metadata payload"
    object_key = "meta-test.bin"
    s3_service.upload_file(
        payload,
        object_key,
        content_type="application/json",
        metadata={"env": "dev", "app": "onetimeshare"},
    )

    meta = s3_service.get_object_metadata(object_key)
    assert meta["content_length"] == len(payload)
    assert meta["content_type"] == "application/json"
    assert meta["metadata"]["env"] == "dev"
    assert meta["metadata"]["app"] == "onetimeshare"


def test_generate_presigned_url(s3_service):
    """Test generation of pre-signed URLs."""
    object_key = "presigned-target.bin"
    s3_service.upload_file(b"Presigned content", object_key)

    url = s3_service.generate_presigned_url(object_key, expiration=120)
    assert isinstance(url, str)
    assert "test-vault-bucket" in url
    assert object_key in url
    assert "AWSAccessKeyId" in url or "X-Amz-Signature" in url or "X-Amz-Algorithm" in url


def test_large_file_streaming_chunk_sizes(s3_service):
    """Test streaming with varying chunk sizes."""
    data = b"X" * (1024 * 1024)  # 1 MB
    object_key = "1mb-test.bin"
    s3_service.upload_file(data, object_key)

    # Stream in 64KB chunks
    chunks_64k = list(s3_service.get_object_stream(object_key, chunk_size=64 * 1024))
    assert len(chunks_64k) == 16
    assert b"".join(chunks_64k) == data

    # Stream in 128KB chunks
    chunks_128k = list(s3_service.get_object_stream(object_key, chunk_size=128 * 1024))
    assert len(chunks_128k) == 8
    assert b"".join(chunks_128k) == data


def test_object_exists_returns_false_for_missing(s3_service):
    """object_exists returns False when object does not exist."""
    assert s3_service.object_exists("non-existent-key-123.bin") is False


def test_upload_overwrites_existing_key(s3_service):
    """Uploading to the same key overwrites the existing blob cleanly."""
    key = "overwrite-me.txt"
    s3_service.upload_file(b"Version 1", key)
    assert b"".join(s3_service.get_object_stream(key)) == b"Version 1"

    s3_service.upload_file(b"Version 2 Updated", key)
    assert b"".join(s3_service.get_object_stream(key)) == b"Version 2 Updated"


def test_delete_non_existent_key_succeeds_idempotent(s3_service):
    """In S3, deleting a non-existent key is idempotent and succeeds without error."""
    assert s3_service.delete_object("already-deleted-key.bin") is True
