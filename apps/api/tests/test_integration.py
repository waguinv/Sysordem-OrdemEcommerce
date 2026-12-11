"""Prontidão com Postgres e Redis reais."""

import pytest
from fastapi.testclient import TestClient

pytestmark = pytest.mark.integration


def test_ready_com_servicos_reais(client: TestClient) -> None:
    r = client.get("/health/ready")
    assert r.status_code == 200, r.text
    assert r.json()["checks"] == {"postgres": "ok", "redis": "ok"}
