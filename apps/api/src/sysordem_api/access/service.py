"""Regras de convites e recuperação de senha (FND-004, ADR-0028)."""

import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from redis.asyncio import Redis
from sqlalchemy import ColumnElement, delete, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.access.models import PasswordReset, TenantInvite
from sysordem_api.access.schemas import InviteAcceptOut, InviteCreate, InviteLookupOut, InviteOut
from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.auth import passwords
from sysordem_api.auth.deps import CurrentSession
from sysordem_api.auth.models import User, UserSession
from sysordem_api.auth.service import IssuedSession, hash_token, issue_session, normalize_email
from sysordem_api.config import Settings
from sysordem_api.db import set_rls_context, utcnow
from sysordem_api.mailer import Mail, Mailer, try_send
from sysordem_api.plans import service as plans
from sysordem_api.tenants.deps import TenantContext
from sysordem_api.tenants.models import Tenant, TenantMembership

INVITE_DAYS = 7
RESET_HOURS = 1
FUSO = ZoneInfo("America/Sao_Paulo")
ROLE_NAMES = {"dono": "dono(a)", "administrador": "administrador(a)", "equipe": "equipe"}


class AccessError(Exception):
    """Regra violada; o código vira o `code` do erro HTTP."""

    def __init__(self, code: str, retry_after_s: int | None = None) -> None:
        super().__init__(code)
        self.code = code
        self.retry_after_s = retry_after_s


def new_token() -> tuple[str, bytes]:
    token = secrets.token_urlsafe(32)
    return token, hash_token(token)


def link(cfg: Settings, path: str, token: str) -> str:
    """Token no fragmento: o navegador não o envia a servidores nem a logs."""
    return f"{cfg.app_base_url.rstrip('/')}/{path}#token={token}"


# ---------- limite de tentativas (sem login) ----------


async def check_limit(redis: Redis, key: str, maximum: int, window_s: int) -> None:
    """Conta a tentativa; acima do máximo, 429 com o tempo de espera. Erro do Redis sobe
    (quem chama responde 503: falha fechada, como no login)."""
    full = f"acesso:{key}"
    async with redis.pipeline(transaction=True) as pipe:
        pipe.incr(full)
        pipe.expire(full, window_s, nx=True)
        pipe.ttl(full)
        count, _, ttl = await pipe.execute()
    if int(count) > maximum:
        raise AccessError("tentativas_demais", int(ttl) if int(ttl) > 0 else window_s)


# ---------- convites ----------


def _invite_out(inv: TenantInvite) -> InviteOut:
    return InviteOut(
        id=inv.id,
        email=inv.email,
        role=inv.role,  # type: ignore[arg-type]
        invited_by=inv.invited_by,
        created_at=inv.created_at,
        expires_at=inv.expires_at,
        email_sent=inv.email_sent_at is not None,
    )


def _pending(tenant_id: uuid.UUID) -> list[ColumnElement[bool]]:
    return [
        TenantInvite.tenant_id == tenant_id,
        TenantInvite.accepted_at.is_(None),
        TenantInvite.revoked_at.is_(None),
    ]


def invite_mail(
    to: str, inviter: str, tenant_name: str, role: str, url: str, until: datetime
) -> Mail:
    prazo = until.astimezone(FUSO).strftime("%d/%m/%Y")
    texto = (
        "Olá!\n\n"
        f"{inviter} convidou você para entrar na equipe da {tenant_name} no Ordem+ "
        f"como {ROLE_NAMES.get(role, role)}.\n\n"
        f"Para aceitar, abra o link abaixo (vale até {prazo}):\n{url}\n\n"
        "Se você não esperava este convite, é só ignorar este e-mail."
    )
    return Mail(to=to, subject=f"Convite para a equipe da {tenant_name} no Ordem+", text=texto)


def reset_mail(to: str, url: str) -> Mail:
    texto = (
        "Olá!\n\n"
        "Recebemos um pedido para trocar a senha da sua conta no Ordem+.\n\n"
        "Para criar uma senha nova, abra o link abaixo. Ele vale por 1 hora e só pode ser usado "
        f"uma vez:\n{url}\n\n"
        "Se não foi você, ignore este e-mail: sua senha continua a mesma."
    )
    return Mail(to=to, subject="Trocar a senha do Ordem+", text=texto)


async def create_invite(
    db: AsyncSession, ctx: TenantContext, body: InviteCreate, cfg: Settings, mailer: Mailer | None
) -> InviteOut:
    if body.role == "dono" and ctx.role != "dono":
        raise AccessError("sem_permissao")
    email = normalize_email(body.email)
    member = await db.scalar(
        select(TenantMembership.user_id)
        .join(User, User.id == TenantMembership.user_id)
        .where(TenantMembership.tenant_id == ctx.tenant_id, User.email == email)
    )
    if member is not None:
        raise AccessError("ja_e_membro")
    previous = await db.scalar(
        select(TenantInvite).where(*_pending(ctx.tenant_id), TenantInvite.email == email)
    )
    now = utcnow()
    if previous is not None:
        if previous.role == "dono" and ctx.role != "dono":
            raise AccessError("sem_permissao")
        previous.revoked_at = now
        await db.flush()  # libera o índice de convite pendente antes do novo
    # Plano (ADR-0040): o convite pendente já ocupa a vaga; o reenvio acima liberou a dele.
    await plans.check(db, ctx.tenant, operational=True, slot="usuarios")
    token, token_hash = new_token()
    inv = TenantInvite(
        id=uuid.uuid4(),
        tenant_id=ctx.tenant_id,
        email=email,
        role=body.role,
        token_hash=token_hash,
        invited_by=ctx.user.id,
        created_at=now,
        expires_at=now + timedelta(days=INVITE_DAYS),
    )
    db.add(inv)
    # O e-mail convidado não vai para a auditoria (dado pessoal): só o papel.
    record(
        db,
        tenant_id=ctx.tenant_id,
        actor=ctx.actor,
        action=AuditAction.MEMBRO_CONVIDADO,
        entity_type="convite",
        entity_id=inv.id,
        changes={"role": body.role, "reenvio": previous is not None},
    )
    await db.commit()
    mail = invite_mail(
        email,
        ctx.user.name,
        ctx.tenant.name,
        body.role,
        link(cfg, "convite", token),
        inv.expires_at,
    )
    if await try_send(mailer, mail):
        inv.email_sent_at = utcnow()
        await db.commit()
    return _invite_out(inv)


async def list_invites(db: AsyncSession, tenant_id: uuid.UUID) -> list[InviteOut]:
    rows = await db.scalars(
        select(TenantInvite)
        .where(*_pending(tenant_id), TenantInvite.expires_at > utcnow())
        .order_by(TenantInvite.created_at)
    )
    return [_invite_out(i) for i in rows]


async def cancel_invite(db: AsyncSession, ctx: TenantContext, invite_id: uuid.UUID) -> None:
    inv = await db.scalar(
        select(TenantInvite)
        .where(*_pending(ctx.tenant_id), TenantInvite.id == invite_id)
        .with_for_update()
    )
    if inv is None:
        raise AccessError("convite_nao_encontrado")
    if inv.role == "dono" and ctx.role != "dono":
        raise AccessError("sem_permissao")
    inv.revoked_at = utcnow()
    record(
        db,
        tenant_id=ctx.tenant_id,
        actor=ctx.actor,
        action=AuditAction.CONVITE_CANCELADO,
        entity_type="convite",
        entity_id=inv.id,
        changes={"role": inv.role},
    )
    await db.commit()


async def _invite_by_token(db: AsyncSession, token: str) -> TenantInvite:
    """Acha o convite válido pelo token, sem empresa ativa (política `consulta_convite`), e liga
    o RLS da empresa dele. Desconhecido, vencido, cancelado ou usado: o mesmo erro."""
    token_hash = hash_token(token)
    await db.execute(
        text("SELECT set_config('app.invite_token_hash', :h, true)"), {"h": token_hash.hex()}
    )
    tenant_id = await db.scalar(
        select(TenantInvite.tenant_id).where(TenantInvite.token_hash == token_hash)
    )
    if tenant_id is None:
        raise AccessError("convite_invalido")
    await set_rls_context(db, None, tenant_id)
    inv = await db.scalar(
        select(TenantInvite)
        .where(TenantInvite.tenant_id == tenant_id, TenantInvite.token_hash == token_hash)
        .with_for_update()
    )
    now = utcnow()
    if inv is None or inv.accepted_at or inv.revoked_at or inv.expires_at <= now:
        raise AccessError("convite_invalido")
    return inv


async def lookup_invite(db: AsyncSession, token: str) -> InviteLookupOut:
    inv = await _invite_by_token(db, token)
    tenant_name = await db.scalar(select(Tenant.name).where(Tenant.id == inv.tenant_id))
    exists = await db.scalar(select(User.id).where(User.email == inv.email))
    out = InviteLookupOut(
        tenant_name=tenant_name or "",
        email=inv.email,
        role=inv.role,  # type: ignore[arg-type]
        expires_at=inv.expires_at,
        account_exists=exists is not None,
    )
    await db.rollback()  # só leitura: solta a trava do convite
    return out


@dataclass(frozen=True)
class Accepted:
    out: InviteAcceptOut
    issued: IssuedSession | None


async def accept_invite(
    db: AsyncSession,
    token: str,
    name: str | None,
    password: str | None,
    session: CurrentSession | None,
    cfg: Settings,
    request_id: str,
) -> Accepted:
    inv = await _invite_by_token(db, token)
    created = False
    if session is not None:
        if session.user.email != inv.email:
            raise AccessError("convite_de_outro_email")
        user = session.user
    else:
        if await db.scalar(select(User.id).where(User.email == inv.email)) is not None:
            raise AccessError("entre_para_aceitar")
        if not name or not name.strip() or not password:
            raise AccessError("dados_invalidos")
        user = User(
            id=uuid.uuid4(),
            email=inv.email,
            name=name.strip(),
            password_hash=passwords.hash_password(password),
        )
        db.add(user)
        created = True
    member = await db.scalar(
        select(TenantMembership.user_id).where(
            TenantMembership.tenant_id == inv.tenant_id, TenantMembership.user_id == user.id
        )
    )
    if member is not None:
        raise AccessError("ja_e_membro")
    await set_rls_context(db, user.id, inv.tenant_id)
    await plans.ensure_seat_on_accept(db, inv.tenant_id)
    db.add(TenantMembership(tenant_id=inv.tenant_id, user_id=user.id, role=inv.role))
    inv.accepted_at = utcnow()
    inv.accepted_by = user.id
    record(
        db,
        tenant_id=inv.tenant_id,
        actor=Actor(user_id=user.id, origin="api", request_id=request_id),
        action=AuditAction.MEMBRO_ENTROU,
        entity_type="convite",
        entity_id=inv.id,
        changes={"role": inv.role, "conta_criada": created},
    )
    try:
        await db.commit()
    except IntegrityError:  # aceite simultâneo ou conta criada no mesmo instante
        await db.rollback()
        raise AccessError("convite_invalido") from None
    out = InviteAcceptOut(tenant_id=inv.tenant_id, role=inv.role, account_created=created)  # type: ignore[arg-type]
    issued = None
    if created:
        issued = await issue_session(db, user, cfg)
        await db.execute(
            update(UserSession)
            .where(UserSession.id == issued.session.id)
            .values(active_tenant_id=out.tenant_id)
        )
        await db.commit()
    elif session is not None:
        await db.execute(
            update(UserSession)
            .where(UserSession.id == session.session.id)
            .values(active_tenant_id=out.tenant_id)
        )
        await db.commit()
    return Accepted(out=out, issued=issued)


# ---------- troca de senha ----------


async def request_reset(db: AsyncSession, email: str, cfg: Settings) -> Mail | None:
    """Cria o link para a conta ativa com esse e-mail e devolve o e-mail a enviar (ou `None`).
    Pedir de novo invalida o link anterior."""
    user = await db.scalar(
        select(User).where(User.email == normalize_email(email), User.is_active.is_(True))
    )
    if user is None:
        return None
    await db.execute(
        delete(PasswordReset).where(
            PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None)
        )
    )
    token, token_hash = new_token()
    now = utcnow()
    db.add(
        PasswordReset(
            user_id=user.id,
            token_hash=token_hash,
            created_at=now,
            expires_at=now + timedelta(hours=RESET_HOURS),
        )
    )
    to = user.email
    await db.commit()
    return reset_mail(to, link(cfg, "nova-senha", token))


async def confirm_reset(db: AsyncSession, token: str, new_password: str) -> None:
    now = utcnow()
    reset = await db.scalar(
        select(PasswordReset).where(PasswordReset.token_hash == hash_token(token)).with_for_update()
    )
    if reset is None or reset.used_at is not None or reset.expires_at <= now:
        raise AccessError("token_invalido")
    user = await db.scalar(select(User).where(User.id == reset.user_id, User.is_active.is_(True)))
    if user is None:
        raise AccessError("token_invalido")
    user.password_hash = passwords.hash_password(new_password)
    reset.used_at = now
    await db.execute(
        delete(PasswordReset).where(
            PasswordReset.user_id == user.id, PasswordReset.used_at.is_(None)
        )
    )
    # Senha nova encerra todas as sessões abertas (inclusive a de quem roubou a antiga).
    await db.execute(
        update(UserSession)
        .where(UserSession.user_id == user.id, UserSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    await db.commit()


# ---------- cadastro aberto (ADR-0043) ----------


async def signup(
    db: AsyncSession, name: str, email: str, password: str, cfg: Settings
) -> IssuedSession:
    """Cria a conta (sem empresa) e já abre a sessão. E-mail com conta: `email_ja_cadastrado`."""
    email = normalize_email(email)
    if await db.scalar(select(User.id).where(User.email == email)) is not None:
        raise AccessError("email_ja_cadastrado")
    user = User(
        id=uuid.uuid4(),
        email=email,
        name=name.strip(),
        password_hash=passwords.hash_password(password),
    )
    db.add(user)
    try:
        await db.commit()
    except IntegrityError:  # dois cadastros com o mesmo e-mail no mesmo instante
        await db.rollback()
        raise AccessError("email_ja_cadastrado") from None
    return await issue_session(db, user, cfg)
