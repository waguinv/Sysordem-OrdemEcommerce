"""Marca sem banco (ADR-0025): contraste, tokens, imagens e o adaptador S3."""

import io
import uuid
from typing import Any

import boto3
import pytest
from botocore.config import Config
from botocore.response import StreamingBody
from botocore.stub import Stubber
from PIL import Image

from sysordem_api import storage
from sysordem_api.brand import colors, images
from sysordem_api.brand.schemas import BrandSettings
from sysordem_api.config import Settings

# ---------- contraste e tokens ----------


def _settings(**kw: Any) -> BrandSettings:
    base: dict[str, Any] = {
        "display_name": "Loja",
        "color_primary": "#7c5cff",
        "color_secondary": "#6a4ce2",
    }
    return BrandSettings.model_validate(base | kw)


def test_contraste_bate_com_o_wcag() -> None:
    assert round(colors.contrast("#000000", "#ffffff"), 2) == 21.0
    assert round(colors.contrast("#ffffff", "#ffffff"), 2) == 1.0
    assert round(colors.contrast("#767676", "#ffffff"), 2) == 4.54  # cinza-limite clássico


@pytest.mark.parametrize("cor", ["#ffeb3b", "#fff59d", "#d3d3d3", "#e0e0e0", "#7fdbff"])
def test_amarelo_e_cinza_claro_sao_corrigidos_sozinhos(cor: str) -> None:
    """Spec 20 §8, teste 2: link e foco ficam legíveis; o lojista é avisado."""
    tokens, adjustments = colors.build_tokens(_settings(color_primary=cor), None)
    assert tokens.primary == cor  # o botão mantém a cor da marca...
    assert colors.contrast(tokens.on_primary, cor) >= 4.5  # ...com texto legível
    assert colors.contrast(tokens.link, tokens.background) >= 4.5
    assert colors.contrast(tokens.focus, tokens.background) >= 3.0
    assert {a.token for a in adjustments} >= {"link"}
    link = next(a for a in adjustments if a.token == "link")
    assert link.chosen == cor and link.ratio_chosen < 4.5 <= link.ratio_used


@pytest.mark.parametrize(
    ("cor", "fundo"),
    [
        ("#7c5cff", "#ffffff"),
        ("#ffeb3b", "#ffffff"),
        ("#1b5e20", "#fafafa"),
        ("#3b0a8f", "#0b0f1c"),
    ],
)
def test_link_foco_e_texto_secundario_legiveis_tambem_nos_cartoes(cor: str, fundo: str) -> None:
    """A11Y-001: botões com contorno e links ficam sobre cartões, não só sobre o fundo."""
    tokens, _ = colors.build_tokens(_settings(color_primary=cor, color_background=fundo), None)
    for superficie in (tokens.background, tokens.surface):
        assert colors.contrast(tokens.link, superficie) >= 4.5
        assert colors.contrast(tokens.text_muted, superficie) >= 4.5
        assert colors.contrast(tokens.focus, superficie) >= 3.0


def test_cor_com_contraste_nao_e_mexida() -> None:
    tokens, adjustments = colors.build_tokens(_settings(color_primary="#1b5e20"), 3)
    assert adjustments == []
    assert tokens.link == tokens.focus == tokens.primary == "#1b5e20"
    assert tokens.version == 3


def test_fundo_escuro_clareia_em_vez_de_escurecer() -> None:
    s = _settings(color_primary="#3b0a8f", color_background="#0b0f1c")
    tokens, _ = colors.build_tokens(s, None)
    assert colors.contrast(tokens.text, tokens.background) >= 4.5
    assert colors.contrast(tokens.text_muted, tokens.background) >= 4.5
    assert colors.contrast(tokens.link, tokens.background) >= 4.5
    assert colors.luminance(tokens.link) > colors.luminance("#3b0a8f")


def test_cores_de_status_nunca_mudam_com_a_marca() -> None:
    """Spec 20 §8, teste 6."""
    for primary, bg in [("#ff0000", "#ffffff"), ("#00ff00", "#000000"), ("#c0292a", "#fff4dc")]:
        tokens, _ = colors.build_tokens(_settings(color_primary=primary, color_background=bg), 1)
        assert {k: getattr(tokens, k) for k in colors.STATUS} == colors.STATUS


def test_hover_aumenta_o_contraste_do_botao() -> None:
    for cor in ["#7c5cff", "#ffeb3b", "#00a888", "#111111"]:
        t, _ = colors.build_tokens(_settings(color_primary=cor), None)
        assert colors.contrast(t.on_primary, t.primary_hover) >= colors.contrast(
            t.on_primary, t.primary
        )


def test_cor_em_maiusculas_vira_minusculas_e_formato_errado_e_recusado() -> None:
    assert _settings(color_primary="#ABCDEF").color_primary == "#abcdef"
    for ruim in ["#abc", "abcdef", "#gggggg", "red"]:
        with pytest.raises(ValueError):
            _settings(color_primary=ruim)


# ---------- imagens ----------


def _png(w: int, h: int, color: tuple[int, ...] = (124, 92, 255, 255), **save: Any) -> bytes:
    img = Image.new("RGBA", (w, h), color)
    out = io.BytesIO()
    img.save(out, "PNG", **save)
    return out.getvalue()


def _gif() -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (200, 100), (124, 92, 255)).save(out, "GIF")
    return out.getvalue()


def _jpeg_com_gps(w: int, h: int) -> bytes:
    img = Image.new("RGB", (w, h), (0, 168, 136))
    exif = Image.Exif()
    exif[0x010F] = "Câmera do lojista"  # Make
    exif[0x8825] = {2: (23.0, 33.0, 0.0)}  # GPSInfo (latitude)
    out = io.BytesIO()
    img.save(out, "JPEG", exif=exif)
    return out.getvalue()


def test_logo_png_aceito_e_sugere_paletas_do_logo() -> None:
    img = Image.new("RGB", (200, 100), (124, 92, 255))
    img.paste((0, 168, 136), (100, 0, 200, 100))
    out = io.BytesIO()
    img.save(out, "PNG")
    p = images.process(out.getvalue(), "image/png", "logo_light")
    assert (p.content_type, p.extension, p.width, p.height) == ("image/png", "png", 200, 100)
    assert len(p.palettes) == 3
    assert {p.palettes[0].color_primary, p.palettes[0].color_secondary} == {"#7c5cff", "#00a888"}


def test_logo_sem_cor_nao_sugere_paleta_e_icone_nunca_sugere() -> None:
    assert (
        images.process(_png(300, 100, (20, 20, 20, 255)), "image/png", "logo_light").palettes == []
    )
    assert images.process(_png(512, 512), "image/png", "icon_square").palettes == []


def test_jpeg_perde_metadados_ao_ser_regravado() -> None:
    data = _jpeg_com_gps(300, 200)
    assert Image.open(io.BytesIO(data)).getexif()  # o original tem EXIF com GPS
    p = images.process(data, "image/jpeg", "logo_light")
    regravada = Image.open(io.BytesIO(p.content))
    assert not regravada.getexif()
    assert "icc_profile" not in regravada.info


def test_tipo_vale_pelo_conteudo_nao_pelo_cabecalho() -> None:
    p = images.process(_png(300, 100), "image/jpeg", "logo_light")  # cabeçalho mente
    assert p.content_type == "image/png"


@pytest.mark.parametrize(
    ("data", "ctype", "status", "code"),
    [
        (
            b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
            "image/svg+xml",
            415,
            "formato_nao_aceito",
        ),
        (
            b'<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>',
            "image/png",
            415,
            "formato_nao_aceito",
        ),  # SVG disfarçado de PNG
        (_gif(), "image/png", 415, "formato_nao_aceito"),  # GIF de verdade: fora da lista
        (_png(300, 100)[:-60], "image/png", 422, "imagem_invalida"),  # PNG cortado
        (b"x" * (images.MAX_BYTES + 1), "image/png", 413, "arquivo_grande"),
    ],
)
def test_recusas(data: bytes, ctype: str, status: int, code: str) -> None:
    """Spec 20 §8, teste 3: SVG com script é recusado."""
    with pytest.raises(images.ImageRejected) as e:
        images.process(data, ctype, "logo_light")
    assert (e.value.status, e.value.code) == (status, code)


def test_medidas() -> None:
    for w, h, kind in [
        (511, 511, "icon_square"),
        (600, 512, "icon_square"),
        (63, 40, "logo_light"),
    ]:
        with pytest.raises(images.ImageRejected) as e:
            images.process(_png(w, h), "image/png", kind)  # type: ignore[arg-type]
        assert e.value.code == "dimensoes_invalidas"
    images.process(_png(64, 20), "image/png", "logo_mono")


def test_bomba_de_descompressao_e_recusada_antes_de_decodificar() -> None:
    """PNG pequeno em bytes que declara 20000x20000 px: recusado pelo cabeçalho."""
    data = _png(20000, 20000, (255, 255, 255, 255), optimize=True)
    assert len(data) < images.MAX_BYTES
    with pytest.raises(images.ImageRejected) as e:
        images.process(data, "image/png", "logo_light")
    assert e.value.code == "dimensoes_invalidas"


# ---------- adaptador S3 ----------


def _s3() -> tuple[storage.S3Storage, Stubber]:
    client = boto3.client(
        "s3",
        region_name="us-east-1",
        aws_access_key_id="teste",
        aws_secret_access_key="teste",
        config=Config(s3={"addressing_style": "path"}),
    )
    return storage.S3Storage(client, "marca"), Stubber(client)


def test_s3_grava_e_le_com_a_chave_da_empresa() -> None:
    import asyncio

    s3, stub = _s3()
    tenant = uuid.uuid4()
    key = storage.tenant_key(tenant, "brand", "x.png")
    assert key == f"tenants/{tenant}/brand/x.png"
    stub.add_response(
        "put_object",
        {},
        {"Bucket": "marca", "Key": key, "Body": b"png", "ContentType": "image/png"},
    )
    stub.add_response(
        "get_object",
        {"Body": StreamingBody(io.BytesIO(b"png"), 3)},
        {"Bucket": "marca", "Key": key},
    )
    stub.add_client_error("get_object", service_error_code="NoSuchKey", http_status_code=404)
    stub.add_client_error("put_object", service_error_code="AccessDenied", http_status_code=403)

    async def go() -> None:
        await s3.put(key, b"png", "image/png")
        assert await s3.get(key) == b"png"
        with pytest.raises(storage.StorageNotFound):
            await s3.get("tenants/x/brand/sumiu.png")
        with pytest.raises(storage.StorageError) as e:
            await s3.put(key, b"png", "image/png")
        assert "AccessDenied" not in str(e.value)  # não repassa detalhes da resposta

    with stub:
        asyncio.run(go())
    stub.assert_no_pending_responses()


def test_sem_bucket_ou_chaves_nao_ha_armazenamento() -> None:
    base: dict[str, Any] = {
        "database_url": "postgresql://x@y/z",
        "redis_url": "redis://y",
        "storage_endpoint_url": "http://storage:8333",
    }
    assert storage.build(Settings.model_validate(base)) is None
    assert storage.build(Settings.model_validate(base | {"storage_bucket": "m"})) is None
    completo = base | {
        "storage_bucket": "m",
        "storage_access_key": "a",
        "storage_secret_key": "b",
    }
    assert isinstance(storage.build(Settings.model_validate(completo)), storage.S3Storage)
