"""Cadastro por foto (AI-001, ADR-0041), sem banco e sem rede.

O adaptador da Anthropic roda contra um transporte falso: confere o pedido que sairia e reage a
respostas simuladas. Nenhum teste chama a Anthropic.
"""

import asyncio
import io
import json
import uuid
from typing import Any

import httpx2
import pytest
from PIL import Image

from sysordem_api.ai import images, provider, service
from sysordem_api.ai.provider import AnthropicProvider, Hints, RawAttribute, RawDraft, TokenUsage
from sysordem_api.ai.schemas import AiUsageOut, ProductDraftOut
from sysordem_api.catalog.models import Attribute, Category
from sysordem_api.config import Settings
from sysordem_api.main import app


def _foto(w: int, h: int, fmt: str = "JPEG", mode: str = "RGB", **save: Any) -> bytes:
    out = io.BytesIO()
    cor = (200, 30, 60, 0) if mode == "RGBA" else (200, 30, 60)
    Image.new(mode, (w, h), cor if mode != "P" else 1).save(out, fmt, **save)
    return out.getvalue()


# ---------- contrato ----------


def test_rascunho_nunca_tem_preco() -> None:
    for model in (ProductDraftOut, RawDraft):
        assert not set(model.model_fields) & {"price", "cost", "preco", "custo"}


def test_rotas_no_contrato() -> None:
    paths = app.openapi()["paths"]
    foto = paths["/api/v1/ai/product-draft"]["post"]
    assert set(foto["requestBody"]["content"]) == {"image/png", "image/jpeg", "image/webp"}
    assert {"402", "413", "415", "422", "503"} <= set(foto["responses"])
    assert "get" in paths["/api/v1/ai/usage"]


def test_limite_de_fotos_no_contrato_do_plano() -> None:
    schema = app.openapi()["components"]["schemas"]["LimitOut"]["properties"]["key"]
    assert "ia_fotos_mes" in schema["enum"]


# ---------- foto ----------


def test_foto_sai_jpeg_reduzida_e_sem_metadados() -> None:
    exif = Image.Exif()
    exif[0x8825] = {2: (22.0, 54.0, 0.0)}  # GPS: latitude
    exif[0x0112] = 6  # foto deitada: o servidor gira antes de tirar o EXIF
    original = _foto(4000, 3000, exif=exif.tobytes())
    out = images.prepare(original, "image/jpeg")
    img = Image.open(io.BytesIO(out.jpeg))
    assert img.format == "JPEG"
    assert max(img.size) <= images.SIDE_OUT
    assert img.size == (out.width, out.height)
    assert img.height > img.width  # girou pelo EXIF
    assert not img.getexif()
    assert "exif" not in img.info and "icc_profile" not in img.info


def test_png_transparente_vira_fundo_branco() -> None:
    out = images.prepare(_foto(300, 300, "PNG", "RGBA"), "image/png")
    img = Image.open(io.BytesIO(out.jpeg))
    assert img.mode == "RGB"
    assert img.getpixel((10, 10)) == pytest.approx((255, 255, 255), abs=3)


def test_webp_aceito() -> None:
    assert images.prepare(_foto(800, 600, "WEBP"), "image/webp").width == 800


@pytest.mark.parametrize(
    ("data", "ctype", "status", "code"),
    [
        (b"x" * (5 * 1024 * 1024 + 1), "image/jpeg", 413, "arquivo_grande"),
        (b"<svg/>", "image/svg+xml", 415, "formato_nao_aceito"),
        (b"nao e imagem", "image/jpeg", 415, "formato_nao_aceito"),
        (_foto(300, 300, "GIF", "P"), "image/png", 415, "formato_nao_aceito"),
        (_foto(40, 40), "image/jpeg", 422, "imagem_invalida"),
        (_foto(300, 300)[:200], "image/jpeg", 422, "imagem_invalida"),
    ],
)
def test_foto_recusada(data: bytes, ctype: str, status: int, code: str) -> None:
    with pytest.raises(images.PhotoRejected) as e:
        images.prepare(data, ctype)
    assert (e.value.status, e.value.code) == (status, code)


def test_foto_gigante_recusada_antes_de_abrir_os_pixels(monkeypatch: pytest.MonkeyPatch) -> None:
    def nunca(*_a: Any) -> None:
        raise AssertionError("decodificou os pixels")

    big = _foto(13_000, 10, "PNG")
    monkeypatch.setattr(Image.Image, "load", nunca)
    with pytest.raises(images.PhotoRejected) as e:
        images.prepare(big, "image/png")
    assert e.value.code == "imagem_invalida"


# ---------- custo e teto ----------


def test_custo_em_micro_dolares_arredonda_para_cima() -> None:
    u = TokenUsage(
        provider.MODEL,
        input_tokens=1000,
        output_tokens=300,
        cache_read_tokens=700,
        cache_write_tokens=0,
    )
    # 1000 x 0,10 + 300 x 0,50 + 700 x 0,01 = 100 + 150 + 7
    assert u.cost_micro_usd() == 257
    assert TokenUsage(provider.MODEL, 1, 0).cost_micro_usd() == 1  # nunca zero com uso
    assert TokenUsage(provider.MODEL, 0, 0, cache_write_tokens=8).cost_micro_usd() == 1


def test_teto_da_plataforma() -> None:
    assert service.under_budget(19_999_999, 20)
    assert not service.under_budget(20_000_000, 20)
    assert not service.under_budget(0, 0)


def test_sem_chave_a_ia_fica_desligada() -> None:
    cfg = Settings(database_url="postgresql://x/y", redis_url="redis://x")  # type: ignore[arg-type]
    assert provider.build(cfg) is None


# ---------- rascunho ----------


def _cats() -> tuple[list[Category], dict[Attribute, list[str]]]:
    t = uuid.uuid4()
    vestidos = Category(id=uuid.uuid4(), tenant_id=t, name="Vestidos")
    cor = Attribute(id=uuid.uuid4(), tenant_id=t, name="Cor")
    return [vestidos], {cor: ["Azul-marinho", "Off-white"]}


USO = AiUsageOut(used=1, max=30, available=True)


def test_rascunho_casa_categoria_e_atributos_pelo_nome() -> None:
    cats, attrs = _cats()
    raw = RawDraft(
        is_product=True,
        name="  Vestido   midi floral  ",
        description="Vestido leve.",
        category="vestidos",
        unit="un",
        attributes=[
            RawAttribute(name="COR", values=["azul-marinho", "Vermelho", "Vermelho", ""]),
            RawAttribute(name="Tamanho", values=["P", "M"]),
            RawAttribute(name="cor", values=["Verde"]),  # repetido: fica o primeiro
            RawAttribute(name="Estampa", values=[]),  # sem valores: some
            RawAttribute(name="Comprimento", values=["Midi"]),
            RawAttribute(name="Gola", values=["V"]),  # passou de 3
        ],
        notes=["Confira o tecido", " ", "x" * 300],
    )
    d = service.to_draft(raw, cats, attrs, USO)
    assert d.name == "Vestido midi floral"
    assert (d.category, d.category_id) == ("Vestidos", str(cats[0].id))
    cor = next(iter(attrs))
    assert [(a.name, a.attribute_id, a.values) for a in d.attributes] == [
        ("Cor", str(cor.id), ["Azul-marinho", "Vermelho"]),
        ("Tamanho", None, ["P", "M"]),
        ("Comprimento", None, ["Midi"]),
    ]
    assert d.notes == ["Confira o tecido", "x" * 200]
    assert d.usage == USO


def test_rascunho_sem_categoria_conhecida_e_textos_cortados() -> None:
    cats, attrs = _cats()
    raw = RawDraft(
        is_product=True,
        name="",
        description="a" * 3000,
        category="Bolsas",
        unit="par",
        attributes=[],
        notes=[],
    )
    d = service.to_draft(raw, cats, attrs, USO)
    assert d.name == "Produto"
    assert len(d.description) == 2000
    assert (d.category, d.category_id) == ("Bolsas", None)
    assert d.unit == "par"


def test_nome_normalizado_sem_acento_e_maiusculas() -> None:
    assert service.norm("  Calçados   Femininos ") == service.norm("CALCADOS femininos")


# ---------- adaptador Anthropic (transporte falso) ----------

RASCUNHO = {
    "is_product": True,
    "name": "Vestido midi floral",
    "description": "Vestido leve de alça.",
    "category": "Vestidos",
    "unit": "un",
    "attributes": [{"name": "Cor", "values": ["Azul"]}],
    "notes": ["Confira o tecido"],
}


def _mensagem(stop: str = "end_turn", text: str | None = None) -> dict[str, Any]:
    return {
        "id": "msg_teste",
        "type": "message",
        "role": "assistant",
        "model": provider.MODEL,
        "content": [{"type": "text", "text": text if text is not None else json.dumps(RASCUNHO)}],
        "stop_reason": stop,
        "stop_sequence": None,
        "usage": {
            "input_tokens": 1800,
            "output_tokens": 250,
            "cache_creation_input_tokens": 0,
            "cache_read_input_tokens": 600,
        },
    }


def _rodar(status: int, body: dict[str, Any]) -> tuple[provider.AiAnswer, list[dict[str, Any]]]:
    pedidos: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert request.url.path == "/v1/messages"
        credencial = str(request.headers.get("x-api-key") or request.headers.get("authorization"))
        assert "chave-de-teste" in credencial
        pedidos.append(json.loads(request.content))
        return httpx2.Response(status, json=body, headers={"retry-after-ms": "1"})

    async def go() -> provider.AiAnswer:
        http = httpx2.AsyncClient(transport=httpx2.MockTransport(handler))
        p = AnthropicProvider("chave-de-teste", 5, http_client=http)
        try:
            return await p.describe_product(
                b"\xff\xd8jpeg", Hints(["Vestidos"], {"Cor": ["Azul", "Preto"]})
            )
        finally:
            await p.aclose()

    return asyncio.run(go()), pedidos


def test_pedido_a_anthropic() -> None:
    answer, pedidos = _rodar(200, _mensagem())
    assert len(pedidos) == 1
    body = pedidos[0]
    assert body["model"] == "claude-haiku-5-5"
    assert body["output_config"]["effort"] == "low"
    assert body["output_config"]["format"]["type"] == "json_schema"
    schema = body["output_config"]["format"]["schema"]
    assert schema["additionalProperties"] is False
    assert not set(schema["properties"]) & {"price", "cost", "preco", "custo"}
    assert body["system"][0]["cache_control"] == {"type": "ephemeral"}
    assert "preço" in body["system"][0]["text"]  # a regra de nunca falar de preço
    # Nada que muda por pedido no texto fixo (senão o cache nunca acerta).
    assert "Azul, Preto" not in body["system"][0]["text"]
    image, hint = body["messages"][0]["content"]
    assert image["type"] == "image" and image["source"]["media_type"] == "image/jpeg"
    assert "Vestidos" in hint["text"] and "Azul, Preto" in hint["text"]
    assert not {"temperature", "top_p", "top_k", "thinking"} & set(body)

    assert answer.draft is not None and answer.draft.name == "Vestido midi floral"
    assert answer.usage == TokenUsage(provider.MODEL, 1800, 250, 600, 0)


@pytest.mark.parametrize(
    "msg",
    [
        _mensagem(stop="refusal"),
        _mensagem(stop="max_tokens", text='{"is_product": true, "name": "Ves'),
        _mensagem(text='{"is_product": true}'),
    ],
)
def test_resposta_sem_rascunho_ainda_registra_o_uso(msg: dict[str, Any]) -> None:
    answer, _ = _rodar(200, msg)
    assert answer.draft is None
    assert answer.usage.input_tokens == 1800


@pytest.mark.parametrize("status", [400, 401, 403, 429, 529])
def test_erro_da_anthropic_vira_indisponivel(status: int, caplog: pytest.LogCaptureFixture) -> None:
    erro = {"type": "error", "error": {"type": "x", "message": "segredo-que-nao-pode-vazar"}}
    with pytest.raises(provider.AIUnavailable):
        _rodar(status, erro)
    assert "segredo-que-nao-pode-vazar" not in caplog.text
    assert "chave-de-teste" not in caplog.text
