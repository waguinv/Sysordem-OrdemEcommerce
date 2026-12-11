"""Prontidão com Postgres e Redis reais."""

import pytest
from fastapi.testclient import TestClient

from sysordem_api.config import Settings

pytestmark = pytest.mark.integration


def test_ready_com_servicos_reais(client: TestClient) -> None:
    r = client.get("/health/ready")
    assert r.status_code == 200, r.text
    assert r.json()["checks"] == {"postgres": "ok", "redis": "ok", "rls": "ok"}


def test_ready_falha_se_o_papel_ignora_rls(settings: Settings) -> None:
    from conftest import OWNER_URL, make_settings

    from sysordem_api.main import create_app

    # Na CI o dono é superusuário: conectar a API com ele deve deixá-la "não pronta".
    app = create_app(settings=make_settings(database_url=OWNER_URL))
    with TestClient(app) as c:
        r = c.get("/health/ready")
    assert r.status_code == 503
    assert r.json()["checks"]["rls"] == "falhou"
