"""Configuração lida do ambiente. Valores sensíveis usam SecretStr para não vazar em logs."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="API_", env_file=".env", extra="ignore")

    env: Literal["local", "test", "staging", "production"] = "local"
    database_url: SecretStr
    redis_url: SecretStr
    # Tempo máximo de cada verificação de prontidão, em segundos.
    ready_timeout_s: float = 2.0

    # Sessão (ADR-0015). "__Host-" obriga Secure, Path=/ e nenhum Domain no navegador.
    cookie_name: str = "__Host-sysordem_sessao"
    cookie_secure: bool = True
    session_idle_hours: int = 12
    session_absolute_days: int = 30

    # Proxies cujo X-Forwarded-For é confiável (IPs ou redes CIDR, separados por vírgula).
    # Deve ser SÓ o app web: qualquer outro poderia forjar o IP e fugir do limite por IP.
    trusted_proxies: str = "127.0.0.1"

    # Limite de tentativas de login (janela deslizante simples por contador no Redis).
    login_window_s: int = 900
    login_max_failures_per_email: int = 5
    login_max_failures_per_ip: int = 20

    @model_validator(mode="after")
    def _cookie_coerente(self) -> Self:
        if self.cookie_name.startswith("__Host-") and not self.cookie_secure:
            raise ValueError("cookie com prefixo __Host- exige API_COOKIE_SECURE=true")
        if self.env in ("staging", "production") and not self.cookie_secure:
            raise ValueError("API_COOKIE_SECURE=false só é permitido em local/test")
        return self


class DatabaseSettings(BaseSettings):
    """Só o necessário para migrar: a etapa de migração não precisa de Redis nem de cookie."""

    model_config = SettingsConfigDict(env_prefix="API_", env_file=".env", extra="ignore")

    database_url: SecretStr


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # campos obrigatórios vêm do ambiente
