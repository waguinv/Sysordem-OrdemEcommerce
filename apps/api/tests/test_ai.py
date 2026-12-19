"""Cadastro por foto (AI-001, ADR-0041) contra Postgres e Redis reais, com IA falsa.

Nenhum teste chama a Anthropic: o adaptador é trocado por um provedor falso na subida do app.
"""

import io
import json
from collections.abc import Iterator
from typing import Any

import httpx2 as httpx
import pytest
from conftest import OWNER_URL, Cenario
from PIL import Image
from sqlalchemy import Engine, text

from sysordem_api.ai import provider
from sysordem_api.ai.provider import AiAnswer, AIUnavailable, Hints, RawDraft, TokenUsage
from sysordem_api.migrate import alembic_config
from sysordem_api.plans import service as plans

pytestmark = pytest.mark.integration

FOTO = "/api/v1/ai/product-draft"
USO = "/api/v1/ai/usage"
LIMITES = {"produtos": None, "usuarios": None, "pedidos_mes": None}

RASCUNHO = RawDraft(
    is_product=True,
    name="Vestido midi floral",
    description="Vestido leve de alça.",
    category="vestidos",
    unit="un",
    attributes=[{"name": "cor", "values": ["azul", "Rosa"]}],  # type: ignore[list-item]
    notes=["Confira o tecido"],
)
NAO_E_PRODUTO = RawDraft(
    is_product=False,
    name="",
    description="",
    category=None,
    unit="un",
    attributes=[],
    notes=["A foto mostra uma paisagem"],
)
GASTO = TokenUsage(provider.MODEL, input_tokens=2000, output_tokens=300, cache_read_tokens=600)


class FakeAI:
    def __init__(self) -> None:
        self.answer = AiAnswer(RASCUNHO, GASTO)
        self.calls: list[tuple[bytes, Hints]] = []
        self.down = False

    async def describe_product(self, jpeg: bytes, hints: Hints) -> AiAnswer:
        self.calls.append((jpeg, hints))
        if self.down:
            raise AIUnavailable("fora do ar")
        return self.answer

    async def aclose(self) -> None:
        return None


@pytest.fixture(autouse=True)
def ia(monkeypatch: pytest.MonkeyPatch) -> FakeAI:
    found = FakeAI()
    monkeypatch.setattr(provider, "build", lambda cfg: found)
    return found


def _limites(engine: Engine, teste: int | None, padrao: int | None) -> None:
    with engine.begin() as conn:
        for code, maximo in (("teste", teste), ("padrao", padrao)):
            conn.execute(
                text("UPDATE plans SET limits = :l WHERE code = :c"),
                {"l": json.dumps(LIMITES | {"ia_fotos_mes": maximo}), "c": code},
            )


@pytest.fixture(autouse=True)
def _estado(sync_engine: Engine) -> Iterator[None]:
    """Os planos e a soma da plataforma não somem com o TRUNCATE dos testes."""

    def _reset() -> None:
        _limites(sync_engine, 30, 300)  # o que a migração 0027 grava
        with sync_engine.begin() as conn:
            conn.execute(text("DELETE FROM ai_platform_months"))

    _reset()
    yield
    _reset()


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json() if r.content else None


def _erro(r: httpx.Response, status: int, code: str) -> dict[str, Any]:
    assert r.status_code == status, r.text
    body: dict[str, Any] = r.json()
    assert body["code"] == code, body
    return body


def _jpeg(w: int = 2400, h: int = 1800) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (w, h), (180, 40, 90)).save(out, "JPEG")
    return out.getvalue()


def _enviar(c: Any, data: bytes | None = None, ctype: str = "image/jpeg", csrf: bool = True) -> Any:
    headers = {"Content-Type": ctype} | ({} if csrf else {"X-Requested-With": ""})
    return c.post(FOTO, content=_jpeg() if data is None else data, headers=headers)


def _linhas(engine: Engine) -> list[tuple[Any, ...]]:
    with engine.connect() as conn:  # dono do banco: enxerga todas as empresas
        return list(
            conn.execute(
                text(
                    "SELECT tenant_id::text, outcome, cost_micro_usd, input_tokens, output_tokens,"
                    " cache_read_tokens FROM ai_usage ORDER BY created_at"
                )
            ).all()
        )


def _plataforma(engine: Engine) -> tuple[int, int] | None:
    with engine.connect() as conn:
        row = conn.execute(text("SELECT cost_micro_usd, calls FROM ai_platform_months")).first()
    return (int(row[0]), int(row[1])) if row else None


def test_rascunho_por_foto_casa_com_o_catalogo_e_nao_grava_produto(
    cenario: Cenario, ia: FakeAI, sync_engine: Engine
) -> None:
    ana = cenario.ana
    cat = _ok(ana.post("/api/v1/catalog/categories", json={"name": "Vestidos"}), 201)
    cor = _ok(
        ana.post(
            "/api/v1/catalog/attributes",
            json={"name": "Cor", "values": [{"value": "Azul"}, {"value": "Preto"}]},
        ),
        201,
    )
    assert _ok(ana.get(USO)) == {"kind": "foto_produto", "used": 0, "max": 30, "available": True}

    d = _ok(_enviar(ana))
    assert d["name"] == "Vestido midi floral"
    assert (d["category"], d["category_id"]) == ("Vestidos", cat["id"])
    assert d["attributes"] == [
        {"name": "Cor", "attribute_id": cor["id"], "values": ["Azul", "Rosa"]}
    ]
    assert d["notes"] == ["Confira o tecido"]
    assert d["usage"] == {"kind": "foto_produto", "used": 1, "max": 30, "available": True}
    assert not {"price", "cost"} & set(d)

    # A IA recebeu a foto já regravada em JPEG reduzido e os nomes que a empresa usa.
    jpeg, hints = ia.calls[0]
    img = Image.open(io.BytesIO(jpeg))
    assert img.format == "JPEG" and max(img.size) <= 1568
    assert hints.categories == ["Vestidos"] and hints.attributes == {"Cor": ["Azul", "Preto"]}

    custo = GASTO.cost_micro_usd()
    assert _linhas(sync_engine) == [(cenario.a, "ok", custo, 2000, 300, 600)]
    assert _plataforma(sync_engine) == (custo, 1)
    with sync_engine.connect() as conn:  # rascunho: nada entra no catálogo
        assert conn.scalar(text("SELECT count(*) FROM products")) == 0


def test_limite_do_plano_conta_so_o_rascunho_entregue(
    cenario: Cenario, ia: FakeAI, sync_engine: Engine
) -> None:
    _limites(sync_engine, 1, 1)
    ana = cenario.ana
    ia.answer = AiAnswer(NAO_E_PRODUTO, GASTO)
    e = _erro(_enviar(ana), 422, "ia_sem_resultado")
    assert e["details"] == {"avisos": ["A foto mostra uma paisagem"]}
    ia.answer = AiAnswer(None, GASTO)  # recusa ou resposta cortada
    _erro(_enviar(ana), 422, "ia_sem_resultado")
    assert _ok(ana.get(USO))["used"] == 0

    ia.answer = AiAnswer(RASCUNHO, GASTO)
    assert _ok(_enviar(ana))["usage"]["used"] == 1
    e = _erro(_enviar(ana), 402, "limite_do_plano")
    assert e["details"] == {"limite": "ia_fotos_mes", "uso": 1, "maximo": 1}
    assert len(ia.calls) == 3  # a recusa pelo limite não chamou a IA
    # As três respostas custaram para a plataforma; só uma conta para a empresa.
    assert [r[1] for r in _linhas(sync_engine)] == ["sem_resultado", "sem_resultado", "ok"]
    assert _plataforma(sync_engine) == (3 * GASTO.cost_micro_usd(), 3)
    # O plano mostra o limite novo junto com os outros.
    limites = {x["key"]: x for x in _ok(ana.get("/api/v1/tenant/plan"))["limits"]}
    assert limites["ia_fotos_mes"] == {"key": "ia_fotos_mes", "used": 1, "max": 1}


def test_teto_da_plataforma_pausa_a_ia_para_todas_as_empresas(
    cenario: Cenario, ia: FakeAI, sync_engine: Engine
) -> None:
    mes = plans.today().replace(day=1)
    with sync_engine.begin() as conn:
        conn.execute(
            text("INSERT INTO ai_platform_months VALUES (:m, :c, 999, now())"),
            {"m": mes, "c": 20_000_000},  # US$ 20 = teto padrão
        )
    for c in (cenario.ana, cenario.dani):
        assert _ok(c.get(USO))["available"] is False
        _erro(_enviar(c), 503, "ia_indisponivel")
    assert ia.calls == []
    with sync_engine.begin() as conn:
        conn.execute(text("UPDATE ai_platform_months SET cost_micro_usd = 19999999"))
    assert _ok(cenario.ana.get(USO))["available"] is True
    _ok(_enviar(cenario.ana))


def test_erro_da_ia_nao_conta_nem_custa(cenario: Cenario, ia: FakeAI, sync_engine: Engine) -> None:
    ia.down = True
    _erro(_enviar(cenario.ana), 503, "ia_indisponivel")
    assert _linhas(sync_engine) == [] and _plataforma(sync_engine) is None
    assert _ok(cenario.ana.get(USO))["used"] == 0


def test_sem_chave_da_anthropic_fica_indisponivel(
    monkeypatch: pytest.MonkeyPatch, entrar: Any, make_user: Any
) -> None:
    monkeypatch.setattr(provider, "build", lambda cfg: None)
    make_user("eva@exemplo.com")
    eva = entrar("eva@exemplo.com")
    _ok(eva.post("/api/v1/tenants", json={"name": "Loja E", "slug": "loja-e"}), 201)
    assert _ok(eva.get(USO))["available"] is False
    _erro(_enviar(eva), 503, "ia_indisponivel")


def test_foto_invalida_permissao_csrf_e_assinatura(
    cenario: Cenario, ia: FakeAI, sync_engine: Engine
) -> None:
    ana = cenario.ana
    _erro(_enviar(ana, b"<svg/>", "image/svg+xml"), 415, "formato_nao_aceito")
    _erro(_enviar(ana, b"nao e foto"), 415, "formato_nao_aceito")
    _erro(_enviar(ana, b"x" * (5 * 1024 * 1024 + 1)), 413, "arquivo_grande")
    _erro(_enviar(ana, _jpeg(30, 30)), 422, "imagem_invalida")
    _erro(_enviar(ana, csrf=False), 403, "csrf")
    # Equipe vê o catálogo, mas não cadastra: nem por foto.
    _erro(_enviar(cenario.caio), 403, "sem_permissao")
    _erro(cenario.caio.get(USO), 403, "sem_permissao")
    _ok(_enviar(cenario.bia))  # administradora pode
    # Cobrança bloqueada: cadastro novo bloqueado, também por foto.
    with sync_engine.begin() as conn:
        conn.execute(
            text("UPDATE tenants SET blocked_by_central = true WHERE id = :t"), {"t": cenario.a}
        )
    _erro(_enviar(ana), 402, "assinatura_bloqueada")
    assert len(ia.calls) == 1  # só a da administradora chegou à IA


def test_empresa_b_nunca_ve_o_uso_da_a(
    cenario: Cenario, sync_engine: Engine, app_engine: Engine
) -> None:
    _ok(_enviar(cenario.ana))
    _ok(_enviar(cenario.ana))
    assert _ok(cenario.ana.get(USO))["used"] == 2
    assert _ok(cenario.dani.get(USO))["used"] == 0
    with app_engine.begin() as conn:  # papel da API, contexto da empresa B: nada da A
        conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": cenario.b})
        assert conn.scalar(text("SELECT count(*) FROM ai_usage")) == 0
        conn.execute(text("SELECT set_config('app.tenant_id', :t, true)"), {"t": cenario.a})
        assert conn.scalar(text("SELECT count(*) FROM ai_usage")) == 2


def test_migracao_0027_desce_e_sobe(cenario: Cenario, sync_engine: Engine) -> None:
    from alembic import command

    _ok(_enviar(cenario.ana))
    cfg = alembic_config(OWNER_URL)
    command.downgrade(cfg, "0026")
    try:
        with sync_engine.connect() as conn:
            assert conn.scalar(text("SELECT to_regclass('ai_usage')")) is None
            assert conn.scalar(text("SELECT to_regclass('ai_platform_months')")) is None
            limites = conn.execute(text("SELECT limits FROM plans")).scalars().all()
            assert all("ia_fotos_mes" not in x for x in limites)
            assert conn.scalar(text("SELECT count(*) FROM tenants")) == 2  # ninguém some
    finally:
        command.upgrade(cfg, "head")
    with sync_engine.connect() as conn:
        rows = conn.execute(text("SELECT code, limits->'ia_fotos_mes' FROM plans")).all()
    assert dict(rows) == {"teste": 30, "padrao": 300}
