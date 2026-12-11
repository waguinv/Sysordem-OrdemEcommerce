"""Teste com Postgres e Redis reais. Roda na CI; localmente só com os serviços no ar."""

import os

import pytest
from fastapi.testclient import TestClient

from sysordem_api.config import Settings
from sysordem_api.main import create_app

pytestmark = pytest.mark.integration

_HAS_SERVICES = bool(os.environ.get("API_DATABASE_URL") and os.environ.get("API_REDIS_URL"))


@pytest.mark.skipif(not _HAS_SERVICES, reason="API_DATABASE_URL/API_REDIS_URL não definidos")
def test_ready_com_servicos_reais() -> None:
    settings = Settings()  # type: ignore[call-arg]
    with TestClient(create_app(settings=settings)) as client:
        r = client.get("/health/ready")
    assert r.status_code == 200, r.text
    assert r.json()["checks"] == {"postgres": "ok", "redis": "ok"}
