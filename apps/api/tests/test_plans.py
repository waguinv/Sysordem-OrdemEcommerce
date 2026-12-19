"""Planos, limites, cobrança e API da Central contra Postgres e Redis (SUB-001, ADR-0040)."""

import base64
import hashlib
import hmac
import json
import secrets
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from datetime import date, timedelta
from typing import Any

import httpx2 as httpx
import pytest
from conftest import CSRF, OWNER_URL, Cenario
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import Engine, text

from sysordem_api.config import Settings
from sysordem_api.main import create_app
from sysordem_api.migrate import alembic_config
from sysordem_api.plans import service as plans

pytestmark = pytest.mark.integration

PLANO = "/api/v1/tenant/plan"
P = "/api/v1/products"
INV = "/api/v1/tenant/invites"
ACCEPT = "/api/v1/invites/accept"
C = "/api/central/v1"
SEGREDO = "segredo-da-central-de-teste-com-32-caracteres-ou-mais"
TODOS = ["pagamentos_online", "frete_integrado", "automacoes", "pdv", "atacado"]
SEM_LIMITE = {"produtos": None, "usuarios": None, "pedidos_mes": None, "ia_fotos_mes": None}


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json() if r.content else None


def _erro(r: httpx.Response, status: int, code: str) -> dict[str, Any]:
    assert r.status_code == status, r.text
    body: dict[str, Any] = r.json()
    assert body["code"] == code, body
    return body


@pytest.fixture(autouse=True)
def _planos_de_fabrica(sync_engine: Engine) -> Iterator[None]:
    """Os planos não somem com o TRUNCATE dos testes: volta ao que a migração cria."""

    def _reset() -> None:
        with sync_engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE plans SET limits = :l, features = :f WHERE code IN ('teste', 'padrao')"
                ),
                {"l": json.dumps(SEM_LIMITE), "f": json.dumps(TODOS)},
            )

    _reset()
    yield
    _reset()


def _plano(engine: Engine, code: str, **limites: int | None) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE plans SET limits = :l WHERE code = :c"),
            {"l": json.dumps(SEM_LIMITE | limites), "c": code},
        )


def _recursos(engine: Engine, code: str, recursos: list[str]) -> None:
    with engine.begin() as conn:
        conn.execute(
            text("UPDATE plans SET features = :f WHERE code = :c"),
            {"f": json.dumps(recursos), "c": code},
        )


def _empresa(engine: Engine, tenant: str, **valores: object) -> None:
    sets = ", ".join(f"{k} = :{k}" for k in valores)
    with engine.begin() as conn:  # dono do banco: prepara o cenário por fora da API
        conn.execute(text(f"UPDATE tenants SET {sets} WHERE id = :id"), {"id": tenant} | valores)  # noqa: S608


@pytest.fixture
def com_central(settings: Settings) -> Iterator[Callable[..., TestClient]]:
    """Cliente de um app com o segredo da Central (e, se pedido, outras configurações)."""
    with ExitStack() as stack:

        def _novo(**over: object) -> TestClient:
            cfg = settings.model_copy(update={"central_admin_secret": SecretStr(SEGREDO)} | over)
            return stack.enter_context(TestClient(create_app(settings=cfg), headers=CSRF))

        yield _novo


def chamar(
    c: TestClient,
    metodo: str,
    caminho: str,
    corpo: Any = None,
    *,
    perfil: str = "admin",
    segredo: str = SEGREDO,
    ts: int | None = None,
    nonce: str | None = None,
    extra: dict[str, str] | None = None,
) -> httpx.Response:
    """Monta a chamada exatamente como a Central (`lib/product-admin.ts`)."""
    raw = b"" if corpo is None else json.dumps(corpo).encode()
    op = {"usuario": "op.teste", "nome": "Operador de Teste", "perfil": perfil}
    op_raw = base64.urlsafe_b64encode(json.dumps(op).encode()).decode().rstrip("=")
    stamp, n = str(ts if ts is not None else int(time.time())), nonce or secrets.token_hex(12)
    texto = f"{stamp}.{n}.{metodo} {C}{caminho}.{op_raw}.".encode() + raw
    sig = "sha256=" + hmac.new(segredo.encode(), texto, hashlib.sha256).hexdigest()
    headers = {
        "X-SysOrdem-Timestamp": stamp,
        "X-SysOrdem-Nonce": n,
        "X-SysOrdem-Operator": op_raw,
        "X-SysOrdem-Signature": sig,
        "Content-Type": "application/json",
    } | (extra or {})
    return c.request(metodo, C + caminho, content=raw, headers=headers)


# ---------- cadastro aberto e teste grátis ----------


def test_empresa_nova_nasce_no_teste_gratis(cenario: Cenario) -> None:
    out = _ok(cenario.ana.get(PLANO))
    assert out["plan_code"] == "teste" and out["trial"] is True
    assert out["situation"] == "ACTIVE"
    assert out["access_until"] == str(plans.today() + timedelta(days=14))
    assert out["days_left"] == 14
    assert out["features"] == TODOS
    assert {x["key"]: x["max"] for x in out["limits"]} == SEM_LIMITE
    # Qualquer membro vê o plano (a equipe também recebe o aviso no topo).
    assert _ok(cenario.caio.get(PLANO))["plan_code"] == "teste"


def test_um_teste_gratis_por_dono(
    com_central: Callable[..., TestClient], make_user: Callable[..., str]
) -> None:
    make_user("eva@exemplo.com")
    eva = com_central(trial_one_per_owner=True)
    _ok(
        eva.post(
            "/api/v1/auth/login", json={"email": "eva@exemplo.com", "password": "senha-forte-123"}
        )
    )
    _ok(eva.post("/api/v1/tenants", json={"name": "Loja Um", "slug": "loja-um"}), 201)
    _erro(
        eva.post("/api/v1/tenants", json={"name": "Loja Dois", "slug": "loja-dois"}),
        409,
        "teste_ja_usado",
    )
    # Contrato fechado na Central: sai do teste e pode abrir outra empresa (que entra em teste).
    _ok(chamar(eva, "POST", "/empresas/loja-um/acesso", {"acao": "somar", "meses": 1}))
    _ok(eva.post("/api/v1/tenants", json={"name": "Loja Dois", "slug": "loja-dois"}), 201)


# ---------- limites e recursos ----------


def test_limite_de_produtos_so_recusa_o_que_aumenta_o_uso(
    cenario: Cenario, sync_engine: Engine
) -> None:
    _plano(sync_engine, "teste", produtos=1)
    bone = _ok(cenario.bia.post(P, json={"name": "Boné", "price": "10"}), 201)
    erro = _erro(cenario.bia.post(P, json={"name": "Saia", "price": "10"}), 402, "limite_do_plano")
    assert erro["details"] == {"limite": "produtos", "uso": 1, "maximo": 1}
    # Inativar libera a vaga; nada é cortado.
    _ok(cenario.bia.patch(f"{P}/{bone['id']}", json={"status": "inativo"}))
    saia = _ok(cenario.bia.post(P, json={"name": "Saia", "price": "10"}), 201)
    _erro(cenario.bia.patch(f"{P}/{bone['id']}", json={"status": "ativo"}), 402, "limite_do_plano")
    # Editar o que já existe continua livre.
    _ok(cenario.bia.patch(f"{P}/{saia['id']}", json={"name": "Saia longa"}))
    _ok(cenario.bia.patch(f"{P}/{saia['id']}", json={"status": "ativo"}))
    # A outra empresa, em outro plano, não é afetada.
    _empresa(sync_engine, cenario.b, plan_code="padrao")
    _ok(cenario.dani.post(P, json={"name": "Boné", "price": "10"}), 201)
    _ok(cenario.dani.post(P, json={"name": "Saia", "price": "10"}), 201)
    usos = {x["key"]: x for x in _ok(cenario.ana.get(PLANO))["limits"]}
    assert usos["produtos"] == {"key": "produtos", "used": 1, "max": 1}


def test_limite_de_pedidos_no_mes(cenario: Cenario, sync_engine: Engine) -> None:
    p = _ok(cenario.bia.post(P, json={"name": "Boné", "price": "10"}), 201)
    vid = p["variants"][0]["id"]
    _plano(sync_engine, "teste", pedidos_mes=0)
    body = {"items": [{"variant_id": vid, "quantity": "1"}]}
    r = cenario.bia.post(
        "/api/v1/orders", json=body, headers={"Idempotency-Key": str(uuid.uuid4())}
    )
    erro = _erro(r, 402, "limite_do_plano")
    assert erro["details"]["limite"] == "pedidos_mes"
    _plano(sync_engine, "teste", pedidos_mes=1)
    r = cenario.bia.post(
        "/api/v1/orders", json=body, headers={"Idempotency-Key": str(uuid.uuid4())}
    )
    _ok(r, 201)
    r = cenario.bia.post(
        "/api/v1/orders", json=body, headers={"Idempotency-Key": str(uuid.uuid4())}
    )
    _erro(r, 402, "limite_do_plano")


def test_recursos_fora_do_plano(cenario: Cenario, sync_engine: Engine) -> None:
    _recursos(sync_engine, "teste", [])
    ana, bia = cenario.ana, cenario.bia
    erro = _erro(
        bia.post("/api/v1/pos/session", json={"opening_amount": "0"}), 402, "recurso_fora_do_plano"
    )
    assert erro["details"] == {"recurso": "pdv"}
    _erro(bia.post("/api/v1/price-lists", json={"name": "VIP"}), 402, "recurso_fora_do_plano")
    ligar = {"enabled": True, "notify_email": "avisos@loja.com"}
    _erro(bia.put("/api/v1/automation-settings", json=ligar), 402, "recurso_fora_do_plano")
    _ok(bia.put("/api/v1/automation-settings", json={"enabled": False}))  # desligar é livre
    conectar = {"provider": "mercado_pago"}
    _erro(ana.post("/api/v1/payments/account/connect", json=conectar), 402, "recurso_fora_do_plano")
    _erro(
        ana.post("/api/v1/shipping/account/connect", json={"provider": "melhor_envio"}),
        402,
        "recurso_fora_do_plano",
    )
    assert _ok(ana.get(PLANO))["features"] == []
    # Com o recurso de volta, abre o caixa normalmente.
    _recursos(sync_engine, "teste", ["pdv"])
    _ok(bia.post("/api/v1/pos/session", json={"opening_amount": "0"}), 201)


def test_limite_de_usuarios_no_convite_e_no_aceite(
    cenario: Cenario, sync_engine: Engine, com_central: Callable[..., TestClient]
) -> None:
    # Ateliê A tem ana, bia e caio (3). Convite pendente ocupa vaga.
    _plano(sync_engine, "teste", usuarios=4)
    _ok(cenario.ana.post(INV, json={"email": "nova@exemplo.com", "role": "equipe"}), 201)
    erro = _erro(
        cenario.ana.post(INV, json={"email": "outra@exemplo.com", "role": "equipe"}),
        402,
        "limite_do_plano",
    )
    assert erro["details"] == {"limite": "usuarios", "uso": 4, "maximo": 4}
    # Reenviar o mesmo convite não conta duas vezes.
    _ok(cenario.ana.post(INV, json={"email": "nova@exemplo.com", "role": "equipe"}), 201)
    # Plano reduzido depois do convite: o aceite é recusado (o convite não fura o limite).
    central = com_central()
    r = chamar(
        central,
        "POST",
        "/empresas",
        {
            "nome": "Loja Central",
            "slug": "loja-central",
            "plano": "teste",
            "admin": {"nome": "Gil", "email": "gil@exemplo.com"},
        },
    )
    token = _ok(r, 201)["admin"]["convite_url"].split("#token=")[1]
    _plano(sync_engine, "teste", usuarios=0)
    _erro(
        central.post(ACCEPT, json={"token": token, "name": "Gil", "password": "senha-nova-123"}),
        402,
        "limite_do_plano",
    )
    _plano(sync_engine, "teste", usuarios=None)
    _ok(central.post(ACCEPT, json={"token": token, "name": "Gil", "password": "senha-nova-123"}))


# ---------- cobrança ----------


def test_atraso_bloqueia_so_cadastros_novos(cenario: Cenario, sync_engine: Engine) -> None:
    ontem = plans.today() - timedelta(days=1)
    _empresa(sync_engine, cenario.a, access_until=ontem, grace_days=7)
    out = _ok(cenario.ana.get(PLANO))
    assert out["situation"] == "GRACE" and out["grace_until"] == str(ontem + timedelta(days=7))
    _ok(cenario.bia.post(P, json={"name": "Boné", "price": "10"}), 201)  # tolerância: tudo funciona

    _empresa(sync_engine, cenario.a, grace_days=0)
    assert _ok(cenario.ana.get(PLANO))["situation"] == "BLOCKED"
    _erro(cenario.bia.post(P, json={"name": "Saia", "price": "10"}), 402, "assinatura_bloqueada")
    _erro(
        cenario.ana.post(INV, json={"email": "x@exemplo.com", "role": "equipe"}),
        402,
        "assinatura_bloqueada",
    )
    _erro(
        cenario.ana.post("/api/v1/payments/account/connect", json={"provider": "mercado_pago"}),
        402,
        "assinatura_bloqueada",
    )
    # Continua: ver, vender (pedido e PDV), exportar.
    assert len(_ok(cenario.bia.get(P))["items"]) == 1
    _ok(cenario.bia.post("/api/v1/pos/session", json={"opening_amount": "0"}), 201)
    # A outra empresa segue normal.
    _ok(cenario.dani.post(P, json={"name": "Saia", "price": "10"}), 201)


def test_empresa_suspensa_nao_entra(cenario: Cenario, sync_engine: Engine) -> None:
    _empresa(sync_engine, cenario.a, status="SUSPENDED")
    _erro(cenario.ana.get(PLANO), 403, "empresa_suspensa")
    _erro(cenario.caio.get(P), 403, "empresa_suspensa")
    _ok(cenario.dani.get(PLANO))  # só a suspensa


def test_dono_com_empresa_bloqueada_nao_abre_outra(cenario: Cenario, sync_engine: Engine) -> None:
    _empresa(sync_engine, cenario.a, trial=False, access_until=date(2026, 1, 1), grace_days=0)
    _erro(
        cenario.ana.post("/api/v1/tenants", json={"name": "Outra", "slug": "outra-loja"}),
        402,
        "assinatura_bloqueada",
    )


# ---------- API da Central ----------


def test_central_seguranca(
    client: TestClient, com_central: Callable[..., TestClient], cenario: Cenario
) -> None:
    # Sem segredo configurado: 503 e nada acontece.
    r = chamar(client, "GET", "/resumo")
    assert r.status_code == 503 and "erro" in r.json()
    c = com_central()
    _ok(chamar(c, "GET", "/resumo"))
    # Pela internet (passou pelo nginx): não existe.
    assert chamar(c, "GET", "/resumo", extra={"X-Forwarded-For": "200.1.2.3"}).status_code == 404
    assert chamar(c, "GET", "/resumo", extra={"X-Real-IP": "200.1.2.3"}).status_code == 404
    # Assinatura errada, segredo errado, fora da janela.
    assert chamar(c, "GET", "/resumo", segredo="x" * 40).status_code == 401
    assert chamar(c, "GET", "/resumo", ts=int(time.time()) - 301).status_code == 401
    assert chamar(c, "GET", "/resumo", nonce="curto").status_code == 401
    # Nonce de uso único.
    nonce = secrets.token_hex(12)
    _ok(chamar(c, "GET", "/resumo", nonce=nonce))
    assert chamar(c, "GET", "/resumo", nonce=nonce).status_code == 409
    # Corpo trocado depois de assinado.
    r = chamar(c, "POST", "/empresas/atelie-a/acesso", {"acao": "tolerancia", "dias": 1})
    trocado = c.post(
        C + "/empresas/atelie-a/acesso",
        content=json.dumps({"acao": "bloquear"}).encode(),
        headers={k: v for k, v in r.request.headers.items() if k.lower().startswith("x-sysordem")}
        | {"X-SysOrdem-Nonce": secrets.token_hex(12), "Content-Type": "application/json"},
    )
    assert r.status_code == 200 and trocado.status_code == 401
    # Perfis.
    assert (
        chamar(
            c, "POST", "/empresas/atelie-a/acesso", {"acao": "bloquear"}, perfil="viewer"
        ).status_code
        == 403
    )
    assert (
        chamar(
            c,
            "POST",
            "/empresas/atelie-a/situacao",
            {"status": "SUSPENDED", "motivo": "x" * 5},
            perfil="finance",
        ).status_code
        == 403
    )
    assert chamar(c, "GET", "/auditoria", perfil="support").status_code == 403
    assert chamar(c, "GET", "/empresas", perfil="viewer").status_code == 200
    # A rota da Central não existe sob /api/v1 nem no contrato público.
    assert client.get("/api/v1/central/v1/resumo").status_code == 404


def test_central_ve_empresas_sem_dados_dos_clientes(
    cenario: Cenario, com_central: Callable[..., TestClient]
) -> None:
    _ok(cenario.bia.post(P, json={"name": "Boné", "price": "10"}), 201)
    c = com_central()
    lista = _ok(chamar(c, "GET", "/empresas"))
    assert {e["slug"] for e in lista} == {"atelie-a", "brecho-b"}
    a = _ok(chamar(c, "GET", "/empresas/atelie-a"))
    assert a["uso"] == {"produtos": 1, "usuarios": 3, "pedidos_mes": 0, "ia_fotos_mes": 0}
    assert a["plano"] == {"codigo": "teste", "nome": "Teste grátis"} and a["em_teste"] is True
    assert set(a) == {
        "slug",
        "nome",
        "status",
        "situacao_cobranca",
        "plano",
        "em_teste",
        "contrato_ref",
        "acesso_ate",
        "tolerancia_dias",
        "tolerancia_ate",
        "bloqueada_pela_central",
        "uso",
        "limites",
        "criada_em",
    }
    assert "Boné" not in json.dumps(lista)
    assert [e["slug"] for e in _ok(chamar(c, "GET", "/empresas?busca=BRECH"))] == ["brecho-b"]
    assert _ok(chamar(c, "GET", "/empresas?situacao=BLOCKED")) == []
    resumo = _ok(chamar(c, "GET", "/resumo"))
    assert resumo["empresas"] == 2 and resumo["em_teste"] == 2
    assert resumo["por_situacao"]["ACTIVE"] == 2
    assert chamar(c, "GET", "/empresas/nao-existe").status_code == 404


def test_central_cobranca_e_suspensao(
    cenario: Cenario, com_central: Callable[..., TestClient], sync_engine: Engine
) -> None:
    c = com_central()
    hoje = plans.today()
    fim_teste = hoje + timedelta(days=14)
    # Pagamento confirmado: sai do teste, vai para o padrão e soma 1 mês ao prazo do teste.
    e = _ok(
        chamar(
            c,
            "POST",
            "/empresas/atelie-a/acesso",
            {"acao": "somar", "meses": 1, "contrato_ref": "CTR-1"},
        )
    )
    assert e["em_teste"] is False and e["plano"]["codigo"] == "padrao"
    assert e["acesso_ate"] == str(plans.add_months(fim_teste, 1)) and e["tolerancia_dias"] == 7
    assert e["contrato_ref"] == "CTR-1"
    # Bloquear já (ex.: estorno) e liberar com prazo exato.
    _ok(chamar(c, "POST", "/empresas/atelie-a/acesso", {"acao": "bloquear", "motivo": "estorno"}))
    assert _ok(cenario.ana.get(PLANO))["situation"] == "BLOCKED"
    _erro(cenario.bia.post(P, json={"name": "Boné", "price": "10"}), 402, "assinatura_bloqueada")
    _ok(
        chamar(c, "POST", "/empresas/atelie-a/acesso", {"acao": "definir", "acesso_ate": str(hoje)})
    )
    assert _ok(cenario.ana.get(PLANO))["situation"] == "ACTIVE"
    _ok(chamar(c, "POST", "/empresas/atelie-a/acesso", {"acao": "tolerancia", "dias": 3}))
    assert _ok(chamar(c, "GET", "/empresas/atelie-a"))["tolerancia_ate"] == str(
        hoje + timedelta(days=3)
    )
    # Dados inválidos.
    assert chamar(c, "POST", "/empresas/atelie-a/acesso", {"acao": "definir"}).status_code == 400
    assert (
        chamar(
            c, "POST", "/empresas/atelie-a/acesso", {"acao": "somar", "plano": "nao-existe"}
        ).status_code
        == 400
    )
    assert chamar(c, "POST", "/empresas/atelie-a/acesso", {"acao": "voar"}).status_code == 400
    # Suspensão administrativa.
    assert (
        chamar(c, "POST", "/empresas/atelie-a/situacao", {"status": "SUSPENDED"}).status_code == 400
    )
    _ok(
        chamar(
            c,
            "POST",
            "/empresas/atelie-a/situacao",
            {"status": "SUSPENDED", "motivo": "fim do contrato"},
        )
    )
    _erro(cenario.ana.get(PLANO), 403, "empresa_suspensa")
    _ok(
        chamar(
            c, "POST", "/empresas/atelie-a/situacao", {"status": "ACTIVE", "motivo": "reativada"}
        )
    )
    _ok(cenario.ana.get(PLANO))
    # Auditoria: na Central (com o operador) e na da empresa (origem central).
    log = _ok(chamar(c, "GET", "/auditoria?limite=20"))
    assert [x["acao"] for x in log][:2] == ["situacao.active", "situacao.suspended"]
    assert log[0]["operador"]["usuario"] == "op.teste" and log[0]["empresa"] == "atelie-a"
    with sync_engine.connect() as conn:
        rows = (
            conn.execute(
                text("SELECT action FROM audit_log WHERE tenant_id = :t AND origin = 'central'"),
                {"t": cenario.a},
            )
            .scalars()
            .all()
        )
    assert "empresa.suspensa" in rows and "assinatura.alterada" in rows
    # A outra empresa não mudou.
    b = _ok(chamar(c, "GET", "/empresas/brecho-b"))
    assert b["em_teste"] is True and b["situacao_cobranca"] == "ACTIVE"


def test_central_cria_empresa(
    cenario: Cenario, com_central: Callable[..., TestClient], novo: Callable[[], TestClient]
) -> None:
    c = com_central()
    corpo = {
        "nome": "Loja do Contrato",
        "slug": "loja-contrato",
        "plano": "padrao",
        "contrato_ref": "CTR-2026-0042",
        "acesso_ate": "2027-01-31",
        "tolerancia_dias": 5,
        "admin": {"nome": "Hugo", "email": "Hugo@Exemplo.com"},
    }
    out = _ok(chamar(c, "POST", "/empresas", corpo), 201)
    assert out["admin"]["nova_conta"] is True and out["admin"]["senha_temporaria"] is None
    assert out["empresa"]["em_teste"] is False and out["empresa"]["acesso_ate"] == "2027-01-31"
    token = out["admin"]["convite_url"].split("#token=")[1]
    hugo = novo()
    aceito = _ok(
        hugo.post(ACCEPT, json={"token": token, "name": "Hugo", "password": "senha-nova-123"})
    )
    assert aceito["role"] == "dono"
    assert _ok(hugo.get(PLANO))["plan_code"] == "padrao"
    # Endereço repetido e plano desconhecido.
    assert chamar(c, "POST", "/empresas", corpo).status_code == 409
    assert (
        chamar(c, "POST", "/empresas", corpo | {"slug": "outra", "plano": "x"}).status_code == 400
    )
    assert chamar(c, "POST", "/empresas", corpo | {"slug": "api"}).status_code == 400
    # E-mail com conta: só ganha o vínculo de dono, sem convite.
    out = _ok(
        chamar(
            c,
            "POST",
            "/empresas",
            corpo
            | {"slug": "loja-da-dani", "admin": {"nome": "Dani", "email": "dani@exemplo.com"}},
        ),
        201,
    )
    assert out["admin"] == {
        "email": "dani@exemplo.com",
        "nova_conta": False,
        "senha_temporaria": None,
        "convite_url": None,
    }
    tenants = {t["slug"] for t in _ok(cenario.dani.get("/api/v1/me/tenants"))}
    assert {"brecho-b", "loja-da-dani"} <= tenants


def test_central_planos(cenario: Cenario, com_central: Callable[..., TestClient]) -> None:
    c = com_central()
    corpo = {
        "planos": {"basico": {"nome": "Básico", "limites": {"produtos": 1}, "recursos": ["pdv"]}}
    }
    out = _ok(chamar(c, "PUT", "/planos", corpo))
    basico = next(p for p in out["planos"] if p["codigo"] == "basico")
    assert basico == {
        "codigo": "basico",
        "nome": "Básico",
        "limites": {"produtos": 1, "usuarios": None, "pedidos_mes": None, "ia_fotos_mes": None},
        "recursos": ["pdv"],
        "empresas": 0,
    }
    assert (
        chamar(
            c, "PUT", "/planos", {"planos": {"x": {"nome": "X1", "limites": {"lojas": 1}}}}
        ).status_code
        == 400
    )
    assert (
        chamar(
            c, "PUT", "/planos", {"planos": {"x": {"nome": "X1", "recursos": ["voar"]}}}
        ).status_code
        == 400
    )
    assert chamar(c, "PUT", "/planos", {"planos": {"X Y": {"nome": "X1"}}}).status_code == 400
    assert chamar(c, "PUT", "/planos", corpo, perfil="commercial").status_code == 403
    # Trocar a empresa de plano aplica os limites na hora.
    _ok(chamar(c, "POST", "/empresas/atelie-a/acesso", {"acao": "sem-prazo", "plano": "basico"}))
    _ok(cenario.bia.post(P, json={"name": "Boné", "price": "10"}), 201)
    _erro(cenario.bia.post(P, json={"name": "Saia", "price": "10"}), 402, "limite_do_plano")
    _erro(
        cenario.bia.post("/api/v1/price-lists", json={"name": "VIP"}), 402, "recurso_fora_do_plano"
    )
    assert _ok(cenario.ana.get(PLANO))["access_until"] is None


def _teste(out: dict[str, Any]) -> dict[str, Any]:
    found: dict[str, Any] = next(p for p in out["planos"] if p["codigo"] == "teste")
    return found


def test_central_sem_um_limite_novo_nao_apaga_o_que_estava(
    cenario: Cenario, com_central: Callable[..., TestClient], sync_engine: Engine
) -> None:
    """Uma Central que ainda não conhece `ia_fotos_mes` grava o plano sem ele: o valor fica."""
    _plano(sync_engine, "teste", ia_fotos_mes=30)
    c = com_central()
    corpo = {"planos": {"teste": {"nome": "Teste grátis", "limites": {"produtos": 5}}}}
    teste = next(
        p for p in _ok(chamar(c, "PUT", "/planos", corpo))["planos"] if p["codigo"] == "teste"
    )
    assert teste["limites"] == {
        "produtos": 5,
        "usuarios": None,
        "pedidos_mes": None,
        "ia_fotos_mes": 30,
    }
    corpo["planos"]["teste"]["limites"] = {"ia_fotos_mes": None}  # mandar null tira o limite
    teste = next(
        p for p in _ok(chamar(c, "PUT", "/planos", corpo))["planos"] if p["codigo"] == "teste"
    )
    assert teste["limites"]["ia_fotos_mes"] is None and teste["limites"]["produtos"] == 5


@pytest.fixture
def novo(settings: Settings) -> Iterator[Callable[[], TestClient]]:
    with ExitStack() as stack:

        def _novo() -> TestClient:
            return stack.enter_context(TestClient(create_app(settings=settings), headers=CSRF))

        yield _novo


def test_migracao_0025_desce_e_sobe(cenario: Cenario, sync_engine: Engine) -> None:
    from alembic import command

    cfg = alembic_config(OWNER_URL)
    command.downgrade(cfg, "0024")
    try:
        with sync_engine.connect() as conn:
            assert conn.scalar(text("SELECT to_regclass('plans')")) is None
            assert conn.scalar(text("SELECT count(*) FROM tenants")) == 2  # ninguém some
    finally:
        command.upgrade(cfg, "head")
    with sync_engine.connect() as conn:
        assert conn.execute(text("SELECT plan_code, status, trial FROM tenants")).all() == [
            ("padrao", "ACTIVE", False),
            ("padrao", "ACTIVE", False),
        ]
    _ok(cenario.ana.get(PLANO))
