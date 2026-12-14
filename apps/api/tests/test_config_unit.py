"""Configuração lida do ambiente (implantação: infra/deploy/.env.example)."""

import pytest

from sysordem_api.config import DatabaseSettings, Settings


def test_variavel_vazia_conta_como_ausente(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_DATABASE_URL", "postgresql://u:s@h/d")
    monkeypatch.setenv("API_REDIS_URL", "redis://h")
    for nome in ("API_PAYMENTS_KEY", "API_ME_CLIENT_ID", "API_ME_CLIENT_SECRET", "API_SMTP_HOST"):
        monkeypatch.setenv(nome, "")
    s = Settings(_env_file=None)  # type: ignore[call-arg]
    assert s.payments_key is None
    assert s.me_client_id is None
    assert s.me_client_secret is None
    assert s.smtp_host is None


def test_url_de_migracao_vazia_usa_a_da_api(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("API_MIGRATION_DATABASE_URL", "")
    monkeypatch.setenv("API_DATABASE_URL", "postgresql://app@h/d")
    assert DatabaseSettings(_env_file=None).url() == "postgresql://app@h/d"  # type: ignore[call-arg]
