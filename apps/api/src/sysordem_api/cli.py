"""Comandos administrativos.

Criar usuário (a senha é pedida no terminal, nunca por argumento — argumentos ficam no histórico):
  uv run python -m sysordem_api.cli criar-usuario --email ana@exemplo.com --nome "Ana"
Sem terminal interativo, a senha pode vir pela entrada padrão com --senha-stdin.
"""

import argparse
import asyncio
import getpass
import sys

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy.exc import IntegrityError

from sysordem_api.auth import service
from sysordem_api.config import get_settings
from sysordem_api.db import make_engine, make_sessionmaker


async def _criar_usuario(email: str, nome: str, senha: str) -> None:
    engine = make_engine(get_settings().database_url.get_secret_value())
    try:
        async with make_sessionmaker(engine)() as db:
            user = await service.create_user(db, email, nome, senha)
            sys.stdout.write(f"usuário criado: {user.id}\n")
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(prog="sysordem_api.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    cu = sub.add_parser("criar-usuario")
    cu.add_argument("--email", required=True)
    cu.add_argument("--nome", required=True)
    cu.add_argument("--senha-stdin", action="store_true")
    args = parser.parse_args()

    try:
        TypeAdapter(EmailStr).validate_python(args.email)
    except ValidationError:
        raise SystemExit("e-mail inválido") from None

    if args.senha_stdin:
        senha = sys.stdin.readline().rstrip("\n")
    else:
        senha = getpass.getpass("Senha: ")
        if senha != getpass.getpass("Repita a senha: "):
            raise SystemExit("as senhas não conferem")
    try:
        asyncio.run(_criar_usuario(args.email, args.nome, senha))
    except IntegrityError:
        raise SystemExit("já existe um usuário com esse e-mail") from None
    except ValueError as exc:  # senha curta etc.
        raise SystemExit(str(exc)) from None


if __name__ == "__main__":
    main()
