"""
test_serve_and_delete_s3.py - Test End-to-End Streaming Decryption & Atomic Burn from S3
"""

import io
import os
import base64
from unittest.mock import MagicMock
from moto import mock_aws
from flask import Flask
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

from app.services.s3_service import S3Service
from app.utils.serve_and_delete import serve_and_delete
from app.utils.encryption_utils import (
    generate_key,
    generate_salt,
    derive_key_from_password,
    encrypt_stream_chunked,
)


def test_serve_and_delete_s3_unprotected_flow():
    """Verify unencrypted/standard passwordless download and atomic burn from S3."""
    app = Flask(__name__)

    with app.test_request_context():
        with mock_aws():
            s3 = S3Service(
                endpoint_url="",
                access_key="test",
                secret_key="test",
                bucket_name="test-vault",
                region="us-east-1",
                use_ssl=False,
            )
            s3.ensure_bucket()

            original_data = b"Enterprise S3 Ephemeral Payload - " * 500
            key = generate_key()
            token = "test-token-uuid-1234"
            uuid_file_name = f"{token}.enc"

            # Encrypt and upload to S3
            base_nonce, enc_gen = encrypt_stream_chunked(io.BytesIO(original_data), key)
            ciphertext = b"".join(enc_gen)
            s3.upload_file(ciphertext, uuid_file_name)

            assert s3.object_exists(uuid_file_name) is True

            mock_redis = MagicMock()
            metadata = {
                "storage_backend": "s3",
                "encryption_key": base64.b64encode(key).decode(),
                "encryption_nonce": base_nonce.hex(),
                "content_type": "text/plain",
            }

            response = serve_and_delete(
                uuid_file_name=uuid_file_name,
                original_file_name="secret.txt",
                directory_path="/tmp",
                token=token,
                redis_service=mock_redis,
                password=None,
                metadata=metadata,
                s3_service=s3,
            )

            # Consume the streaming response generator
            downloaded_bytes = b"".join(response.response)

            # 1. Plaintext reconstructed correctly
            assert downloaded_bytes == original_data

            # 2. S3 object burned atomically
            assert s3.object_exists(uuid_file_name) is False

            # 3. Redis token burned
            mock_redis.atomic_delete.assert_called_once_with(token)
            assert mock_redis.increment_counter.call_count == 2


def test_serve_and_delete_s3_password_protected_flow():
    """Verify password-protected download with Argon2id key derivation and atomic burn from S3."""
    app = Flask(__name__)

    with app.test_request_context():
        with mock_aws():
            s3 = S3Service(
                endpoint_url="",
                access_key="test",
                secret_key="test",
                bucket_name="test-vault",
                region="us-east-1",
                use_ssl=False,
            )
            s3.ensure_bucket()

            secret_data = b"Confidential DB Credentials - Pass Protected"
            password = "SuperStrongPassword2026!"
            salt = generate_salt()
            key = derive_key_from_password(password, salt)

            token = "pw-protected-token-5678"
            uuid_file_name = f"{token}.enc"

            base_nonce, enc_gen = encrypt_stream_chunked(io.BytesIO(secret_data), key)
            s3.upload_file(b"".join(enc_gen), uuid_file_name)

            mock_redis = MagicMock()
            metadata = {
                "storage_backend": "s3",
                "encryption_salt": salt.hex(),
                "encryption_nonce": base_nonce.hex(),
                "content_type": "text/plain",
            }

            response = serve_and_delete(
                uuid_file_name=uuid_file_name,
                original_file_name="passwords.txt",
                directory_path="/tmp",
                token=token,
                redis_service=mock_redis,
                password=password,
                metadata=metadata,
                s3_service=s3,
            )

            downloaded = b"".join(response.response)
            assert downloaded == secret_data
            assert s3.object_exists(uuid_file_name) is False
            mock_redis.atomic_delete.assert_called_once_with(token)
