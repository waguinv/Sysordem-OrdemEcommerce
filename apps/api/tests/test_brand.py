"""Marca por empresa contra Postgres (ADR-0025): rascunho, imagens, publicar, restaurar,
permissões e isolamento entre empresas. O armazenamento S3 é trocado por um em memória.

Cenário do conftest: ana (dona de A), bia (administradora de A), caio (equipe de A),
dani (dona de B, outra empresa).
"""

import io
import uuid
from typing import Any

import httpx2 as httpx
import pytest
from conftest import Cenario
from PIL import Image
from sqlalchemy import Engine, text
from sqlalchemy.exc import ProgrammingError

from sysordem_api import storage
from sysordem_api.brand import colors

pytestmark = pytest.mark.integration


class MemoryStorage:
    def __init__(self) -> None:
        self.files: dict[str, tuple[bytes, str]] = {}
        self.down = False

    async def put(self, key: str, data: bytes, content_type: str) -> None:
        if self.down:
            raise storage.StorageError("fora do ar")
        self.files[key] = (data, content_type)

    async def get(self, key: str) -> bytes:
        if self.down:
            raise storage.StorageError("fora do ar")
        if key not in self.files:
            raise storage.StorageNotFound(key)
        return self.files[key][0]


@pytest.fixture(autouse=True)
def mem(monkeypatch: pytest.MonkeyPatch) -> MemoryStorage:
    found = MemoryStorage()
    monkeypatch.setattr(storage, "build", lambda cfg: found)
    return found


def _ok(r: httpx.Response, status: int = 200) -> Any:
    assert r.status_code == status, r.text
    return r.json()


def _erro(r: httpx.Response, status: int, code: str) -> None:
    assert r.status_code == status, r.text
    assert r.json()["code"] == code, r.text


def _png(w: int, h: int, rgb: tuple[int, int, int] = (0, 168, 136)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (w, h), rgb).save(out, "PNG")
    return out.getvalue()


def _enviar(c: Any, kind: str, data: bytes, ctype: str = "image/png") -> httpx.Response:
    r: httpx.Response = c.post(
        f"/api/v1/brand/assets?kind={kind}", content=data, headers={"Content-Type": ctype}
    )
    return r


def _rascunho(c: Any, **kw: Any) -> dict[str, Any]:
    body = {"display_name": "Loja da Ana", "color_primary": "#1b5e20", "color_secondary": "#00a888"}
    return _ok(c.put("/api/v1/brand/draft", json=body | kw))  # type: ignore[no-any-return]


def test_fluxo_completo_rascunho_imagem_publicar_restaurar(
    cenario: Cenario, mem: MemoryStorage, sync_engine: Engine
) -> None:
    ana = cenario.ana
    # Sem nada salvo: tema padrão com o nome da empresa, nada publicado.
    inicio = _ok(ana.get("/api/v1/brand"))
    assert inicio["published"] is None and inicio["has_unpublished_changes"] is True
    assert inicio["draft"]["color_primary"] == colors.DEFAULT_PRIMARY
    padrao = _ok(cenario.caio.get("/api/v1/brand/tokens"))
    assert padrao["version"] is None and padrao["primary"] == colors.DEFAULT_PRIMARY

    # Envia logo e ícone; a imagem fica com a chave da empresa.
    logo = _ok(_enviar(ana, "logo_light", _png(300, 100)), 201)
    assert logo["suggested_palettes"][0]["color_primary"] == "#00a888"
    icone = _ok(_enviar(ana, "icon_square", _png(512, 512)), 201)
    assert all(k.startswith(f"tenants/{cenario.a}/brand/") for k in mem.files)

    # Rascunho com amarelo claro: a prévia já mostra a correção.
    marca = _rascunho(
        ana, color_primary="#ffeb3b", logo_light_id=logo["id"], icon_square_id=icone["id"]
    )
    assert "link" in {a["token"] for a in marca["adjustments"]}
    assert marca["published"] is None
    assert _ok(cenario.caio.get("/api/v1/brand/tokens"))["version"] is None  # nada no ar ainda

    v1 = _ok(ana.post("/api/v1/brand/publish"), 201)
    assert v1["version"] == 1 and v1["restored_from"] is None
    assert v1["tokens"]["logo_light_url"] == f"/api/v1/brand/assets/{logo['id']}"
    assert colors.contrast(v1["tokens"]["link"], v1["tokens"]["background"]) >= 4.5
    _erro(ana.post("/api/v1/brand/publish"), 409, "sem_mudancas")

    # Equipe vê a marca publicada e baixa o logo.
    tokens = _ok(cenario.caio.get("/api/v1/brand/tokens"))
    assert tokens["version"] == 1 and tokens["primary"] == "#ffeb3b"
    img = cenario.caio.get(tokens["logo_light_url"])
    assert img.status_code == 200 and img.headers["content-type"] == "image/png"
    assert img.headers["x-content-type-options"] == "nosniff"
    assert Image.open(io.BytesIO(img.content)).size == (300, 100)

    # Versão 2 com outra cor; depois volta para a 1 (spec 20 §8, teste 4).
    _rascunho(ana, color_primary="#c0292a", logo_light_id=logo["id"])
    v2 = _ok(cenario.bia.post("/api/v1/brand/publish"), 201)
    assert v2["version"] == 2 and v2["adjustments"] == []
    v3 = _ok(ana.post("/api/v1/brand/versions/1/restore"), 201)
    assert v3["version"] == 3 and v3["restored_from"] == 1
    assert v3["settings"] == v1["settings"] and v3["tokens"] | {"version": 1} == v1["tokens"]
    depois = _ok(ana.get("/api/v1/brand"))
    assert depois["draft"] == v1["settings"] and depois["has_unpublished_changes"] is False
    _erro(ana.post("/api/v1/brand/versions/3/restore"), 409, "sem_mudancas")
    _erro(ana.post("/api/v1/brand/versions/9/restore"), 404, "versao_nao_encontrada")
    lista = _ok(ana.get("/api/v1/brand/versions"))
    assert [v["version"] for v in lista] == [3, 2, 1]

    with sync_engine.connect() as conn:
        auditoria = conn.execute(
            text(
                "SELECT changes->>'version', changes->>'restored_from' FROM audit_log"
                " WHERE action = 'marca.publicada' ORDER BY (changes->>'version')::int"
            )
        ).all()
    assert [tuple(r) for r in auditoria] == [("1", None), ("2", None), ("3", "1")]


def test_imagem_errada_para_o_campo_e_recusas_de_envio(
    cenario: Cenario, mem: MemoryStorage
) -> None:
    ana = cenario.ana
    logo = _ok(_enviar(ana, "logo_light", _png(300, 100)), 201)
    _erro(
        ana.put(
            "/api/v1/brand/draft",
            json={
                "display_name": "Loja",
                "color_primary": "#1b5e20",
                "color_secondary": "#00a888",
                "icon_square_id": logo["id"],  # logo no campo do ícone
            },
        ),
        422,
        "imagem_invalida_para_campo",
    )
    _erro(_enviar(ana, "icon_square", _png(300, 100)), 422, "dimensoes_invalidas")
    _erro(
        _enviar(ana, "logo_light", b"<svg><script/></svg>", "image/svg+xml"),
        415,
        "formato_nao_aceito",
    )
    _erro(_enviar(ana, "logo_light", b"x" * (2 * 1024 * 1024 + 1)), 413, "arquivo_grande")
    _erro(_enviar(ana, "outro", _png(300, 100)), 422, "dados_invalidos")
    mem.down = True
    _erro(_enviar(ana, "logo_light", _png(300, 100)), 503, "armazenamento_indisponivel")
    _erro(ana.get(f"/api/v1/brand/assets/{logo['id']}"), 503, "armazenamento_indisponivel")


def test_permissoes_e_csrf(cenario: Cenario) -> None:
    caio = cenario.caio  # equipe: vê a marca no ar, não edita
    _ok(caio.get("/api/v1/brand/tokens"))
    _erro(caio.get("/api/v1/brand"), 403, "sem_permissao")
    _erro(caio.post("/api/v1/brand/publish"), 403, "sem_permissao")
    _erro(_enviar(caio, "logo_light", _png(300, 100)), 403, "sem_permissao")
    _ok(cenario.bia.get("/api/v1/brand"))  # administradora edita
    r = cenario.ana.post("/api/v1/brand/publish", headers={"X-Requested-With": ""})
    _erro(r, 403, "csrf")


def test_empresa_b_nunca_ve_a_marca_nem_as_imagens_da_a(
    cenario: Cenario, app_engine: Engine
) -> None:
    """Spec 20 §8, teste 1."""
    ana, dani = cenario.ana, cenario.dani
    logo = _ok(_enviar(ana, "logo_light", _png(300, 100)), 201)
    _rascunho(ana, logo_light_id=logo["id"])
    _ok(ana.post("/api/v1/brand/publish"), 201)

    assert _ok(dani.get("/api/v1/brand/tokens"))["version"] is None
    assert _ok(dani.get("/api/v1/brand"))["published"] is None
    _erro(dani.get(f"/api/v1/brand/assets/{logo['id']}"), 404, "imagem_nao_encontrada")
    assert _ok(dani.get("/api/v1/brand/versions")) == []
    _erro(dani.post("/api/v1/brand/versions/1/restore"), 404, "versao_nao_encontrada")
    # B não usa a imagem de A no próprio rascunho.
    _erro(
        dani.put(
            "/api/v1/brand/draft",
            json={
                "display_name": "Loja B",
                "color_primary": "#1b5e20",
                "color_secondary": "#00a888",
                "logo_light_id": logo["id"],
            },
        ),
        422,
        "imagem_invalida_para_campo",
    )

    # No banco, com o papel da API: sem empresa no contexto, nada aparece.
    with app_engine.connect() as conn:
        for table in ("brand_assets", "brand_drafts", "brand_versions"):
            assert conn.execute(text(f"SELECT count(*) FROM {table}")).scalar_one() == 0  # noqa: S608


def test_versao_publicada_e_imagens_nao_mudam_nem_somem(
    cenario: Cenario, app_engine: Engine
) -> None:
    _ok(_enviar(cenario.ana, "logo_light", _png(300, 100)), 201)
    _ok(cenario.ana.post("/api/v1/brand/publish"), 201)
    for sql in (
        "UPDATE brand_versions SET version = 99",
        "DELETE FROM brand_versions",
        "DELETE FROM brand_assets",
        "UPDATE brand_assets SET storage_key = 'x'",
    ):
        with app_engine.connect() as conn, pytest.raises(ProgrammingError):  # sem permissão
            conn.execute(text(sql))


def test_chave_do_arquivo_sempre_com_o_prefixo_da_empresa(
    cenario: Cenario, sync_engine: Engine
) -> None:
    with sync_engine.begin() as conn, pytest.raises(Exception, match="ck_brand_assets_prefixo"):
        conn.execute(
            text(
                "INSERT INTO brand_assets (id, tenant_id, kind, storage_key, content_type,"
                " size_bytes, width, height, sha256, created_at) VALUES (:id, :t, 'logo_light',"
                " :k, 'image/png', 10, 100, 100, 'x', now())"
            ),
            {"id": uuid.uuid4(), "t": cenario.a, "k": f"tenants/{cenario.b}/brand/x.png"},
        )


def test_marca_publicada_usa_as_regras_de_contraste_atuais(
    cenario: Cenario, sync_engine: Engine
) -> None:
    """A11Y-001: uma versão publicada com cores calculadas por uma regra antiga é servida já
    corrigida, sem o lojista publicar de novo; o registro da versão continua como estava."""
    _rascunho(cenario.ana, color_primary="#7c5cff")
    _ok(cenario.ana.post("/api/v1/brand/publish"), 201)
    with sync_engine.begin() as conn:  # simula tokens gravados por uma regra antiga
        conn.execute(
            text("UPDATE brand_versions SET tokens = jsonb_set(tokens, '{link}', '\"#ffff00\"')")
        )
    t = _ok(cenario.caio.get("/api/v1/brand/tokens"))
    assert t["version"] == 1 and t["primary"] == "#7c5cff"
    for fundo in (t["background"], t["surface"]):
        assert colors.contrast(t["link"], fundo) >= 4.5
    loja = _ok(cenario.caio.get("/api/v1/storefront/atelie-a"))
    assert loja["brand"]["link"] == t["link"]
