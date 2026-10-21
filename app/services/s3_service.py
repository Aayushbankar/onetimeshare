"""
s3_service.py - Cloud-Native S3 / MinIO Object Storage Service

Provides streaming upload, chunked download, and atomic deletion for ephemeral blobs.
Compatible with Amazon S3, MinIO, and other S3-compliant storage engines.
"""

import logging
from typing import Generator, Optional, BinaryIO, Union
import boto3
from botocore.client import Config as BotoConfig
from botocore.exceptions import ClientError
from config import Config

logger = logging.getLogger(__name__)


class S3ServiceError(Exception):
    """Base exception for S3 service operations."""
    pass


class S3ObjectNotFoundError(S3ServiceError):
    """Raised when an object does not exist in the S3 bucket."""
    pass


class S3Service:
    """Enterprise S3-compatible object storage client for ephemeral file lifecycle."""

    def __init__(
        self,
        endpoint_url: Optional[str] = None,
        access_key: Optional[str] = None,
        secret_key: Optional[str] = None,
        bucket_name: Optional[str] = None,
        region: Optional[str] = None,
        use_ssl: Optional[bool] = None,
    ):
        self.endpoint_url = endpoint_url if endpoint_url is not None else Config.S3_ENDPOINT_URL
        self.access_key = access_key or Config.S3_ACCESS_KEY
        self.secret_key = secret_key or Config.S3_SECRET_KEY
        self.bucket_name = bucket_name or Config.S3_BUCKET_NAME
        self.region = region or Config.S3_REGION
        self.use_ssl = use_ssl if use_ssl is not None else Config.S3_USE_SSL

        # Configure boto3 client with path-style addressing (essential for MinIO)
        boto_config = BotoConfig(
            s3={"addressing_style": "path"},
            signature_version="s3v4",
            retries={"max_attempts": 3, "mode": "standard"},
        )

        client_kwargs = {
            "service_name": "s3",
            "aws_access_key_id": self.access_key,
            "aws_secret_access_key": self.secret_key,
            "region_name": self.region,
            "use_ssl": self.use_ssl,
            "config": boto_config,
        }
        if self.endpoint_url:
            client_kwargs["endpoint_url"] = self.endpoint_url

        self.client = boto3.client(**client_kwargs)

    def ensure_bucket(self) -> bool:
        """
        Verify that the configured bucket exists, or create it if missing.
        Returns True if bucket exists or was created, raises S3ServiceError on failure.
        """
        try:
            self.client.head_bucket(Bucket=self.bucket_name)
            return True
        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code", "")
            if error_code in ("404", "NoSuchBucket"):
                logger.info(f"Bucket '{self.bucket_name}' not found. Creating it...")
                try:
                    if self.region == "us-east-1":
                        self.client.create_bucket(Bucket=self.bucket_name)
                    else:
                        self.client.create_bucket(
                            Bucket=self.bucket_name,
                            CreateBucketConfiguration={"LocationConstraint": self.region},
                        )
                    logger.info(f"✅ S3 Bucket '{self.bucket_name}' created successfully.")
                    return True
                except ClientError as create_err:
                    msg = f"Failed to create bucket '{self.bucket_name}': {create_err}"
                    logger.error(msg)
                    raise S3ServiceError(msg) from create_err
            else:
                msg = f"Failed to access bucket '{self.bucket_name}': {e}"
                logger.error(msg)
                raise S3ServiceError(msg) from e

    def upload_file(
        self,
        file_data: Union[BinaryIO, bytes],
        object_name: str,
        content_type: str = "application/octet-stream",
        metadata: Optional[dict] = None,
    ) -> str:
        """
        Upload binary data or file stream to S3 bucket.
        
        Args:
            file_data: File-like binary stream or bytes.
            object_name: Unique key/path for the object in the bucket.
            content_type: MIME type of the object.
            metadata: Custom user metadata dictionary.
        
        Returns:
            object_name on success.
        """
        extra_args = {"ContentType": content_type}
        if metadata:
            # S3 user metadata keys must be strings
            extra_args["Metadata"] = {str(k): str(v) for k, v in metadata.items()}

        try:
            self.ensure_bucket()
            if isinstance(file_data, bytes):
                self.client.put_object(
                    Bucket=self.bucket_name,
                    Key=object_name,
                    Body=file_data,
                    **extra_args,
                )
            else:
                # Streaming upload from file-like object
                self.client.upload_fileobj(
                    Fileobj=file_data,
                    Bucket=self.bucket_name,
                    Key=object_name,
                    ExtraArgs=extra_args,
                )
            logger.info(f"✅ S3 PutObject succeeded: {self.bucket_name}/{object_name}")
            return object_name
        except ClientError as e:
            msg = f"S3 upload failed for '{object_name}': {e}"
            logger.error(msg)
            raise S3ServiceError(msg) from e

    def get_object_stream(
        self, object_name: str, chunk_size: int = 64 * 1024
    ) -> Generator[bytes, None, None]:
        """
        Stream an object's contents from S3 chunk-by-chunk without full memory buffering.
        
        Args:
            object_name: S3 object key.
            chunk_size: Size in bytes for each streamed chunk (default 64KB).
            
        Yields:
            bytes: Binary chunks.
        """
        try:
            response = self.client.get_object(Bucket=self.bucket_name, Key=object_name)
            stream = response["Body"]
            while True:
                chunk = stream.read(chunk_size)
                if not chunk:
                    break
                yield chunk
        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code", "")
            if error_code in ("404", "NoSuchKey"):
                raise S3ObjectNotFoundError(f"Object '{object_name}' not found in S3") from e
            msg = f"Failed to stream S3 object '{object_name}': {e}"
            logger.error(msg)
            raise S3ServiceError(msg) from e

    def delete_object(self, object_name: str) -> bool:
        """
        Atomically delete an object from S3.
        
        Args:
            object_name: S3 object key.
            
        Returns:
            bool: True if deletion succeeded.
        """
        try:
            self.client.delete_object(Bucket=self.bucket_name, Key=object_name)
            logger.info(f"🗑️ S3 DeleteObject succeeded: {self.bucket_name}/{object_name}")
            return True
        except ClientError as e:
            msg = f"Failed to delete S3 object '{object_name}': {e}"
            logger.error(msg)
            raise S3ServiceError(msg) from e

    def object_exists(self, object_name: str) -> bool:
        """Check if an object exists in the S3 bucket using head_object."""
        try:
            self.client.head_object(Bucket=self.bucket_name, Key=object_name)
            return True
        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code", "")
            if error_code in ("404", "NoSuchKey"):
                return False
            return False

    def get_object_metadata(self, object_name: str) -> dict:
        """Retrieve metadata and headers for an S3 object."""
        try:
            resp = self.client.head_object(Bucket=self.bucket_name, Key=object_name)
            return {
                "content_length": resp.get("ContentLength", 0),
                "content_type": resp.get("ContentType", "application/octet-stream"),
                "last_modified": resp.get("LastModified"),
                "metadata": resp.get("Metadata", {}),
            }
        except ClientError as e:
            error_code = e.response.get("Error", {}).get("Code", "")
            if error_code in ("404", "NoSuchKey"):
                raise S3ObjectNotFoundError(f"Object '{object_name}' not found") from e
            raise S3ServiceError(f"Failed to fetch metadata for '{object_name}': {e}") from e

    def generate_presigned_url(
        self, object_name: str, expiration: int = 300
    ) -> str:
        """
        Generate a pre-signed URL to download the object directly with a TTL.
        
        Args:
            object_name: S3 object key.
            expiration: Time in seconds before the URL expires (default 5 minutes).
            
        Returns:
            str: Pre-signed URL string.
        """
        try:
            return self.client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket_name, "Key": object_name},
                ExpiresIn=expiration,
            )
        except ClientError as e:
            raise S3ServiceError(f"Failed to generate presigned URL for '{object_name}': {e}") from e
