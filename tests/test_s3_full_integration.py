"""
test_s3_full_integration.py - Full Integration Test: S3 Upload, Retrieval & Atomic Self-Destruction
"""

import io
import fakeredis
import pytest
from moto import mock_aws
from flask import Flask

from config import Config
from app import create_app
from app.services.s3_service import S3Service
import app.routes as routes_module


@pytest.fixture
def s3_test_client(monkeypatch):
    """Sets up a Flask test client with fakeredis and mocked S3."""
    with mock_aws():
        # Setup mock S3 service
        s3 = S3Service(
            endpoint_url="",
            access_key="mock-key",
            secret_key="mock-secret",
            bucket_name="onetimeshare-vault",
            region="us-east-1",
            use_ssl=False,
        )
        s3.ensure_bucket()

        # Setup fakeredis with string responses
        fake_r = fakeredis.FakeStrictRedis(decode_responses=True)
        
        # Monkeypatch Config and module globals
        monkeypatch.setattr(Config, "STORAGE_BACKEND", "s3", raising=False)
        monkeypatch.setattr(Config, "S3_BUCKET_NAME", "onetimeshare-vault", raising=False)
        monkeypatch.setattr(Config, "RATELIMIT_ENABLED", False, raising=False)
        monkeypatch.setattr(Config, "TESTING", True, raising=False)
        monkeypatch.setattr(Config, "WTF_CSRF_ENABLED", False, raising=False)
        
        # Patch routes module services
        monkeypatch.setattr(routes_module, "s3_service", s3)
        monkeypatch.setattr(routes_module.redis_service, "redis_client", fake_r)

        app = create_app()
        app.config["TESTING"] = True
        app.config["STORAGE_BACKEND"] = "s3"
        app.config["WTF_CSRF_ENABLED"] = False

        with app.test_client() as client:
            yield client, s3, fake_r


def test_s3_upload_and_atomic_burn_lifecycle(s3_test_client):
    """Verify end-to-end: Upload file to S3 -> Download & Decrypt -> Atomic S3 destruction."""
    client, s3, fake_r = s3_test_client

    test_content = b"Cloud Data Center Secret Payload - 2026-10-21"
    upload_data = {
        "file": (io.BytesIO(test_content), "confidential.txt"),
        "password": "",
    }

    # 1. Upload file via API
    resp_upload = client.post(
        "/upload", data=upload_data, content_type="multipart/form-data"
    )
    assert resp_upload.status_code == 201
    json_data = resp_upload.get_json()
    assert json_data["status"] == "success"

    metadata = json_data["metadata"]
    token = metadata["token"]
    file_name = metadata["filename"]

    # 2. Verify stored in S3 as ciphertext (not plaintext)
    assert s3.object_exists(file_name) is True
    s3_raw_bytes = b"".join(s3.get_object_stream(file_name))
    assert s3_raw_bytes != test_content  # Must be encrypted!
    assert metadata.get("storage_backend") == "s3"

    # 3. Download file via one-time link (browser user agent)
    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}
    resp_download = client.get(f"/d/{token}", headers=headers)
    assert resp_download.status_code == 200
    assert resp_download.data == test_content

    # 4. Verify Atomic Destruction: S3 object must be burned immediately!
    assert s3.object_exists(file_name) is False

    # 5. Verify Token Burn in Redis
    assert fake_r.exists(token) == 0

    # 6. Subsequent download attempt must fail (410 or 404)
    resp_second_download = client.get(f"/d/{token}", headers=headers)
    assert resp_second_download.status_code in (404, 410)


def test_s3_upload_password_protected_and_burn(s3_test_client):
    """Verify password-protected upload to S3, unlock and burn."""
    client, s3, fake_r = s3_test_client

    secret_content = b"Highly confidential password protected database dump"
    password = "CorrectHorseBatteryStaple123!"

    upload_data = {
        "file": (io.BytesIO(secret_content), "protected_dump.txt"),
        "password": password,
    }

    # 1. Upload protected file
    resp_upload = client.post(
        "/upload", data=upload_data, content_type="multipart/form-data"
    )
    assert resp_upload.status_code == 201
    token = resp_upload.get_json()["metadata"]["token"]

    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

    # 2. Direct GET on protected link returns download prompt page (not file directly)
    resp_prompt = client.get(f"/d/{token}", headers=headers)
    assert resp_prompt.status_code == 200
    assert b"password" in resp_prompt.data.lower()

    # 3. Post correct password to unlock endpoint
    resp_unlock = client.post(
        f"/verify/{token}", data={"password": password}, headers=headers
    )
    assert resp_unlock.status_code == 200
    assert resp_unlock.data == secret_content

    # 4. Verify burned from S3
    assert s3.object_exists(token) is False
    assert fake_r.exists(token) == 0
