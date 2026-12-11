"""Migrações do banco (Alembic), sem alembic.ini.

Uso (em apps/api):
  uv run python -m sysordem_api.migrate upgrade            # aplica tudo
  uv run python -m sysordem_api.migrate revision -m "..."  # nova migração (só faixa A)
"""

import argparse

from alembic import command
from alembic.config import Config

from sysordem_api.config import DatabaseSettings
from sysordem_api.db import sqlalchemy_url


def alembic_config(database_url: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", "sysordem_api:migrations")
    # "%" precisa ser escapado no ConfigParser do Alembic.
    cfg.set_main_option("sqlalchemy.url", sqlalchemy_url(database_url).replace("%", "%%"))
    return cfg


def upgrade(database_url: str, revision: str = "head") -> None:
    command.upgrade(alembic_config(database_url), revision)


def main() -> None:
    parser = argparse.ArgumentParser(prog="sysordem_api.migrate")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("upgrade")
    rev = sub.add_parser("revision")
    rev.add_argument("-m", "--message", required=True)
    args = parser.parse_args()

    url = DatabaseSettings().database_url.get_secret_value()  # type: ignore[call-arg]
    if args.cmd == "upgrade":
        upgrade(url)
    else:
        command.revision(alembic_config(url), message=args.message)


if __name__ == "__main__":
    main()
