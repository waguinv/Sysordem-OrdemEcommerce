"""Ambiente do Alembic. A URL vem de `sqlalchemy.url` (definida por sysordem_api.migrate)."""

from alembic import context
from sqlalchemy import engine_from_config, pool

from sysordem_api.access import models as access_models  # noqa: F401
from sysordem_api.ai import models as ai_models  # noqa: F401
from sysordem_api.audit import models as audit_models  # noqa: F401
from sysordem_api.auth import models  # noqa: F401  (registra as tabelas no metadata)
from sysordem_api.automations import models as automation_models  # noqa: F401
from sysordem_api.brand import models as brand_models  # noqa: F401
from sysordem_api.catalog import models as catalog_models  # noqa: F401
from sysordem_api.db import Base
from sysordem_api.finance import models as finance_models  # noqa: F401
from sysordem_api.fulfillment import models as fulfillment_models  # noqa: F401
from sysordem_api.messaging import models as messaging_models  # noqa: F401
from sysordem_api.orders import models as orders_models  # noqa: F401
from sysordem_api.parties import models as parties_models  # noqa: F401
from sysordem_api.payments import models as payments_models  # noqa: F401
from sysordem_api.plans import models as plans_models  # noqa: F401
from sysordem_api.pos import models as pos_models  # noqa: F401
from sysordem_api.pricing import models as pricing_models  # noqa: F401
from sysordem_api.shipping import models as shipping_models  # noqa: F401
from sysordem_api.stock import models as stock_models  # noqa: F401
from sysordem_api.support import models as support_models  # noqa: F401
from sysordem_api.tenants import models as tenant_models  # noqa: F401

config = context.config
target_metadata = Base.metadata


def run_migrations_online() -> None:
    connectable = engine_from_config(
        config.get_section(config.config_ini_section) or {},
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(connection=connection, target_metadata=target_metadata)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("modo offline não suportado; rode contra um banco")
run_migrations_online()
