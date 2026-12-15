"""Verificação em duas etapas (FND-003, ADR-0039). Não conhece HTTP.

Código de 6 dígitos (TOTP, RFC 6238: HMAC-SHA1, 30 s, aceita o período vizinho), segredo
cifrado com a chave da plataforma e códigos de recuperação guardados só como SHA-256.
Nenhuma função daqui registra código, segredo ou código de recuperação em log.
"""

import base64
import hashlib
import hmac
import json
import secrets
import struct
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal
from urllib.parse import quote

from redis.asyncio import Redis
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.auth.models import RecoveryCode, SecurityEvent, User, UserSession
from sysordem_api.config import Settings
from sysordem_api.db import set_rls_context, utcnow
from sysordem_api.payments.crypto import CipherError, TokenCipher
from sysordem_api.tenants.models import TenantMembership

STEP_S = 30
DIGITS = 6
SECRET_BYTES = 20
RECOVERY_COUNT = 10
# Sem 0/O, 1/I/L: o código é digitado à mão.
RECOVERY_ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"
CHALLENGE_TTL_S = 300
CHALLENGE_MAX_FAILS = 5
FAIL_WINDOW_S = 900
MAX_FAILS_PER_USER = 10
PRIVILEGED_ROLES = ("dono", "administrador")
FIELD = "mfa_totp"

Action = Literal[
    "mfa.ativada", "mfa.desativada", "mfa.codigos_gerados", "mfa.codigo_recuperacao_usado"
]


class MfaError(Exception):
    """Erro de regra; `code` vira a resposta HTTP no router."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# ---------- funções puras ----------


def totp(secret: bytes, step: int) -> str:
    mac = hmac.new(secret, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    value = struct.unpack(">I", mac[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(value % 10**DIGITS).zfill(DIGITS)


def current_step(now: datetime) -> int:
    return int(now.timestamp()) // STEP_S


def match_totp(secret: bytes, code: str, now: datetime, last_step: int | None) -> int | None:
    """Período aceito (anterior, atual ou seguinte), nunca um já usado. None se não bate."""
    if len(code) != DIGITS or not code.isdigit():
        return None
    now_step = current_step(now)
    found = None
    for step in (now_step - 1, now_step, now_step + 1):
        # Compara todos (tempo constante) e fica com o mais recente que bate.
        if hmac.compare_digest(totp(secret, step), code) and (
            last_step is None or step > last_step
        ):
            found = step
    return found


def b32(secret: bytes) -> str:
    return base64.b32encode(secret).decode().rstrip("=")


def otpauth_uri(secret: bytes, issuer: str, account: str) -> str:
    label = quote(f"{issuer}:{account}", safe=":@")
    return (
        f"otpauth://totp/{label}?secret={b32(secret)}&issuer={quote(issuer)}"
        f"&algorithm=SHA1&digits={DIGITS}&period={STEP_S}"
    )


def new_recovery_codes() -> list[str]:
    codes = []
    for _ in range(RECOVERY_COUNT):
        raw = "".join(secrets.choice(RECOVERY_ALPHABET) for _ in range(10))
        codes.append(f"{raw[:5]}-{raw[5:]}")
    return codes


def normalize_recovery(code: str) -> str:
    return code.replace("-", "").strip().upper()


def recovery_hash(code: str) -> bytes:
    return hashlib.sha256(normalize_recovery(code).encode()).digest()


def is_totp_code(code: str) -> bool:
    return len(code) == DIGITS and code.isdigit()


def challenge_key(challenge: str) -> str:
    return "mfa:desafio:" + hashlib.sha256(challenge.encode()).hexdigest()


def fails_key(user_id: uuid.UUID) -> str:
    return f"mfa:erros:{user_id}"


def cipher_from(settings: Settings) -> TokenCipher | None:
    if settings.payments_key is None:
        return None
    return TokenCipher(settings.payments_key.get_secret_value(), settings.payments_key_id)


# ---------- regras com banco e Redis ----------


@dataclass(frozen=True)
class Status:
    enabled: bool
    enabled_at: datetime | None
    required: bool
    available: bool
    session_verified: bool
    recovery_codes_left: int
    events: list[SecurityEvent]


def _event(db: AsyncSession, user: User, action: Action, session_id: uuid.UUID | None) -> None:
    db.add(
        SecurityEvent(user_id=user.id, action=action, session_id=session_id, occurred_at=utcnow())
    )


async def is_privileged(db: AsyncSession, user_id: uuid.UUID) -> bool:
    await set_rls_context(db, user_id)
    found = await db.scalar(
        select(func.count())
        .select_from(TenantMembership)
        .where(TenantMembership.user_id == user_id, TenantMembership.role.in_(PRIVILEGED_ROLES))
    )
    return bool(found)


async def status(db: AsyncSession, user: User, session: UserSession, settings: Settings) -> Status:
    left = await db.scalar(
        select(func.count())
        .select_from(RecoveryCode)
        .where(RecoveryCode.user_id == user.id, RecoveryCode.used_at.is_(None))
    )
    events = list(
        await db.scalars(
            select(SecurityEvent)
            .where(SecurityEvent.user_id == user.id)
            .order_by(SecurityEvent.occurred_at.desc())
            .limit(10)
        )
    )
    return Status(
        enabled=user.mfa_enabled_at is not None,
        enabled_at=user.mfa_enabled_at,
        required=await is_privileged(db, user.id),
        available=settings.payments_key is not None,
        session_verified=session.mfa_verified_at is not None,
        recovery_codes_left=int(left or 0),
        events=events,
    )


async def begin_setup(db: AsyncSession, user: User, settings: Settings) -> tuple[bytes, str]:
    """Segredo pendente novo (substitui o anterior). Devolve o segredo e o otpauth://."""
    cipher = cipher_from(settings)
    if cipher is None:
        raise MfaError("mfa_indisponivel")
    if user.mfa_enabled_at is not None:
        raise MfaError("mfa_ja_ativa")
    secret = secrets.token_bytes(SECRET_BYTES)
    user.mfa_pending_enc = cipher.encrypt(user.id, FIELD, b32(secret))
    await db.commit()
    return secret, otpauth_uri(secret, settings.mfa_issuer, user.email)


def _decrypt(settings: Settings, user: User, blob: bytes | None) -> bytes:
    cipher = cipher_from(settings)
    if cipher is None or blob is None:
        raise MfaError("mfa_indisponivel")
    try:
        text = cipher.decrypt(user.id, FIELD, blob)
    except CipherError:
        raise MfaError("mfa_indisponivel") from None
    return base64.b32decode(text + "=" * (-len(text) % 8))


async def count_fail(redis: Redis, user_id: uuid.UUID) -> None:
    key = fails_key(user_id)
    n = await redis.incr(key)
    if n == 1:
        await redis.expire(key, FAIL_WINDOW_S)


async def check_fails(redis: Redis, user_id: uuid.UUID) -> None:
    n = await redis.get(fails_key(user_id))
    if n is not None and int(n) >= MAX_FAILS_PER_USER:
        raise MfaError("tentativas_demais")


async def _store_codes(db: AsyncSession, user: User, now: datetime) -> list[str]:
    await db.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user.id))
    codes = new_recovery_codes()
    for c in codes:
        db.add(RecoveryCode(user_id=user.id, code_hash=recovery_hash(c), created_at=now))
    return codes


async def _revoke_others(db: AsyncSession, user_id: uuid.UUID, keep: uuid.UUID) -> None:
    await db.execute(
        update(UserSession)
        .where(
            UserSession.user_id == user_id,
            UserSession.id != keep,
            UserSession.revoked_at.is_(None),
        )
        .values(revoked_at=utcnow())
    )


async def confirm_setup(
    db: AsyncSession,
    redis: Redis,
    user: User,
    session: UserSession,
    code: str,
    settings: Settings,
    now: datetime | None = None,
) -> list[str]:
    now = now or utcnow()
    if user.mfa_enabled_at is not None:
        raise MfaError("mfa_ja_ativa")
    if user.mfa_pending_enc is None:
        raise MfaError("sem_ativacao_pendente")
    await check_fails(redis, user.id)
    secret = _decrypt(settings, user, user.mfa_pending_enc)
    step = match_totp(secret, code, now, None)
    if step is None:
        await count_fail(redis, user.id)
        raise MfaError("codigo_invalido")
    user.mfa_secret_enc = user.mfa_pending_enc
    user.mfa_pending_enc = None
    user.mfa_enabled_at = now
    user.mfa_last_step = step
    session.mfa_verified_at = now
    codes = await _store_codes(db, user, now)
    await _revoke_others(db, user.id, session.id)
    _event(db, user, "mfa.ativada", session.id)
    await db.commit()
    return codes


async def check_code(
    db: AsyncSession,
    user: User,
    code: str,
    settings: Settings,
    session_id: uuid.UUID | None,
    now: datetime | None = None,
) -> bool:
    """Confere um código do aplicativo ou de recuperação e o gasta (na transação aberta).

    Um código do aplicativo já usado, ou um de recuperação já usado, não vale de novo, mesmo
    em duas requisições ao mesmo tempo (UPDATE condicional)."""
    now = now or utcnow()
    if user.mfa_enabled_at is None:
        raise MfaError("mfa_nao_ativa")
    if is_totp_code(code):
        secret = _decrypt(settings, user, user.mfa_secret_enc)
        step = match_totp(secret, code, now, user.mfa_last_step)
        if step is None:
            return False
        won = await db.scalar(
            update(User)
            .where(
                User.id == user.id,
                (User.mfa_last_step.is_(None)) | (User.mfa_last_step < step),
            )
            .values(mfa_last_step=step)
            .returning(User.id)
        )
        return won is not None
    used = await db.scalar(
        update(RecoveryCode)
        .where(
            RecoveryCode.user_id == user.id,
            RecoveryCode.code_hash == recovery_hash(code),
            RecoveryCode.used_at.is_(None),
        )
        .values(used_at=now)
        .returning(RecoveryCode.id)
    )
    if used is None:
        return False
    _event(db, user, "mfa.codigo_recuperacao_usado", session_id)
    return True


async def _require_code(
    db: AsyncSession,
    redis: Redis,
    user: User,
    code: str,
    settings: Settings,
    session_id: uuid.UUID,
) -> None:
    user_id = user.id  # o rollback abaixo expira o objeto: não ler atributos depois dele
    await check_fails(redis, user_id)
    if not await check_code(db, user, code, settings, session_id):
        await db.rollback()
        await count_fail(redis, user_id)
        raise MfaError("codigo_invalido")


async def regenerate_codes(
    db: AsyncSession,
    redis: Redis,
    user: User,
    session: UserSession,
    code: str,
    settings: Settings,
) -> list[str]:
    await _require_code(db, redis, user, code, settings, session.id)
    codes = await _store_codes(db, user, utcnow())
    _event(db, user, "mfa.codigos_gerados", session.id)
    await db.commit()
    return codes


async def disable(
    db: AsyncSession,
    redis: Redis,
    user: User,
    session: UserSession,
    code: str,
    settings: Settings,
) -> None:
    await _require_code(db, redis, user, code, settings, session.id)
    await _turn_off(db, user, session.id)
    await _revoke_others(db, user.id, session.id)
    await db.commit()


async def _turn_off(db: AsyncSession, user: User, session_id: uuid.UUID | None) -> None:
    user.mfa_secret_enc = None
    user.mfa_pending_enc = None
    user.mfa_enabled_at = None
    user.mfa_last_step = None
    await db.execute(delete(RecoveryCode).where(RecoveryCode.user_id == user.id))
    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.mfa_verified_at.is_not(None))
        .values(mfa_verified_at=None)
    )
    _event(db, user, "mfa.desativada", session_id)


async def disable_by_support(db: AsyncSession, email: str) -> bool:
    """Comando do servidor (ADR-0039 §9): pessoa perdeu celular e códigos. Encerra as sessões."""
    user = await db.scalar(select(User).where(User.email == email.strip().lower()))
    if user is None or user.mfa_enabled_at is None:
        return False
    await _turn_off(db, user, None)
    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=utcnow())
    )
    await db.commit()
    return True


# ---------- desafio do login ----------


async def new_challenge(redis: Redis, user_id: uuid.UUID, now: datetime) -> tuple[str, datetime]:
    challenge = secrets.token_urlsafe(32)
    await redis.set(
        challenge_key(challenge),
        json.dumps({"user": str(user_id), "erros": 0}),
        ex=CHALLENGE_TTL_S,
    )
    return challenge, now + timedelta(seconds=CHALLENGE_TTL_S)


async def challenge_user(redis: Redis, challenge: str) -> uuid.UUID | None:
    raw = await redis.get(challenge_key(challenge))
    if raw is None:
        return None
    return uuid.UUID(json.loads(raw)["user"])


async def challenge_failed(redis: Redis, challenge: str) -> None:
    """Conta um erro; no quinto, o desafio some (volta para a senha)."""
    key = challenge_key(challenge)
    raw = await redis.get(key)
    if raw is None:
        return
    data = json.loads(raw)
    data["erros"] += 1
    if data["erros"] >= CHALLENGE_MAX_FAILS:
        await redis.delete(key)
    else:
        await redis.set(key, json.dumps(data), keepttl=True)


async def consume_challenge(redis: Redis, challenge: str) -> bool:
    """O desafio vale uma vez: só quem conseguir apagar segue."""
    return bool(await redis.delete(challenge_key(challenge)))
