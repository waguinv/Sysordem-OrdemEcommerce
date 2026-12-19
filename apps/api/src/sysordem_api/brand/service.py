"""Regras da marca por empresa (ADR-0025).

Tudo roda com o RLS da empresa ativa. Publicar e restaurar travam o rascunho da empresa: duas
publicações ao mesmo tempo viram versões em sequência, nunca o mesmo número.
"""

import asyncio
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.brand import colors, images
from sysordem_api.brand.models import BrandAsset, BrandDraft, BrandVersion
from sysordem_api.brand.schemas import (
    Adjustment,
    AssetKind,
    BrandAssetOut,
    BrandOut,
    BrandSettings,
    BrandTokens,
    BrandVersionOut,
    BrandVersionSummary,
)
from sysordem_api.db import utcnow
from sysordem_api.storage import FileStorage, StorageError, StorageNotFound, tenant_key
from sysordem_api.tenants.models import Tenant

ASSET_FIELDS: dict[str, AssetKind] = {
    "logo_light_id": "logo_light",
    "logo_dark_id": "logo_dark",
    "logo_mono_id": "logo_mono",
    "icon_square_id": "icon_square",
}
_SETTINGS_COLUMNS = (
    "display_name",
    "slogan",
    "color_primary",
    "color_secondary",
    "color_background",
    "font_family",
    "radius",
    *ASSET_FIELDS,
)


class BrandError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message = message


_SEM_ARMAZENAMENTO = BrandError(
    503, "armazenamento_indisponivel", "Envio de imagens indisponível no momento."
)


@dataclass(frozen=True)
class AssetFile:
    content: bytes
    content_type: str
    sha256: str


# ---------- leitura ----------


def _settings_of(draft: BrandDraft) -> BrandSettings:
    return BrandSettings.model_validate({c: getattr(draft, c) for c in _SETTINGS_COLUMNS})


def _dump(s: BrandSettings) -> dict[str, Any]:
    return s.model_dump(mode="json")


async def _draft(
    db: AsyncSession, tenant_id: uuid.UUID, *, lock: bool = False
) -> BrandDraft | None:
    q = select(BrandDraft).where(BrandDraft.tenant_id == tenant_id)
    if lock:
        q = q.with_for_update()
    found: BrandDraft | None = await db.scalar(q)
    return found


async def _latest(db: AsyncSession, tenant_id: uuid.UUID) -> BrandVersion | None:
    found: BrandVersion | None = await db.scalar(
        select(BrandVersion)
        .where(BrandVersion.tenant_id == tenant_id)
        .order_by(BrandVersion.version.desc())
        .limit(1)
    )
    return found


def _version_out(v: BrandVersion) -> BrandVersionOut:
    return BrandVersionOut(
        version=v.version,
        settings=BrandSettings.model_validate(v.settings),
        tokens=BrandTokens.model_validate(v.tokens),
        adjustments=[Adjustment.model_validate(a) for a in v.adjustments],
        restored_from=v.restored_from,
        published_at=v.published_at,
        published_by=v.published_by,
    )


async def get_brand(db: AsyncSession, tenant: Tenant) -> BrandOut:
    draft = await _draft(db, tenant.id)
    settings = _settings_of(draft) if draft else colors.default_settings(tenant.name)
    latest = await _latest(db, tenant.id)
    tokens, adjustments = colors.build_tokens(settings, None)
    return BrandOut(
        draft=settings,
        draft_tokens=tokens,
        adjustments=adjustments,
        published=_version_out(latest) if latest else None,
        has_unpublished_changes=latest is None or latest.settings != _dump(settings),
        updated_at=draft.updated_at if draft else None,
        updated_by=draft.updated_by if draft else None,
    )


async def published_tokens(db: AsyncSession, tenant: Tenant) -> BrandTokens:
    latest = await _latest(db, tenant.id)
    if latest is not None:
        # Recalcula das escolhas publicadas: melhorias nas regras de contraste (A11Y-001) valem
        # para todas as lojas sem publicar de novo. `latest.tokens` fica como registro da versão.
        return colors.build_tokens(BrandSettings.model_validate(latest.settings), latest.version)[0]
    return colors.build_tokens(colors.default_settings(tenant.name), None)[0]


async def list_versions(db: AsyncSession, tenant_id: uuid.UUID) -> list[BrandVersionSummary]:
    rows = (
        await db.scalars(
            select(BrandVersion)
            .where(BrandVersion.tenant_id == tenant_id)
            .order_by(BrandVersion.version.desc())
        )
    ).all()
    return [
        BrandVersionSummary(
            version=v.version,
            display_name=v.settings["display_name"],
            color_primary=v.settings["color_primary"],
            restored_from=v.restored_from,
            published_at=v.published_at,
            published_by=v.published_by,
        )
        for v in rows
    ]


# ---------- rascunho ----------


async def _check_assets(db: AsyncSession, tenant_id: uuid.UUID, s: BrandSettings) -> None:
    """Cada imagem precisa existir na empresa (RLS) e ser do tipo do campo."""
    wanted = {f: getattr(s, f) for f in ASSET_FIELDS if getattr(s, f) is not None}
    if not wanted:
        return
    found = {
        a.id: a.kind
        for a in (
            await db.scalars(
                select(BrandAsset).where(
                    BrandAsset.tenant_id == tenant_id, BrandAsset.id.in_(wanted.values())
                )
            )
        ).all()
    }
    for field, asset_id in wanted.items():
        if found.get(asset_id) != ASSET_FIELDS[field]:
            raise BrandError(
                422,
                "imagem_invalida_para_campo",
                f"A imagem de `{field}` não existe ou não é do tipo {ASSET_FIELDS[field]}.",
            )


async def _write_draft(
    db: AsyncSession, tenant_id: uuid.UUID, user_id: uuid.UUID | None, s: BrandSettings
) -> None:
    values = {c: getattr(s, c) for c in _SETTINGS_COLUMNS}
    values |= {"updated_at": utcnow(), "updated_by": user_id}
    await db.execute(
        pg_insert(BrandDraft)
        .values(tenant_id=tenant_id, **values)
        .on_conflict_do_update(index_elements=["tenant_id"], set_=values)
    )


async def save_draft(
    db: AsyncSession, tenant: Tenant, user_id: uuid.UUID, s: BrandSettings
) -> BrandOut:
    await _check_assets(db, tenant.id, s)
    await _write_draft(db, tenant.id, user_id, s)
    await db.commit()
    return await get_brand(db, tenant)


# ---------- imagens ----------


def _asset_out(a: BrandAsset, palettes: list[Any]) -> BrandAssetOut:
    return BrandAssetOut(
        id=a.id,
        kind=a.kind,  # type: ignore[arg-type]
        content_type=a.content_type,  # type: ignore[arg-type]
        width=a.width,
        height=a.height,
        size_bytes=a.size_bytes,
        url=colors.asset_url(a.id) or "",
        suggested_palettes=palettes,
        created_at=a.created_at,
    )


async def upload_asset(
    db: AsyncSession,
    storage: FileStorage | None,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    kind: AssetKind,
    data: bytes,
    content_type: str | None,
) -> BrandAssetOut:
    try:
        # Decodificar imagem é trabalho de CPU: fora do laço de eventos.
        img = await asyncio.to_thread(images.process, data, content_type, kind)
    except images.ImageRejected as e:
        raise BrandError(e.status, e.code, e.message) from None
    if storage is None:
        raise _SEM_ARMAZENAMENTO
    asset_id = uuid.uuid4()
    key = tenant_key(tenant_id, "brand", f"{asset_id}.{img.extension}")
    try:
        await storage.put(key, img.content, img.content_type)
    except StorageError:
        raise _SEM_ARMAZENAMENTO from None
    asset = BrandAsset(
        id=asset_id,
        tenant_id=tenant_id,
        kind=kind,
        storage_key=key,
        content_type=img.content_type,
        size_bytes=len(img.content),
        width=img.width,
        height=img.height,
        sha256=img.sha256,
        created_at=utcnow(),
        created_by=user_id,
    )
    db.add(asset)
    await db.commit()
    return _asset_out(asset, img.palettes)


async def download_asset(
    db: AsyncSession, storage: FileStorage | None, tenant_id: uuid.UUID, asset_id: uuid.UUID
) -> AssetFile:
    asset: BrandAsset | None = await db.scalar(
        select(BrandAsset).where(BrandAsset.tenant_id == tenant_id, BrandAsset.id == asset_id)
    )
    if asset is None:
        raise BrandError(404, "imagem_nao_encontrada", "Imagem não encontrada.")
    if storage is None:
        raise _SEM_ARMAZENAMENTO
    try:
        content = await storage.get(asset.storage_key)
    except StorageNotFound:
        raise BrandError(404, "imagem_nao_encontrada", "Imagem não encontrada.") from None
    except StorageError:
        raise _SEM_ARMAZENAMENTO from None
    return AssetFile(content=content, content_type=asset.content_type, sha256=asset.sha256)


# ---------- publicar e restaurar ----------


async def _locked_settings(
    db: AsyncSession, tenant: Tenant, user_id: uuid.UUID | None
) -> BrandSettings:
    """Trava o rascunho da empresa (criando o padrão se ainda não existir)."""
    draft = await _draft(db, tenant.id, lock=True)
    if draft is None:
        await db.execute(
            pg_insert(BrandDraft)
            .values(
                tenant_id=tenant.id,
                updated_at=utcnow(),
                updated_by=user_id,
                **_dump_columns(colors.default_settings(tenant.name)),
            )
            .on_conflict_do_nothing(index_elements=["tenant_id"])
        )
        draft = await _draft(db, tenant.id, lock=True)
        if draft is None:  # impossível: acabou de ser criado na mesma transação
            raise RuntimeError("rascunho da marca não encontrado")
    return _settings_of(draft)


def _dump_columns(s: BrandSettings) -> dict[str, Any]:
    return {c: getattr(s, c) for c in _SETTINGS_COLUMNS}


async def _new_version(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    actor: Actor,
    s: BrandSettings,
    restored_from: int | None,
) -> BrandVersionOut:
    latest = await _latest(db, tenant_id)
    if latest is not None and latest.settings == _dump(s):
        raise BrandError(409, "sem_mudancas", "Isso já é o que está publicado.")
    number = (latest.version if latest else 0) + 1
    tokens, adjustments = colors.build_tokens(s, number)
    version = BrandVersion(
        id=uuid.uuid4(),
        tenant_id=tenant_id,
        version=number,
        settings=_dump(s),
        tokens=tokens.model_dump(mode="json"),
        adjustments=[a.model_dump(mode="json") for a in adjustments],
        restored_from=restored_from,
        published_at=utcnow(),
        published_by=actor.user_id,
    )
    db.add(version)
    record(
        db,
        tenant_id=tenant_id,
        actor=actor,
        action=AuditAction.MARCA_PUBLICADA,
        entity_type="marca",
        entity_id=version.id,
        changes={
            "version": number,
            "restored_from": restored_from,
            "adjusted": [a.token for a in adjustments],
        },
    )
    await db.flush()
    return _version_out(version)


async def publish(db: AsyncSession, tenant: Tenant, actor: Actor) -> BrandVersionOut:
    settings = await _locked_settings(db, tenant, actor.user_id)
    out = await _new_version(db, tenant.id, actor, settings, None)
    await db.commit()
    return out


async def restore(db: AsyncSession, tenant: Tenant, actor: Actor, number: int) -> BrandVersionOut:
    await _locked_settings(db, tenant, actor.user_id)
    old: BrandVersion | None = await db.scalar(
        select(BrandVersion).where(
            BrandVersion.tenant_id == tenant.id, BrandVersion.version == number
        )
    )
    if old is None:
        raise BrandError(404, "versao_nao_encontrada", "Versão não encontrada.")
    settings = BrandSettings.model_validate(old.settings)
    out = await _new_version(db, tenant.id, actor, settings, number)
    await _write_draft(db, tenant.id, actor.user_id, settings)
    await db.commit()
    return out
