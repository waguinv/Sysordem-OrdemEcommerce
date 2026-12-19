"""Planos e limites (SUB-001, ADR-0040): contrato do painel e regras puras, sem banco."""

import base64
import hashlib
import hmac
import json
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from pydantic import ValidationError

from sysordem_api.errors import AppError
from sysordem_api.main import app
from sysordem_api.plans import central
from sysordem_api.plans import service as plans
from sysordem_api.plans.schemas import FEATURES, LIMIT_KEYS, TRIAL_DAYS


def test_rota_do_plano_no_contrato() -> None:
    spec = app.openapi()
    assert "get" in spec["paths"]["/api/v1/tenant/plan"]
    out = spec["components"]["schemas"]["TenantPlanOut"]["properties"]
    assert {"plan_code", "situation", "access_until", "limits", "features", "trial"} <= set(out)


def test_api_da_central_fica_fora_do_contrato_publico() -> None:
    assert not [p for p in app.openapi()["paths"] if p.startswith("/api/central")]


def test_valores_do_dono() -> None:
    assert TRIAL_DAYS == 14  # decisão do dono em 15/12/2026 (ADR-0040)
    assert set(LIMIT_KEYS) == {"produtos", "usuarios", "pedidos_mes", "ia_fotos_mes"}
    assert set(FEATURES) == {"pagamentos_online", "frete_integrado", "automacoes", "pdv", "atacado"}


# ---------- regras puras (parte 2) ----------


HOJE = date(2026, 12, 15)


def _t(**kw: Any) -> Any:
    base = {"access_until": None, "grace_days": 7, "blocked_by_central": False, "trial": False}
    return SimpleNamespace(**(base | kw))


def test_situacao_da_cobranca() -> None:
    assert plans.billing(_t(), HOJE).situation == "ACTIVE"  # sem prazo
    assert plans.billing(_t(access_until=HOJE), HOJE).situation == "ACTIVE"  # último dia
    ontem = HOJE - timedelta(days=1)
    info = plans.billing(_t(access_until=ontem), HOJE)
    assert (info.situation, info.grace_until, info.days_left) == (
        "GRACE",
        ontem + timedelta(days=7),
        0,
    )
    assert plans.billing(_t(access_until=HOJE - timedelta(days=7)), HOJE).situation == "GRACE"
    assert plans.billing(_t(access_until=HOJE - timedelta(days=8)), HOJE).situation == "BLOCKED"
    assert plans.billing(_t(access_until=ontem, grace_days=0), HOJE).situation == "BLOCKED"
    # Bloqueio da Central vale mesmo dentro do prazo e sem prazo.
    assert plans.billing(_t(blocked_by_central=True), HOJE).situation == "BLOCKED"
    futuro = _t(access_until=HOJE + timedelta(days=3), blocked_by_central=True)
    assert plans.billing(futuro, HOJE).situation == "BLOCKED"
    assert plans.billing(_t(access_until=HOJE + timedelta(days=3)), HOJE).days_left == 3


def test_teste_gratis_de_14_dias() -> None:
    t = _t(plan_code="padrao")
    plans.start_trial(t, HOJE)
    assert (t.plan_code, t.trial, t.access_until, t.grace_days) == (
        "teste",
        True,
        date(2026, 12, 29),
        0,
    )
    assert plans.billing(t, date(2026, 12, 29)).situation == "ACTIVE"
    assert plans.billing(t, date(2026, 12, 30)).situation == "BLOCKED"  # sem tolerância


def test_somar_meses() -> None:
    assert plans.add_months(date(2026, 12, 15), 1) == date(2027, 1, 15)
    assert plans.add_months(date(2027, 1, 31), 1) == date(2027, 2, 28)
    assert plans.add_months(date(2028, 1, 31), 1) == date(2028, 2, 29)
    assert plans.add_months(date(2026, 11, 30), 14) == date(2028, 1, 30)


def test_bloqueio_e_recurso() -> None:
    with pytest.raises(AppError) as e:
        plans.ensure_operational(_t(blocked_by_central=True), HOJE)
    assert (e.value.status, e.value.code) == (402, "assinatura_bloqueada")
    plans.ensure_operational(_t(), HOJE)
    plano: Any = SimpleNamespace(features=["pdv"], limits={"produtos": 3, "usuarios": None})
    plans.ensure_feature(plano, "pdv")
    with pytest.raises(AppError) as e:
        plans.ensure_feature(plano, "atacado")
    assert e.value.code == "recurso_fora_do_plano" and e.value.details == {"recurso": "atacado"}
    assert plans.limit_of(plano, "produtos") == 3
    assert plans.limit_of(plano, "usuarios") is None
    assert plans.limit_of(plano, "pedidos_mes") is None  # ausente = sem limite


def _op(**kw: Any) -> str:
    raw = json.dumps({"usuario": "op", "perfil": "admin"} | kw).encode()
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def test_assinatura_e_operador_como_a_central() -> None:
    texto = central.signed_text(
        "1700000000", "n" * 16, "POST", "/api/central/v1/x?a=1", "op", b"{}"
    )
    assert texto == b"1700000000." + b"n" * 16 + b".POST /api/central/v1/x?a=1.op.{}"
    esperado = "sha256=" + hmac.new(b"s", b"abc", hashlib.sha256).hexdigest()
    assert central.signature("s", b"abc") == esperado
    op = central.parse_operator(_op(nome="Fulano"))
    assert (op.usuario, op.nome, op.perfil) == ("op", "Fulano", "admin")
    assert central.parse_operator(_op()).nome == "op"  # sem nome: usa o usuário
    for ruim in ("", "nao-e-base64!!", "e30"):  # e30 = "{}": sem usuário nem perfil
        with pytest.raises(central.CentralError) as e:
            central.parse_operator(ruim)
        assert e.value.status == 400


def test_so_de_dentro_do_servidor() -> None:
    def req(h: dict[str, str]) -> Any:
        return SimpleNamespace(headers=h)

    assert central.from_inside(req({}))
    assert not central.from_inside(req({"x-forwarded-for": "127.0.0.1"}))
    assert not central.from_inside(req({"x-real-ip": "10.0.0.1"}))


def test_validacao_dos_planos_e_da_empresa() -> None:
    p = central.PlanoIn(nome="Básico", limites={"produtos": 10}, recursos=["atacado", "pdv"])
    # Só os limites enviados: o ausente fica como está no plano (ou sem limite, se é novo).
    assert p.limites == {"produtos": 10}
    assert p.recursos == ["pdv", "atacado"]  # ordem fixa
    for ruim in (
        {"nome": "X1", "limites": {"lojas": 1}},
        {"nome": "X1", "limites": {"produtos": -1}},
        {"nome": "X1", "recursos": ["voar"]},
    ):
        with pytest.raises(ValidationError):
            central.PlanoIn.model_validate(ruim)
    with pytest.raises(ValidationError):
        central.PlanosIn.model_validate({"planos": {"Com Espaço": {"nome": "X1"}}})
    admin = {"nome": "Ana", "email": "ana@exemplo.com"}
    central.EmpresaIn.model_validate({"nome": "Loja", "slug": "loja-boa", "admin": admin})
    for slug in ("api", "-ruim", "a--b", "AB"):
        with pytest.raises(ValidationError):
            central.EmpresaIn.model_validate({"nome": "Loja", "slug": slug, "admin": admin})


def test_perfis_da_central() -> None:
    assert central.GRANTS["situacao"] == {"admin"}
    assert "viewer" in central.GRANTS["ler"] and "viewer" not in central.GRANTS["acesso"]
    assert "commercial" in central.GRANTS["empresas"]
    assert "commercial" not in central.GRANTS["planos"]
