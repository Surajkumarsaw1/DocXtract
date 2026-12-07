import uuid

import boto3
from botocore.config import Config as BotoConfig

from app.config import Config

_client = boto3.client(
    "s3",
    endpoint_url=Config.STORAGE_ENDPOINT,
    aws_access_key_id=Config.STORAGE_ACCESS_KEY_ID,
    aws_secret_access_key=Config.STORAGE_SECRET_ACCESS_KEY,
    region_name=Config.STORAGE_REGION,
    # Supabase Storage's S3 gateway requires path-style addressing
    # (virtual-hosted-style, boto3's default, breaks SigV4 signing here).
    config=BotoConfig(s3={"addressing_style": "path"}),
)


def upload_image(file_bytes: bytes, extension: str) -> str:
    key = f"uploads/{uuid.uuid4()}.{extension}"
    _client.put_object(Bucket=Config.STORAGE_BUCKET, Key=key, Body=file_bytes)
    return key


def create_download_url(key: str, expires_in: int = 300) -> str:
    return _client.generate_presigned_url(
        "get_object",
        Params={"Bucket": Config.STORAGE_BUCKET, "Key": key},
        ExpiresIn=expires_in,
    )


def delete_image(key: str) -> None:
    _client.delete_object(Bucket=Config.STORAGE_BUCKET, Key=key)
