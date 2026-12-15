"""Comandos administrativos.

Criar usuário (a senha é pedida no terminal, nunca por argumento — argumentos ficam no histórico):
  uv run python -m sysordem_api.cli criar-usuario --email ana@exemplo.com --nome "Ana"
Sem terminal interativo, a senha pode vir pela entrada padrão com --senha-stdin.

Desligar a verificação em duas etapas de quem perdeu o celular e os códigos (ADR-0039 §9), só
depois de o suporte SysOrdem confirmar a identidade. Encerra as sessões da pessoa:
  uv run python -m sysordem_api.cli desligar-mfa --email ana@exemplo.com
"""

import argparse
import asyncio
import getpass
import sys

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy.exc import IntegrityError

from sysordem_api.auth import mfa, service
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


async def _desligar_mfa(email: str) -> bool:
    engine = make_engine(get_settings().database_url.get_secret_value())
    try:
        async with make_sessionmaker(engine)() as db:
            return await mfa.disable_by_support(db, email)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(prog="sysordem_api.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    cu = sub.add_parser("criar-usuario")
    cu.add_argument("--email", required=True)
    cu.add_argument("--nome", required=True)
    cu.add_argument("--senha-stdin", action="store_true")
    dm = sub.add_parser("desligar-mfa")
    dm.add_argument("--email", required=True)
    args = parser.parse_args()

    if args.cmd == "desligar-mfa":
        if asyncio.run(_desligar_mfa(args.email)):
            sys.stdout.write("verificação em duas etapas desligada; sessões encerradas\n")
            return
        raise SystemExit("usuário não encontrado ou sem verificação em duas etapas")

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
