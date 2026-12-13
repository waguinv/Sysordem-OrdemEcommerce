"""Convites e troca de senha por e-mail (FND-004, ADR-0028), com banco e Redis."""

import uuid
from collections.abc import Callable
from typing import Any

import httpx2 as httpx
import pytest
from conftest import COOKIE, OWNER_URL, Cenario
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from sysordem_api.access.service import new_token
from sysordem_api.auth.service import hash_token
from sysordem_api.mailer import Mail
from sysordem_api.migrate import alembic_config

pytestmark = pytest.mark.integration

INV = "/api/v1/tenant/invites"
LOOKUP = "/api/v1/invites/lookup"
ACCEPT = "/api/v1/invites/accept"
RESET = "/api/v1/auth/password-reset"
CONFIRM = "/api/v1/auth/password-reset/confirm"


class CaixaDeSaida:
    def __init__(self) -> None:
        self.mails: list[Mail] = []

    async def send(self, mail: Mail) -> None:
        self.mails.append(mail)

    def token(self, to: str) -> str:
        mail = next(m for m in reversed(self.mails) if m.to == to)
        return mail.text.split("#token=", 1)[1].split()[0]


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json() if r.content else None


def _erro(r: httpx.Response, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["code"] == code


@pytest.fixture
def caixa() -> CaixaDeSaida:
    return CaixaDeSaida()


@pytest.fixture
def anonimo(client: TestClient, caixa: CaixaDeSaida) -> TestClient:
    client.app.state.mailer = caixa  # type: ignore[attr-defined]
    return client


def _com_caixa(c: TestClient, caixa: CaixaDeSaida | None) -> TestClient:
    c.app.state.mailer = caixa  # type: ignore[attr-defined]
    return c


def _auditoria(engine: Engine, tenant: str) -> list[tuple[str, dict[str, Any]]]:
    with engine.connect() as conn:
        rows = conn.execute(
            text(
                "SELECT action, changes FROM audit_log WHERE tenant_id = :t"
                " AND action LIKE 'membro.%' ORDER BY occurred_at"
            ),
            {"t": tenant},
        ).all()
    return [(r.action, r.changes) for r in rows]


def test_convite_cria_conta_e_entra_na_empresa(
    cenario: Cenario, caixa: CaixaDeSaida, anonimo: TestClient, sync_engine: Engine
) -> None:
    bia = _com_caixa(cenario.bia, caixa)
    inv = _ok(bia.post(INV, json={"email": "Nova@Exemplo.com", "role": "equipe"}), 201)
    assert (inv["email"], inv["role"], inv["email_sent"]) == ("nova@exemplo.com", "equipe", True)
    assert [i["id"] for i in _ok(bia.get(INV))] == [inv["id"]]
    _erro(cenario.caio.get(INV), 403, "sem_permissao")  # equipe não vê membros nem convites
    mail = caixa.mails[-1]
    assert mail.to == "nova@exemplo.com" and "Bia Admin convidou você" in mail.text
    assert "http://localhost:3000/convite#token=" in mail.text
    token = caixa.token("nova@exemplo.com")

    visto = _ok(anonimo.post(LOOKUP, json={"token": token}))
    assert visto["tenant_name"] == "Ateliê A" and visto["account_exists"] is False
    _erro(anonimo.post(ACCEPT, json={"token": token}), 422, "dados_invalidos")
    feito = _ok(
        anonimo.post(ACCEPT, json={"token": token, "name": "Nova", "password": "senha-nova-123"})
    )
    assert feito == {"tenant_id": cenario.a, "role": "equipe", "account_created": True}
    assert anonimo.cookies.get(COOKIE)
    assert _ok(anonimo.get("/api/v1/me/permissions"))["role"] == "equipe"
    assert _ok(bia.get(INV)) == []  # aceito sai da lista

    # O link é de uso único.
    _erro(anonimo.post(LOOKUP, json={"token": token}), 400, "convite_invalido")
    _erro(anonimo.post(ACCEPT, json={"token": token}), 400, "convite_invalido")
    # A auditoria guarda o papel, nunca o e-mail.
    assert _auditoria(sync_engine, cenario.a) == [
        ("membro.convidado", {"role": "equipe", "reenvio": False}),
        ("membro.entrou_por_convite", {"role": "equipe", "conta_criada": True}),
    ]


def test_quem_pode_convidar(cenario: Cenario, caixa: CaixaDeSaida) -> None:
    ana, bia, caio = (_com_caixa(c, caixa) for c in (cenario.ana, cenario.bia, cenario.caio))
    novo = {"email": "x@exemplo.com", "role": "equipe"}
    _erro(caio.post(INV, json=novo), 403, "sem_permissao")
    _erro(bia.post(INV, json=novo | {"role": "dono"}), 403, "sem_permissao")
    dono = _ok(ana.post(INV, json=novo | {"role": "dono"}), 201)
    # A administradora não troca nem cancela convite de dono.
    _erro(bia.post(INV, json=novo), 403, "sem_permissao")
    _erro(bia.delete(f"{INV}/{dono['id']}"), 403, "sem_permissao")
    _erro(bia.post(INV, json={"email": "caio@exemplo.com", "role": "equipe"}), 409, "ja_e_membro")
    _erro(bia.post(INV, json={"email": "nao-e-email", "role": "equipe"}), 422, "dados_invalidos")


def test_reenviar_e_cancelar(cenario: Cenario, caixa: CaixaDeSaida, anonimo: TestClient) -> None:
    bia = _com_caixa(cenario.bia, caixa)
    novo = {"email": "x@exemplo.com", "role": "equipe"}
    primeiro = _ok(bia.post(INV, json=novo), 201)
    t1 = caixa.token("x@exemplo.com")
    segundo = _ok(bia.post(INV, json=novo | {"role": "administrador"}), 201)
    t2 = caixa.token("x@exemplo.com")
    assert t1 != t2 and primeiro["id"] != segundo["id"]
    _erro(anonimo.post(LOOKUP, json={"token": t1}), 400, "convite_invalido")
    assert _ok(anonimo.post(LOOKUP, json={"token": t2}))["role"] == "administrador"
    assert [i["id"] for i in _ok(bia.get(INV))] == [segundo["id"]]

    # Outra empresa não vê nem cancela.
    assert _ok(cenario.dani.get(INV)) == []
    _erro(cenario.dani.delete(f"{INV}/{segundo['id']}"), 404, "convite_nao_encontrado")
    assert _ok(bia.delete(f"{INV}/{segundo['id']}"), 204) is None
    _erro(anonimo.post(LOOKUP, json={"token": t2}), 400, "convite_invalido")
    _erro(bia.delete(f"{INV}/{segundo['id']}"), 404, "convite_nao_encontrado")
    _erro(bia.delete(f"{INV}/{uuid.uuid4()}"), 404, "convite_nao_encontrado")


def test_conta_existente_precisa_entrar(
    cenario: Cenario, caixa: CaixaDeSaida, anonimo: TestClient
) -> None:
    ana = _com_caixa(cenario.ana, caixa)
    _ok(ana.post(INV, json={"email": "dani@exemplo.com", "role": "administrador"}), 201)
    token = caixa.token("dani@exemplo.com")
    assert _ok(anonimo.post(LOOKUP, json={"token": token}))["account_exists"] is True
    corpo = {"token": token, "name": "Outra", "password": "senha-qualquer-1"}
    _erro(anonimo.post(ACCEPT, json=corpo), 409, "entre_para_aceitar")
    _erro(cenario.caio.post(ACCEPT, json={"token": token}), 409, "convite_de_outro_email")
    feito = _ok(cenario.dani.post(ACCEPT, json={"token": token}))
    assert feito == {"tenant_id": cenario.a, "role": "administrador", "account_created": False}
    # A empresa ativa da sessão passa a ser a do convite.
    assert _ok(cenario.dani.get("/api/v1/me/permissions"))["role"] == "administrador"
    _erro(ana.post(INV, json={"email": "dani@exemplo.com", "role": "equipe"}), 409, "ja_e_membro")


def test_convite_vencido_e_sem_smtp(
    cenario: Cenario, caixa: CaixaDeSaida, anonimo: TestClient, sync_engine: Engine
) -> None:
    bia = _com_caixa(cenario.bia, None)  # sem SMTP configurado
    inv = _ok(bia.post(INV, json={"email": "x@exemplo.com", "role": "equipe"}), 201)
    assert inv["email_sent"] is False
    assert _ok(bia.get(INV))[0]["email_sent"] is False
    _com_caixa(bia, caixa)
    _ok(bia.post(INV, json={"email": "x@exemplo.com", "role": "equipe"}), 201)
    token = caixa.token("x@exemplo.com")
    with sync_engine.begin() as conn:
        conn.execute(text("UPDATE tenant_invites SET expires_at = now() - interval '1 minute'"))
    _erro(anonimo.post(LOOKUP, json={"token": token}), 400, "convite_invalido")
    assert _ok(bia.get(INV)) == []
    _erro(anonimo.post(LOOKUP, json={"token": "x" * 43}), 400, "convite_invalido")
    _erro(anonimo.post(LOOKUP, json={"token": "curto"}), 422, "dados_invalidos")


def test_troca_de_senha(
    cenario: Cenario,
    caixa: CaixaDeSaida,
    anonimo: TestClient,
    entrar: Callable[..., TestClient],
) -> None:
    assert _ok(anonimo.post(RESET, json={"email": "naoexiste@exemplo.com"}), 202) is None
    assert caixa.mails == []  # mesma resposta, nenhum e-mail
    _ok(anonimo.post(RESET, json={"email": "ANA@exemplo.com"}), 202)
    t1 = caixa.token("ana@exemplo.com")
    assert "http://localhost:3000/nova-senha#token=" in caixa.mails[-1].text
    _ok(anonimo.post(RESET, json={"email": "ana@exemplo.com"}), 202)
    t2 = caixa.token("ana@exemplo.com")
    _erro(
        anonimo.post(CONFIRM, json={"token": t1, "new_password": "nova-senha-123"}),
        400,
        "token_invalido",
    )
    _erro(
        anonimo.post(CONFIRM, json={"token": t2, "new_password": "curta"}), 422, "dados_invalidos"
    )
    assert (
        _ok(anonimo.post(CONFIRM, json={"token": t2, "new_password": "nova-senha-123"}), 204)
        is None
    )
    # Todas as sessões abertas caem; a senha antiga deixa de valer.
    _erro(cenario.ana.get("/api/v1/me"), 401, "nao_autenticado")
    r = anonimo.post(
        "/api/v1/auth/login", json={"email": "ana@exemplo.com", "password": "senha-forte-123"}
    )
    _erro(r, 401, "credenciais_invalidas")
    assert (
        _ok(entrar("ana@exemplo.com", "nova-senha-123").get("/api/v1/me"))["email"]
        == "ana@exemplo.com"
    )
    _erro(
        anonimo.post(CONFIRM, json={"token": t2, "new_password": "outra-senha-123"}),
        400,
        "token_invalido",
    )


def test_link_de_senha_vencido(
    cenario: Cenario, caixa: CaixaDeSaida, anonimo: TestClient, sync_engine: Engine
) -> None:
    _ok(anonimo.post(RESET, json={"email": "bia@exemplo.com"}), 202)
    token = caixa.token("bia@exemplo.com")
    with sync_engine.begin() as conn:
        conn.execute(text("UPDATE password_resets SET expires_at = now() - interval '1 second'"))
    _erro(
        anonimo.post(CONFIRM, json={"token": token, "new_password": "nova-senha-123"}),
        400,
        "token_invalido",
    )


def test_limite_de_pedidos(cenario: Cenario, anonimo: TestClient) -> None:
    for _ in range(5):
        _ok(anonimo.post(RESET, json={"email": "ana@exemplo.com"}), 202)
    r = anonimo.post(RESET, json={"email": "ana@exemplo.com"})
    _erro(r, 429, "tentativas_demais")
    assert int(r.headers["Retry-After"]) > 0
    # Outro e-mail do mesmo IP ainda passa (limite por IP é maior).
    _ok(anonimo.post(RESET, json={"email": "bia@exemplo.com"}), 202)


def test_rls_dos_convites(cenario: Cenario, caixa: CaixaDeSaida, app_engine: Engine) -> None:
    bia = _com_caixa(cenario.bia, caixa)
    _ok(bia.post(INV, json={"email": "x@exemplo.com", "role": "equipe"}), 201)
    token_hash = hash_token(caixa.token("x@exemplo.com")).hex()
    contar = text("SELECT count(*) FROM tenant_invites")
    with app_engine.begin() as conn:  # sem empresa nem token: nada
        assert conn.scalar(contar) == 0
    with app_engine.begin() as conn:  # outra empresa: nada
        conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": cenario.b})
        assert conn.scalar(contar) == 0
    with app_engine.begin() as conn:  # token certo: só a linha dele, só leitura
        conn.execute(
            text("SELECT set_config('app.invite_token_hash', :h, true)"), {"h": token_hash}
        )
        assert conn.scalar(contar) == 1
        assert conn.execute(text("UPDATE tenant_invites SET role = 'dono'")).rowcount == 0
    with app_engine.begin() as conn:  # outro token: nada
        conn.execute(
            text("SELECT set_config('app.invite_token_hash', :h, true)"),
            {"h": new_token()[1].hex()},
        )
        assert conn.scalar(contar) == 0


def test_migracao_desce_e_sobe(cenario: Cenario, caixa: CaixaDeSaida, sync_engine: Engine) -> None:
    from alembic import command

    _ok(
        _com_caixa(cenario.bia, caixa).post(INV, json={"email": "x@exemplo.com", "role": "equipe"}),
        201,
    )
    cfg = alembic_config(OWNER_URL)
    command.downgrade(cfg, "0013")
    try:
        with sync_engine.connect() as conn:
            assert conn.scalar(text("SELECT to_regclass('tenant_invites')")) is None
            assert conn.scalar(text("SELECT to_regclass('password_resets')")) is None
    finally:
        command.upgrade(cfg, "head")
    assert _ok(cenario.bia.get(INV)) == []
