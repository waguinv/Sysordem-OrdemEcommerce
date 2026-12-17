"""Finalização do pedido na loja (WEB-002, ADR-0045) contra Postgres e Redis: entrega, pedido,
total conferido, estoque, página do pedido por código secreto, Pix pelo provedor falso e
isolamento entre lojas.

Cenário do conftest: ana (dona de A, `atelie-a`), bia (administradora de A), dani (dona de B).
`client` é um visitante sem login (com o cabeçalho CSRF). O catálogo vem de `test_storefront`.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from conftest import OWNER_URL, Cenario
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from test_payments import FakeProvider, _aviso, _conectar, fake
from test_storefront import _erro, _ok, catalogo, mem

from sysordem_api.migrate import alembic_config

pytestmark = pytest.mark.integration

LA = "/api/v1/storefront/atelie-a"
LB = "/api/v1/storefront/brecho-b"
CEP = "01310-100"
ENDERECO = {
    "zip_code": CEP,
    "street": "Av. Paulista",
    "number": "1000",
    "district": "Bela Vista",
    "city": "São Paulo",
    "state": "SP",
}


@pytest.fixture
def entrega(cenario: Cenario) -> str:
    """Loja A: retirada e entrega própria no centro de SP (10,00). WhatsApp da loja."""
    bia = cenario.bia
    cfg = {
        "pickup": {"enabled": True, "instructions": "Rua A, 10", "ready_in_days": 1},
        "local_delivery": {"enabled": True},
    }
    _ok(bia.put("/api/v1/delivery-settings", json=cfg))
    zona = {"name": "Centro", "zip_start": "01000000", "zip_end": "01999999", "fee": "10.00"}
    z = _ok(bia.post("/api/v1/delivery-zones", json=zona), 201)
    _ok(bia.patch("/api/v1/messaging-settings", json={"whatsapp_number": "(11) 99999-0000"}))
    return f"zona:{z['id']}"


def _itens(vid: str, qtd: int = 1) -> list[dict[str, Any]]:
    return [{"variant_id": vid, "quantity": qtd}]


def _pedido(
    c: TestClient,
    itens: list[dict[str, Any]],
    total: str,
    *,
    opcao: str = "retirada",
    pagamento: str = "combinar",
    chave: str | None = None,
    loja: str = LA,
    email: str | None = None,
) -> Any:
    body: dict[str, Any] = {
        "items": itens,
        "customer": {"name": "Maria Souza", "whatsapp": "(11) 98765-4321", "email": email},
        "delivery": {"option_id": opcao, **({"address": ENDERECO} if opcao != "retirada" else {})},
        "payment": pagamento,
        "expected_total": total,
    }
    return c.post(
        f"{loja}/orders", json=body, headers={"Idempotency-Key": chave or str(uuid.uuid4())}
    )


def _pedidos_no_painel(c: TestClient) -> list[dict[str, Any]]:
    return _ok(c.get("/api/v1/orders"))["items"]  # type: ignore[no-any-return]


# ---------- entrega ----------


def test_dados_da_loja_e_opcoes_de_entrega(
    client: TestClient, cenario: Cenario, catalogo: dict[str, Any], entrega: str
) -> None:
    loja = _ok(client.get(LA))
    assert loja["whatsapp"] == "11999990000"
    assert loja["checkout"] == {"pix": False, "sandbox": False}  # sem Mercado Pago

    azul = catalogo["var"][("P", "Azul")]
    r = _ok(client.post(f"{LA}/delivery-options", json={"items": _itens(azul, 2), "zip_code": CEP}))
    assert r["subtotal"] == "119.80" and r["zip_code"] == "01310100"
    assert [(o["id"], o["price"]) for o in r["options"]] == [
        ("retirada", "0.00"),
        (entrega, "10.00"),
    ]
    assert r["options"][0]["instructions"] == "Rua A, 10"
    sem_cep = _ok(client.post(f"{LA}/delivery-options", json={"items": _itens(azul)}))
    assert [o["id"] for o in sem_cep["options"]] == ["retirada"]
    longe = _ok(
        client.post(f"{LA}/delivery-options", json={"items": _itens(azul), "zip_code": "69000000"})
    )
    assert [o["id"] for o in longe["options"]] == ["retirada"]
    # Loja B não tem entrega configurada: nada aparece (nem a zona da loja A).
    vestido = catalogo["vestido"]["variants"][0]["id"]
    outra = _ok(
        client.post(f"{LB}/delivery-options", json={"items": _itens(vestido), "zip_code": CEP})
    )
    assert outra["options"] == []


# ---------- pedido ----------


def test_pedido_combinado_reserva_estoque_e_aparece_no_painel(
    client: TestClient, cenario: Cenario, catalogo: dict[str, Any], entrega: str
) -> None:
    azul = catalogo["var"][("P", "Azul")]
    antes = datetime.now(UTC)
    r = _pedido(client, _itens(azul, 2), "129.80", opcao=entrega)
    p = _ok(r, 201)
    assert r.headers["cache-control"] == "no-store"
    assert len(p["token"]) == 43
    assert p["status"] == "aguardando_pagamento"
    assert (p["subtotal"], p["shipping_amount"], p["total"]) == ("119.80", "10.00", "129.80")
    assert p["items"] == [
        {
            "product_name": "Camiseta Básica",
            "options": [
                {"attribute": "Tamanho", "value": "P"},
                {"attribute": "Cor", "value": "Azul"},
            ],
            "quantity": 2,
            "unit_price": "59.90",
            "total": "119.80",
        }
    ]
    assert p["delivery"]["method"] == "entrega" and p["delivery"]["label"] == "Centro"
    assert p["delivery"]["address"]["zip_code"] == "01310100"
    assert p["customer"] == {"name": "Maria Souza", "whatsapp": "11987654321", "email": None}
    assert p["pix_available"] is False and p["whatsapp"] == "11999990000"
    # Combinar: prazo dos pedidos manuais (24 h por padrão), não os 30 min do online.
    vence = datetime.fromisoformat(p["expires_at"])
    assert vence - antes > timedelta(hours=23)

    painel = [o for o in _pedidos_no_painel(cenario.bia) if o["number"] == p["number"]]
    assert painel and painel[0]["channel"] == "loja"
    assert painel[0]["customer_name"] == "Maria Souza" and painel[0]["total"] == "129.80"

    # Sobrou 1 P-Azul: pedir 2 de novo não cria pedido nem reserva.
    _erro(_pedido(client, _itens(azul, 2), "119.80"), 409, "estoque_insuficiente")
    assert len(_pedidos_no_painel(cenario.bia)) == 1
    _ok(_pedido(client, _itens(azul, 1), "59.90"), 201)


def test_total_mudou_entrega_e_pix_indisponiveis_nao_criam_nada(
    client: TestClient, cenario: Cenario, catalogo: dict[str, Any], entrega: str
) -> None:
    azul = catalogo["var"][("P", "Azul")]
    r = _pedido(client, _itens(azul), "50.00")
    _erro(r, 409, "total_mudou")
    assert r.json()["details"] == {"total": "59.90"}
    _erro(
        _pedido(client, _itens(azul), "69.90", opcao=f"zona:{uuid.uuid4()}"),
        409,
        "entrega_indisponivel",
    )
    _erro(
        _pedido(client, _itens(azul), "59.90", pagamento="pix", email="maria@exemplo.com.br"),
        409,
        "pix_indisponivel",
    )
    meia = catalogo["meia"]["variants"][0]["id"]  # produto inativo
    _erro(_pedido(client, _itens(meia), "9.90"), 409, "estoque_insuficiente")
    # Produto de outra loja não entra no pedido desta.
    vestido = catalogo["vestido"]["variants"][0]["id"]
    _erro(_pedido(client, _itens(vestido), "120.00"), 409, "estoque_insuficiente")
    assert _pedidos_no_painel(cenario.bia) == []
    assert _pedidos_no_painel(cenario.dani) == []


def test_loja_sem_retirada_recusa_retirada(
    client: TestClient, cenario: Cenario, catalogo: dict[str, Any]
) -> None:
    azul = catalogo["var"][("P", "Azul")]
    _erro(_pedido(client, _itens(azul), "59.90"), 409, "entrega_indisponivel")


def test_pagina_do_pedido_pelo_codigo_e_reenvio_da_mesma_chave(
    client: TestClient, cenario: Cenario, catalogo: dict[str, Any], entrega: str
) -> None:
    azul = catalogo["var"][("P", "Azul")]
    chave = str(uuid.uuid4())
    p = _ok(_pedido(client, _itens(azul), "59.90", chave=chave), 201)
    r = client.get(f"{LA}/orders/{p['token']}")
    pagina = _ok(r)
    assert r.headers["cache-control"] == "no-store"
    assert pagina["number"] == p["number"] and "token" not in pagina
    assert pagina["delivery"] == {"method": "retirada", "label": "Retirar na loja", "address": None}

    falso = "x" * 43
    _erro(client.get(f"{LA}/orders/{falso}"), 404, "pedido_nao_encontrado")
    _erro(client.get(f"{LB}/orders/{p['token']}"), 404, "pedido_nao_encontrado")  # outra loja
    assert client.get(f"{LA}/orders/curto").status_code == 422

    # Reenvio (falha de rede): mesmo pedido, código novo; o antigo deixa de valer.
    r2 = _pedido(client, _itens(azul), "59.90", chave=chave)
    p2 = _ok(r2, 200)
    assert p2["number"] == p["number"] and p2["token"] != p["token"]
    _ok(client.get(f"{LA}/orders/{p2['token']}"))
    _erro(client.get(f"{LA}/orders/{p['token']}"), 404, "pedido_nao_encontrado")
    assert len(_pedidos_no_painel(cenario.bia)) == 1
    _erro(
        _pedido(client, _itens(azul, 2), "119.80", chave=chave),
        409,
        "chave_idempotencia_reutilizada",
    )


def test_pix_online_confirma_o_pedido_pelo_aviso(
    client: TestClient,
    cenario: Cenario,
    catalogo: dict[str, Any],
    entrega: str,
    fake: FakeProvider,
) -> None:
    _conectar(cenario.ana)
    assert _ok(client.get(LA))["checkout"]["pix"] is True

    azul = catalogo["var"][("P", "Azul")]
    antes = datetime.now(UTC)
    p = _ok(
        _pedido(client, _itens(azul), "59.90", pagamento="pix", email="maria@exemplo.com.br"), 201
    )
    assert p["pix_available"] is True
    assert datetime.fromisoformat(p["expires_at"]) - antes < timedelta(minutes=31)

    url = f"{LA}/orders/{p['token']}/pix"
    pix = _ok(client.post(url))
    assert pix["qr_code"] and pix["amount"] == "59.90"
    assert _ok(client.post(url))["qr_code"] == pix["qr_code"]  # o mesmo, sem cobrar duas vezes

    ref = next(iter(fake.charges))
    fake.pay(ref, "59.90")
    assert _aviso(client, ref).status_code == 200
    pago = _ok(client.get(f"{LA}/orders/{p['token']}"))
    assert pago["status"] == "confirmado" and pago["pix_available"] is False
    assert pago["expires_at"] is None
    _erro(client.post(url), 409, "pedido_nao_aguarda_pagamento")


def test_pix_de_pedido_combinado_sem_email(
    client: TestClient,
    cenario: Cenario,
    catalogo: dict[str, Any],
    entrega: str,
    fake: FakeProvider,
) -> None:
    _conectar(cenario.ana)
    azul = catalogo["var"][("P", "Azul")]
    p = _ok(_pedido(client, _itens(azul), "59.90"), 201)
    _erro(client.post(f"{LA}/orders/{p['token']}/pix"), 422, "email_pagador_obrigatorio")


def test_limite_de_pedidos_por_ip(
    client: TestClient, cenario: Cenario, catalogo: dict[str, Any], entrega: str
) -> None:
    azul = catalogo["var"][("P", "Azul")]
    for _ in range(10):
        _erro(_pedido(client, _itens(azul), "1.00"), 409, "total_mudou")
    r = _pedido(client, _itens(azul), "59.90")
    _erro(r, 429, "tentativas_demais")
    assert int(r.headers["retry-after"]) > 0


def test_migracao_0026_desce_e_sobe(
    client: TestClient,
    cenario: Cenario,
    catalogo: dict[str, Any],
    entrega: str,
    sync_engine: Engine,
) -> None:
    from alembic import command

    azul = catalogo["var"][("P", "Azul")]
    _ok(_pedido(client, _itens(azul), "59.90"), 201)
    cfg = alembic_config(OWNER_URL)
    command.downgrade(cfg, "0025")
    try:
        with sync_engine.connect() as conn:
            colunas = conn.execute(
                text(
                    "SELECT column_name FROM information_schema.columns WHERE table_name = 'orders'"
                )
            ).scalars()
            assert "public_token_hash" not in set(colunas)
            assert conn.execute(text("SELECT count(*) FROM orders")).scalar() == 1  # nada apagado
    finally:
        command.upgrade(cfg, "head")
