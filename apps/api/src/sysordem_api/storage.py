"""Armazenamento de arquivos (ADR-0025): adaptador com interface S3.

No começo, SeaweedFS no próprio servidor; trocar por Cloudflare R2, Backblaze ou AWS é só mudar
`API_STORAGE_*`. O bucket é privado: os arquivos passam pela API, que confere a empresa.
Toda chave começa por `tenants/{tenant_id}/`.

O cliente S3 (boto3) é síncrono; as chamadas rodam numa thread para não travar a API.
"""

import asyncio
import uuid
from typing import TYPE_CHECKING, Annotated, Protocol

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError
from fastapi import Depends, Request

from sysordem_api.config import Settings

if TYPE_CHECKING:
    from mypy_boto3_s3 import S3Client


class StorageError(Exception):
    """Armazenamento fora do ar ou recusou a operação (sem detalhes da resposta)."""


class StorageNotFound(StorageError):
    pass


class FileStorage(Protocol):
    async def put(self, key: str, data: bytes, content_type: str) -> None: ...
    async def get(self, key: str) -> bytes: ...


def tenant_key(tenant_id: uuid.UUID, *parts: str) -> str:
    return "/".join(("tenants", str(tenant_id), *parts))


class S3Storage:
    def __init__(self, client: "S3Client", bucket: str) -> None:
        self._client = client
        self._bucket = bucket

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        try:
            await asyncio.to_thread(
                self._client.put_object,
                Bucket=self._bucket,
                Key=key,
                Body=data,
                ContentType=content_type,
            )
        except (BotoCoreError, ClientError):
            raise StorageError("falha ao gravar no armazenamento") from None

    async def get(self, key: str) -> bytes:
        def read() -> bytes:
            return self._client.get_object(Bucket=self._bucket, Key=key)["Body"].read()

        try:
            return await asyncio.to_thread(read)
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                raise StorageNotFound("arquivo não encontrado") from None
            raise StorageError("falha ao ler do armazenamento") from None
        except BotoCoreError:
            raise StorageError("falha ao ler do armazenamento") from None


def build(cfg: Settings) -> S3Storage | None:
    """`None` sem bucket ou sem chaves: envio de arquivos fica indisponível (503)."""
    if not (cfg.storage_bucket and cfg.storage_access_key and cfg.storage_secret_key):
        return None
    client = boto3.client(
        "s3",
        endpoint_url=cfg.storage_endpoint_url or None,
        region_name=cfg.storage_region,
        aws_access_key_id=cfg.storage_access_key.get_secret_value(),
        aws_secret_access_key=cfg.storage_secret_key.get_secret_value(),
        config=Config(
            s3={"addressing_style": "path"},  # SeaweedFS, MinIO e compatíveis
            connect_timeout=5,
            read_timeout=10,
            retries={"max_attempts": 3, "mode": "standard"},
        ),
    )
    return S3Storage(client, cfg.storage_bucket)


def get_storage(request: Request) -> FileStorage | None:
    found: FileStorage | None = getattr(request.app.state, "storage", None)
    return found


StorageDep = Annotated[FileStorage | None, Depends(get_storage)]
