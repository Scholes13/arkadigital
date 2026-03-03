from minio import Minio
from shared.config import settings

minio_client = Minio(
    settings.MINIO_ENDPOINT,
    access_key=settings.MINIO_ACCESS_KEY,
    secret_key=settings.MINIO_SECRET_KEY,
    secure=False,
)


def ensure_bucket():
    if not minio_client.bucket_exists(settings.MINIO_BUCKET):
        minio_client.make_bucket(settings.MINIO_BUCKET)


def upload_file(file_path: str, object_name: str) -> str:
    ensure_bucket()
    minio_client.fput_object(settings.MINIO_BUCKET, object_name, file_path)
    return f"{settings.MINIO_ENDPOINT}/{settings.MINIO_BUCKET}/{object_name}"


def download_file(object_name: str, file_path: str):
    minio_client.fget_object(settings.MINIO_BUCKET, object_name, file_path)
