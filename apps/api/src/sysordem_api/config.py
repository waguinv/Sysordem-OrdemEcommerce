"""Configuração lida do ambiente. Valores sensíveis usam SecretStr para não vazar em logs."""

from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # Variável vazia conta como ausente: "API_ME_CLIENT_ID=" no arquivo de produção desliga o
    # recurso em vez de virar um valor vazio (que quebraria a cifra ou a conexão).
    model_config = SettingsConfigDict(
        env_prefix="API_", env_file=".env", extra="ignore", env_ignore_empty=True
    )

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

    # Worker (ADR-0024): de quanto em quanto tempo roda as rotinas (vencimentos).
    worker_interval_s: int = Field(default=60, ge=10, le=3600)

    # Arquivos (ADR-0025): armazenamento S3 (SeaweedFS no servidor; R2, Backblaze ou AWS por
    # configuração). Sem bucket, o envio de imagens responde 503 e o resto funciona.
    storage_endpoint_url: str | None = None  # vazio = AWS
    storage_bucket: str | None = None
    storage_region: str = "us-east-1"
    storage_access_key: SecretStr | None = None
    storage_secret_key: SecretStr | None = None

    # Pagamentos (ADR-0023). Sem a aplicação do Mercado Pago e a chave de cifra, as rotas de
    # pagamento respondem 409 `pagamentos_indisponiveis` e o resto do sistema funciona.
    mp_client_id: str | None = None
    mp_client_secret: SecretStr | None = None
    mp_webhook_secret: SecretStr | None = None
    mp_redirect_uri: str | None = None
    mp_api_url: str = "https://api.mercadopago.com"
    mp_auth_url: str = "https://auth.mercadopago.com/authorization"
    # Chave AES-256 dos tokens das lojas: 32 bytes em base64 (urlsafe). Nunca no Git.
    payments_key: SecretStr | None = None
    payments_key_id: str = "k1"
    # Tela do painel para onde o navegador volta depois de autorizar no Mercado Pago.
    payments_return_url: str = "http://localhost:3000/configuracoes/pagamentos"

    # Frete (SHP-001, ADR-0032). Sem a aplicação do Melhor Envio (ou sem `payments_key`, que
    # também cifra os tokens de frete), as rotas de frete respondem 409 `frete_indisponivel`.
    me_client_id: str | None = None
    me_client_secret: SecretStr | None = None
    me_redirect_uri: str | None = None
    # Sandbox por padrão; produção (https://melhorenvio.com.br) só com decisão do dono.
    me_api_url: str = "https://sandbox.melhorenvio.com.br"
    # Obrigatório pelo Melhor Envio: nome da aplicação e e-mail de contato do suporte.
    me_user_agent: str = "Ordem+ E-commerce"
    shipping_return_url: str = "http://localhost:3000/configuracoes/frete"

    # Automações (AUT-001, ADR-0036): webhook do n8n da plataforma e o segredo da assinatura
    # HMAC. Sem os dois, nada é entregue e o evento de teste responde 409.
    automation_webhook_url: str | None = None
    automation_secret: SecretStr | None = None

    # Verificação em duas etapas (FND-003, ADR-0039). Ligado: as ações sensíveis exigem a segunda
    # etapa na sessão. Desligar só em teste ou emergência.
    mfa_required_for_sensitive: bool = True
    # SUB-001 (ADR-0040): uma empresa em teste grátis por dono. Os testes desligam e ligam.
    trial_one_per_owner: bool = True
    mfa_issuer: str = "Ordem+ E-commerce"

    # Suporte padrão SysOrdem (SUP-001, ADR-0037): API da SysOrdem Central (termina em `/api`)
    # e o segredo HMAC do produto (32+ caracteres; menor que isso, desligado). Sem os dois,
    # abrir chamado responde 409 e a tela oferece só o WhatsApp do suporte.
    support_central_url: str | None = None
    support_central_secret: SecretStr | None = None
    support_instance_id: str = "ecommerce-local"
    # Número do WhatsApp do suporte da SysOrdem (só dígitos, com DDI).
    support_whatsapp: str | None = Field(default=None, pattern=r"^\d{10,15}$")
    # Suporte remoto (SUP-001 parte B, ADR-0038): painel do SysOrdem Remote Support e o segredo
    # desta integração (32+ caracteres). Sem os dois, o cartão de suporte remoto não aparece.
    remote_support_url: str | None = None
    remote_support_secret: SecretStr | None = None
    # Planos e cobrança pela Central (SUB-001, ADR-0040): segredo HMAC da API de administração
    # `/api/central/v1` (32+ caracteres; o mesmo ECOMMERCE_ADMIN_SECRET da Central). Sem ele,
    # essa API responde 503 e nada muda.
    central_admin_secret: SecretStr | None = None
    # Cadastro de produto por foto com IA (AI-001, ADR-0041): chave da API da Anthropic, só no
    # `.env.producao`. Sem ela, a IA fica indisponível (503 `ia_indisponivel`) e o painel esconde
    # o botão. O teto é a soma do mês de TODAS as empresas; passou, a IA pausa até o dia 1º.
    anthropic_api_key: SecretStr | None = None
    ai_monthly_budget_usd: float = Field(default=20.0, ge=0, le=1000)
    ai_timeout_s: float = Field(default=45.0, gt=0, le=120)

    # E-mail por SMTP (FND-004, ADR-0028). Sem host, nada é enviado: convites saem com
    # `email_sent=false` e o pedido de nova senha responde 202 do mesmo jeito.
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    smtp_user: str | None = None
    smtp_password: SecretStr | None = None
    smtp_timeout_s: float = Field(default=10.0, gt=0, le=60)
    email_from: str = "Ordem+ <nao-responda@localhost>"
    # Endereço do app web usado nos links dos e-mails (convite e nova senha).
    app_base_url: str = "http://localhost:3000"
    # Limite de pedidos de convite/senha sem login, por IP e por e-mail, na janela do login.
    access_max_per_ip: int = 30
    access_max_per_email: int = 5
    # Cadastro aberto (ADR-0043): desligar responde 403 `cadastro_fechado`, para conter abuso sem
    # publicar versão nova.
    signup_enabled: bool = True

    @model_validator(mode="after")
    def _cookie_coerente(self) -> Self:
        if self.cookie_name.startswith("__Host-") and not self.cookie_secure:
            raise ValueError("cookie com prefixo __Host- exige API_COOKIE_SECURE=true")
        if self.env in ("staging", "production") and not self.cookie_secure:
            raise ValueError("API_COOKIE_SECURE=false só é permitido em local/test")
        return self


class DatabaseSettings(BaseSettings):
    """Só o necessário para migrar: a etapa de migração não precisa de Redis nem de cookie.

    Migrações usam o papel DONO das tabelas (API_MIGRATION_DATABASE_URL); a API usa o papel
    sysordem_app, sujeito ao RLS (ADR-0016). Sem a URL de migração, cai na URL da API.
    """

    # Variável vazia conta como ausente: "API_ME_CLIENT_ID=" no arquivo de produção desliga o
    # recurso em vez de virar um valor vazio (que quebraria a cifra ou a conexão).
    model_config = SettingsConfigDict(
        env_prefix="API_", env_file=".env", extra="ignore", env_ignore_empty=True
    )

    migration_database_url: SecretStr | None = None
    database_url: SecretStr | None = None

    def url(self) -> str:
        chosen = self.migration_database_url or self.database_url
        if chosen is None:
            raise SystemExit("defina API_MIGRATION_DATABASE_URL")
        return chosen.get_secret_value()


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]  # campos obrigatórios vêm do ambiente
