"""Catálogo de permissões e o que cada papel pode fazer (ADR-0017).

Cada módulo acrescenta aqui as próprias permissões, no PR em que cria as rotas que as exigem.
"""

from enum import StrEnum
from typing import Literal

Role = Literal["dono", "administrador", "equipe"]


class Permission(StrEnum):
    EMPRESA_VER = "empresa.ver"
    EMPRESA_EDITAR = "empresa.editar"
    MEMBROS_VER = "membros.ver"
    MEMBROS_GERENCIAR = "membros.gerenciar"


ROLE_PERMISSIONS: dict[str, frozenset[Permission]] = {
    "dono": frozenset(Permission),
    "administrador": frozenset(Permission),
    # Sem membros.ver: a lista traz e-mails (LGPD, menor exposição).
    "equipe": frozenset({Permission.EMPRESA_VER}),
}


def permissions_for(role: str) -> frozenset[Permission]:
    """Papel desconhecido não ganha nada (falha fechada)."""
    return ROLE_PERMISSIONS.get(role, frozenset())
