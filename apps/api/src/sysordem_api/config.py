"""Configuração lida do ambiente. Valores sensíveis usam SecretStr para não vazar em logs."""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="API_", env_file=".env", extra="ignore")

    env: Literal["local", "test", "staging", "production"] = "local"
    database_url: SecretStr
    redis_url: SecretStr
    # Tempo máximo de cada verificação de prontidão, em segundos.
    ready_timeout_s: float = 2.0


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # campos obrigatórios vêm do ambiente
