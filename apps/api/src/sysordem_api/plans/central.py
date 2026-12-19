"""API de administração para a Central SysOrdem (ADR-0040, contrato `sysordem.product.admin/v1`).

A Central vende e cobra (proposta → contrato → Asaas). Aqui ela vê as empresas, define plano e
prazo, dá tolerância, bloqueia, suspende e cria empresa para contrato novo. A loja não fala com
o Asaas nem guarda dado de pagamento. Mesmo desenho do Remote Support e do Concursos:

1. Só de dentro do servidor: a chamada que passou pelo nginx (com `X-Forwarded-For` ou
   `X-Real-IP`) recebe 404. A Central chama `http://127.0.0.1:<PORTA_API>`.
2. HMAC-SHA256 com `API_CENTRAL_ADMIN_SECRET` sobre
   `<ts>.<nonce>.<MÉTODO> <caminho?consulta>.<operador>.<corpo>`, janela de 300 s.
3. Nonce de uso único no Redis; 240 chamadas por minuto.
4. O perfil do operador da Central é conferido de novo aqui.
5. Toda escrita vai para `central_audit_log` (com o operador) e, se for de uma empresa, também
   para a auditoria dela (origem `central`).

A Central nunca lê clientes finais, pedidos, produtos ou pagamentos: só a empresa contratante,
plano, situação e contagens de uso. Fora do contrato OpenAPI público (não é da faixa B).
"""

import base64
import binascii
import hashlib
import hmac
import json
import logging
import re
import time
import uuid
from datetime import date, datetime, timedelta
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, EmailStr, Field, ValidationError, field_validator
from redis.exceptions import RedisError
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.access import service as access
from sysordem_api.access.models import TenantInvite
from sysordem_api.audit.service import Actor, AuditAction, record
from sysordem_api.auth.deps import DbDep, RedisDep, SettingsDep
from sysordem_api.auth.models import User
from sysordem_api.auth.service import normalize_email
from sysordem_api.db import set_rls_context, utcnow
from sysordem_api.mailer import MailerDep, try_send
from sysordem_api.plans import service as plans
from sysordem_api.plans.models import CentralAuditEntry, Plan
from sysordem_api.plans.schemas import FEATURES, LIMIT_KEYS
from sysordem_api.tenants.models import Tenant, TenantMembership
from sysordem_api.tenants.schemas import RESERVED_SLUGS, SLUG_RE

CONTRACT = "sysordem.product.admin/v1"
WINDOW_SECONDS = 300
BODY_MAX = 20_000
CALLS_PER_MINUTE = 240
MIN_SECRET = 32
NONCE = re.compile(r"^[A-Za-z0-9_-]{16,64}$")
PLAN_CODE = re.compile(r"^[a-z0-9](?:[a-z0-9-]{0,38}[a-z0-9])?$")

# Perfis da Central → o que podem fazer aqui (a Central confere antes de chamar; aqui de novo).
GRANTS: dict[str, frozenset[str]] = {
    "ler": frozenset({"admin", "finance", "support", "operations", "commercial", "viewer"}),
    "empresas": frozenset({"admin", "commercial", "finance"}),
    "acesso": frozenset({"admin", "finance"}),
    "planos": frozenset({"admin", "finance"}),
    "situacao": frozenset({"admin"}),
    "auditoria": frozenset({"admin"}),
}

log = logging.getLogger("sysordem.central_admin")


class CentralError(Exception):
    """Erro no formato que a Central lê (`{"erro": ...}`)."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


async def central_error_handler(_request: Request, exc: Exception) -> JSONResponse:
    if not isinstance(exc, CentralError):  # registrado só para CentralError
        raise exc
    return JSONResponse({"erro": exc.message}, status_code=exc.status)


class Operator(BaseModel):
    usuario: str
    nome: str
    perfil: str


def from_inside(request: Request) -> bool:
    """O nginx da loja sempre põe `X-Forwarded-For`; a Central, chamando a porta local, não."""
    return "x-forwarded-for" not in request.headers and "x-real-ip" not in request.headers


def signature(secret: str, text_: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), text_, hashlib.sha256).hexdigest()


def signed_text(ts: str, nonce: str, method: str, path: str, operator: str, body: bytes) -> bytes:
    return f"{ts}.{nonce}.{method} {path}.{operator}.".encode() + body


def parse_operator(raw: str) -> Operator:
    try:
        data = json.loads(base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)))
        return Operator(
            usuario=str(data["usuario"])[:60],
            nome=str(data.get("nome") or data["usuario"])[:120],
            perfil=str(data["perfil"])[:30],
        )
    except (ValueError, KeyError, TypeError, binascii.Error, ValidationError) as e:
        raise CentralError(400, "Operador da Central não informado.") from e


async def operator(request: Request, settings: SettingsDep, redis: RedisDep) -> Operator:
    if not from_inside(request):
        raise CentralError(404, "Não encontrado.")
    secret = (
        settings.central_admin_secret.get_secret_value() if settings.central_admin_secret else ""
    )
    if len(secret) < MIN_SECRET:
        raise CentralError(
            503, "Integração com a Central não configurada (API_CENTRAL_ADMIN_SECRET)."
        )
    body = await request.body()
    if len(body) > BODY_MAX:
        raise CentralError(413, "Solicitação muito grande.")
    h = request.headers
    ts, nonce = h.get("x-sysordem-timestamp") or "", h.get("x-sysordem-nonce") or ""
    op_raw, sig = h.get("x-sysordem-operator") or "", h.get("x-sysordem-signature") or ""
    path = request.url.path + (f"?{request.url.query}" if request.url.query else "")
    fresh = ts.isdigit() and abs(time.time() - int(ts)) <= WINDOW_SECONDS
    expected = signature(secret, signed_text(ts, nonce, request.method, path, op_raw, body))
    if not NONCE.fullmatch(nonce) or not fresh or not hmac.compare_digest(expected, sig):
        log.info("central_assinatura_invalida", extra={"path": request.url.path})
        raise CentralError(401, "Assinatura inválida.")
    try:
        minute = f"central:rl:{int(time.time() // 60)}"
        async with redis.pipeline(transaction=True) as pipe:
            pipe.incr(minute)
            pipe.expire(minute, 120)
            pipe.set(f"central:nonce:{nonce}", "1", nx=True, ex=WINDOW_SECONDS * 2)
            calls, _, fresh_nonce = await pipe.execute()
    except RedisError as e:
        raise CentralError(503, "Serviço temporariamente indisponível.") from e
    if int(calls) > CALLS_PER_MINUTE:
        raise CentralError(429, "Muitas chamadas. Aguarde um instante.")
    if not fresh_nonce:
        raise CentralError(409, "Chamada repetida.")
    return parse_operator(op_raw)


def can(action: str) -> Any:
    async def _dep(op: Annotated[Operator, Depends(operator)]) -> Operator:
        if op.perfil not in GRANTS[action]:
            raise CentralError(403, "Seu perfil na Central não permite esta ação.")
        return op

    return _dep


Reader = Annotated[Operator, Depends(can("ler"))]
Creator = Annotated[Operator, Depends(can("empresas"))]
Billing = Annotated[Operator, Depends(can("acesso"))]
Planner = Annotated[Operator, Depends(can("planos"))]
Suspender = Annotated[Operator, Depends(can("situacao"))]
Auditor = Annotated[Operator, Depends(can("auditoria"))]

router = APIRouter(prefix="/api/central/v1", tags=["central"], include_in_schema=False)


# ---------- modelos ----------


class PlanoRef(BaseModel):
    codigo: str
    nome: str


class EmpresaOut(BaseModel):
    slug: str
    nome: str
    status: str  # ACTIVE | SUSPENDED (suspensão administrativa)
    situacao_cobranca: str  # ACTIVE | GRACE | BLOCKED
    plano: PlanoRef
    em_teste: bool
    contrato_ref: str | None
    acesso_ate: date | None
    tolerancia_dias: int
    tolerancia_ate: date | None
    bloqueada_pela_central: bool
    uso: dict[str, int]
    limites: dict[str, int | None]
    criada_em: datetime


class AdminIn(BaseModel):
    nome: str = Field(min_length=2, max_length=120)
    email: EmailStr


class EmpresaIn(BaseModel):
    nome: str = Field(min_length=2, max_length=120)
    slug: str = Field(min_length=3, max_length=40)
    plano: str = plans.DEFAULT_PLAN
    contrato_ref: str | None = Field(default=None, max_length=60)
    acesso_ate: date | None = None
    tolerancia_dias: int = Field(default=7, ge=0, le=60)
    admin: AdminIn

    @field_validator("slug")
    @classmethod
    def _slug(cls, v: str) -> str:
        if not SLUG_RE.match(v) or "--" in v or v in RESERVED_SLUGS:
            raise ValueError("endereço inválido ou reservado")
        return v


class AcessoIn(BaseModel):
    acao: Literal["definir", "somar", "tolerancia", "bloquear", "sem-prazo"]
    acesso_ate: date | None = None
    meses: int = Field(default=1, ge=1, le=36)
    dias: int | None = Field(default=None, ge=0, le=60)
    plano: str | None = None
    contrato_ref: str | None = Field(default=None, max_length=60)
    motivo: str | None = Field(default=None, max_length=500)


class SituacaoIn(BaseModel):
    status: Literal["ACTIVE", "SUSPENDED"]
    motivo: str = Field(min_length=3, max_length=500)


class PlanoIn(BaseModel):
    nome: str = Field(min_length=2, max_length=80)
    # Limite ausente: num plano novo, sem limite; num plano que já existe, fica o que estava
    # (uma Central que ainda não conhece um limite novo, como `ia_fotos_mes`, não o apaga).
    limites: dict[str, int | None] = Field(default_factory=dict)
    recursos: list[str] = Field(default_factory=list)

    @field_validator("limites")
    @classmethod
    def _limites(cls, v: dict[str, int | None]) -> dict[str, int | None]:
        unknown = set(v) - set(LIMIT_KEYS)
        if unknown:
            raise ValueError(f"limite desconhecido: {', '.join(sorted(unknown))}")
        if any(n is not None and n < 0 for n in v.values()):
            raise ValueError("limite negativo")
        return {k: v[k] for k in LIMIT_KEYS if k in v}

    @field_validator("recursos")
    @classmethod
    def _recursos(cls, v: list[str]) -> list[str]:
        unknown = set(v) - set(FEATURES)
        if unknown:
            raise ValueError(f"recurso desconhecido: {', '.join(sorted(unknown))}")
        return [f for f in FEATURES if f in v]


class PlanosIn(BaseModel):
    planos: dict[str, PlanoIn] = Field(min_length=1, max_length=30)

    @field_validator("planos")
    @classmethod
    def _codigos(cls, v: dict[str, PlanoIn]) -> dict[str, PlanoIn]:
        bad = [c for c in v if not PLAN_CODE.fullmatch(c)]
        if bad:
            raise ValueError(f"código de plano inválido: {', '.join(bad)}")
        return v


async def parse[M: BaseModel](request: Request, model: type[M]) -> M:
    try:
        return model.model_validate_json(await request.body())
    except ValidationError as e:
        first = e.errors()[0]
        where = ".".join(str(p) for p in first["loc"]) or "corpo"
        raise CentralError(400, f"Dados inválidos em {where}: {first['msg']}.") from None


# ---------- leitura das empresas ----------


async def _platform_read(db: AsyncSession) -> None:
    """Liga a leitura da lista de empresas (política `empresas_rotina`, só `tenants`)."""
    await set_rls_context(db, None, None)
    await db.execute(text("SELECT set_config('app.rotina_sistema', 'on', true)"))


async def _all(db: AsyncSession) -> list[Tenant]:
    await _platform_read(db)
    return list((await db.scalars(select(Tenant).order_by(Tenant.created_at))).all())


async def _by_slug(db: AsyncSession, slug: str) -> Tenant:
    await _platform_read(db)
    tenant = await db.scalar(select(Tenant).where(Tenant.slug == slug))
    if tenant is None:
        raise CentralError(404, "Empresa não encontrada.")
    await set_rls_context(db, None, tenant.id)  # daqui em diante, só esta empresa
    return tenant


async def _plans(db: AsyncSession) -> dict[str, Plan]:
    return {p.code: p for p in (await db.scalars(select(Plan))).all()}


async def _plan(db: AsyncSession, code: str) -> Plan:
    plan = await db.get(Plan, code)
    if plan is None:
        raise CentralError(400, f"Plano {code} não existe. Cadastre em PUT /planos.")
    return plan


async def _empresa(db: AsyncSession, t: Tenant, plan: Plan, day: date) -> EmpresaOut:
    await set_rls_context(db, None, t.id)  # contagens com o RLS da empresa
    used = await plans.usage(db, t.id, day)
    info = plans.billing(t, day)
    return EmpresaOut(
        slug=t.slug,
        nome=t.name,
        status=t.status,
        situacao_cobranca=info.situation,
        plano=PlanoRef(codigo=plan.code, nome=plan.name),
        em_teste=t.trial,
        contrato_ref=t.contract_ref,
        acesso_ate=t.access_until,
        tolerancia_dias=t.grace_days,
        tolerancia_ate=info.grace_until,
        bloqueada_pela_central=t.blocked_by_central,
        uso=used,
        limites={k: plans.limit_of(plan, k) for k in LIMIT_KEYS},
        criada_em=t.created_at,
    )


def _audit(
    db: AsyncSession,
    op: Operator,
    action: str,
    *,
    slug: str | None = None,
    changes: dict[str, Any] | None = None,
    reason: str | None = None,
    tenant_id: uuid.UUID | None = None,
    tenant_action: AuditAction = AuditAction.ASSINATURA_ALTERADA,
    request_id: str = "",
) -> None:
    db.add(
        CentralAuditEntry(
            operator_user=op.usuario,
            operator_name=op.nome,
            operator_profile=op.perfil,
            action=action,
            tenant_slug=slug,
            changes=changes,
            reason=reason,
        )
    )
    if tenant_id is not None:
        record(
            db,
            tenant_id=tenant_id,
            actor=Actor(user_id=None, origin="central", request_id=request_id),
            action=tenant_action,
            entity_type="empresa",
            entity_id=tenant_id,
            changes={**(changes or {}), "operador": op.usuario, "perfil": op.perfil},
            reason=reason,
        )


# ---------- rotas ----------


@router.get("/resumo")
async def resumo(_op: Reader, db: DbDep) -> dict[str, Any]:
    day = plans.today()
    tenants = await _all(db)
    por_situacao = {"ACTIVE": 0, "GRACE": 0, "BLOCKED": 0, "SUSPENDED": 0}
    por_plano: dict[str, int] = {}
    for t in tenants:
        key = "SUSPENDED" if t.status == "SUSPENDED" else plans.billing(t, day).situation
        por_situacao[key] += 1
        por_plano[t.plan_code] = por_plano.get(t.plan_code, 0) + 1
    return {
        "contrato": CONTRACT,
        "empresas": len(tenants),
        "por_situacao": por_situacao,
        "por_plano": por_plano,
        "em_teste": sum(1 for t in tenants if t.trial),
    }


@router.get("/empresas")
async def empresas(
    _op: Reader,
    db: DbDep,
    busca: Annotated[str | None, Query(max_length=80)] = None,
    situacao: Annotated[Literal["ACTIVE", "GRACE", "BLOCKED", "SUSPENDED"] | None, Query()] = None,
) -> list[EmpresaOut]:
    day = plans.today()
    tenants, catalog = await _all(db), await _plans(db)
    termo = (busca or "").strip().lower()
    out: list[EmpresaOut] = []
    for t in tenants:
        if termo and not any(termo in (v or "").lower() for v in (t.name, t.slug, t.contract_ref)):
            continue
        key = "SUSPENDED" if t.status == "SUSPENDED" else plans.billing(t, day).situation
        if situacao and key != situacao:
            continue
        out.append(await _empresa(db, t, catalog[t.plan_code], day))
    return out


@router.get("/empresas/{slug}")
async def empresa(slug: str, _op: Reader, db: DbDep) -> EmpresaOut:
    tenant = await _by_slug(db, slug)
    return await _empresa(db, tenant, await _plan(db, tenant.plan_code), plans.today())


@router.post("/empresas", status_code=201)
async def criar_empresa(
    request: Request, op: Creator, db: DbDep, settings: SettingsDep, mailer: MailerDep
) -> dict[str, Any]:
    body = await parse(request, EmpresaIn)
    plan = await _plan(db, body.plano)
    tenant_id = uuid.uuid4()
    await set_rls_context(db, None, tenant_id)  # as políticas só deixam inserir nela
    tenant = Tenant(
        id=tenant_id,
        name=body.nome.strip(),
        slug=body.slug,
        plan_code=plan.code,
        access_until=body.acesso_ate,
        grace_days=body.tolerancia_dias,
        contract_ref=body.contrato_ref,
    )
    db.add(tenant)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise CentralError(409, "Esse endereço (slug) já está em uso.") from None

    email = normalize_email(str(body.admin.email))
    user_id = await db.scalar(select(User.id).where(User.email == email))
    token: str | None = None
    invite: TenantInvite | None = None
    if user_id is not None:
        db.add(TenantMembership(tenant_id=tenant_id, user_id=user_id, role="dono"))
    else:
        token, token_hash = access.new_token()
        now = utcnow()
        invite = TenantInvite(
            id=uuid.uuid4(),
            tenant_id=tenant_id,
            email=email,
            role="dono",
            token_hash=token_hash,
            invited_by=None,
            created_at=now,
            expires_at=now + timedelta(days=access.INVITE_DAYS),
        )
        db.add(invite)
    changes = {
        "slug": body.slug,
        "plano": plan.code,
        "acesso_ate": str(body.acesso_ate) if body.acesso_ate else None,
        "contrato_ref": body.contrato_ref,
        "nova_conta": user_id is None,
    }
    _audit(
        db,
        op,
        "empresa.criada",
        slug=body.slug,
        changes=changes,
        tenant_id=tenant_id,
        tenant_action=AuditAction.EMPRESA_CRIADA,
        request_id=request.state.request_id,
    )
    out = await _empresa(db, tenant, plan, plans.today())
    await db.commit()

    convite_url = access.link(settings, "convite", token) if token else None
    if invite is not None and convite_url is not None:
        mail = access.invite_mail(
            email, "A SysOrdem", tenant.name, "dono", convite_url, invite.expires_at
        )
        if await try_send(mailer, mail):
            await set_rls_context(db, None, tenant_id)
            invite.email_sent_at = utcnow()
            await db.commit()
    return {
        "empresa": out.model_dump(mode="json"),
        "admin": {
            "email": email,
            "nova_conta": user_id is None,
            "senha_temporaria": None,  # o primeiro dono recebe convite, não senha (ADR-0028)
            "convite_url": convite_url,
        },
    }


@router.post("/empresas/{slug}/acesso")
async def acesso(slug: str, request: Request, op: Billing, db: DbDep) -> EmpresaOut:
    body = await parse(request, AcessoIn)
    tenant = await _by_slug(db, slug)
    day = plans.today()
    before = {
        "plano": tenant.plan_code,
        "acesso_ate": str(tenant.access_until) if tenant.access_until else None,
        "tolerancia_dias": tenant.grace_days,
        "bloqueada": tenant.blocked_by_central,
        "em_teste": tenant.trial,
    }
    if body.plano is not None:
        if body.acao in ("tolerancia", "bloquear"):
            raise CentralError(400, "Plano só muda com definir, somar ou sem-prazo.")
        tenant.plan_code = (await _plan(db, body.plano)).code
    if body.contrato_ref is not None:
        tenant.contract_ref = body.contrato_ref
    if body.acao == "definir":
        if body.acesso_ate is None:
            raise CentralError(400, "Informe acesso_ate.")
        tenant.access_until = body.acesso_ate
    elif body.acao == "somar":
        base = tenant.access_until if tenant.access_until and tenant.access_until >= day else day
        tenant.access_until = plans.add_months(base, body.meses)
    elif body.acao == "sem-prazo":
        tenant.access_until = None
    elif body.acao == "tolerancia":
        if body.dias is None:
            raise CentralError(400, "Informe dias (0 a 60).")
        tenant.grace_days = body.dias
    else:  # bloquear
        tenant.blocked_by_central = True
    if body.acao in ("definir", "somar", "sem-prazo"):
        tenant.blocked_by_central = False
        if tenant.trial:  # contrato fechado: sai do teste e ganha a tolerância padrão
            tenant.trial = False
            tenant.grace_days = 7
            if tenant.plan_code == plans.TRIAL_PLAN and body.plano is None:
                tenant.plan_code = plans.DEFAULT_PLAN
    after = {
        "plano": tenant.plan_code,
        "acesso_ate": str(tenant.access_until) if tenant.access_until else None,
        "tolerancia_dias": tenant.grace_days,
        "bloqueada": tenant.blocked_by_central,
        "em_teste": tenant.trial,
    }
    _audit(
        db,
        op,
        f"acesso.{body.acao}",
        slug=slug,
        changes={"antes": before, "depois": after},
        reason=body.motivo,
        tenant_id=tenant.id,
        request_id=request.state.request_id,
    )
    out = await _empresa(db, tenant, await _plan(db, tenant.plan_code), day)
    await db.commit()
    return out


@router.post("/empresas/{slug}/situacao")
async def situacao(slug: str, request: Request, op: Suspender, db: DbDep) -> EmpresaOut:
    body = await parse(request, SituacaoIn)
    tenant = await _by_slug(db, slug)
    before = tenant.status
    tenant.status = body.status
    _audit(
        db,
        op,
        "situacao." + body.status.lower(),
        slug=slug,
        changes={"antes": before, "depois": body.status},
        reason=body.motivo,
        tenant_id=tenant.id,
        tenant_action=(
            AuditAction.EMPRESA_SUSPENSA
            if body.status == "SUSPENDED"
            else AuditAction.EMPRESA_REATIVADA
        ),
        request_id=request.state.request_id,
    )
    out = await _empresa(db, tenant, await _plan(db, tenant.plan_code), plans.today())
    await db.commit()
    return out


def _plano_out(p: Plan, empresas: int) -> dict[str, Any]:
    return {
        "codigo": p.code,
        "nome": p.name,
        "limites": {k: plans.limit_of(p, k) for k in LIMIT_KEYS},
        "recursos": [f for f in FEATURES if f in (p.features or [])],
        "empresas": empresas,
    }


async def _planos_out(db: AsyncSession) -> dict[str, Any]:
    await _platform_read(db)
    counts = dict(
        (await db.execute(select(Tenant.plan_code, func.count()).group_by(Tenant.plan_code))).all()
    )
    rows = (await db.scalars(select(Plan).order_by(Plan.code))).all()
    return {"planos": [_plano_out(p, int(counts.get(p.code, 0))) for p in rows]}


@router.get("/planos")
async def planos(_op: Reader, db: DbDep) -> dict[str, Any]:
    return await _planos_out(db)


@router.put("/planos")
async def gravar_planos(request: Request, op: Planner, db: DbDep) -> dict[str, Any]:
    body = await parse(request, PlanosIn)
    for code, data in body.planos.items():
        plan = await db.get(Plan, code)
        before = (plan.limits or {}) if plan is not None else {}
        limits: dict[str, Any] = {
            k: data.limites[k] if k in data.limites else before.get(k) for k in LIMIT_KEYS
        }
        if plan is None:
            db.add(Plan(code=code, name=data.nome, limits=limits, features=data.recursos))
        else:
            plan.name, plan.limits, plan.features = data.nome, limits, data.recursos
    _audit(
        db,
        op,
        "planos.gravados",
        changes={c: p.model_dump() for c, p in body.planos.items()},
    )
    await db.commit()
    return await _planos_out(db)


@router.get("/auditoria")
async def auditoria(
    _op: Auditor, db: DbDep, limite: Annotated[int, Query(ge=1, le=500)] = 50
) -> list[dict[str, Any]]:
    rows = (
        await db.scalars(
            select(CentralAuditEntry).order_by(CentralAuditEntry.created_at.desc()).limit(limite)
        )
    ).all()
    return [
        {
            "em": r.created_at.isoformat(),
            "operador": {"usuario": r.operator_user, "nome": r.operator_name},
            "perfil": r.operator_profile,
            "acao": r.action,
            "empresa": r.tenant_slug,
            "mudancas": r.changes,
            "motivo": r.reason,
        }
        for r in rows
    ]
