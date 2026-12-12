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
    CATALOGO_VER = "catalogo.ver"
    CATALOGO_EDITAR = "catalogo.editar"
    CUSTOS_VER = "custos.ver"
    ESTOQUE_VER = "estoque.ver"
    ESTOQUE_ENTRADA = "estoque.entrada"
    ESTOQUE_AJUSTAR = "estoque.ajustar"
    CLIENTES_VER = "clientes.ver"
    CLIENTES_EDITAR = "clientes.editar"
    CLIENTES_DOCUMENTO = "clientes.documento"
    CLIENTES_ANONIMIZAR = "clientes.anonimizar"
    FORNECEDORES_VER = "fornecedores.ver"
    FORNECEDORES_EDITAR = "fornecedores.editar"


ROLE_PERMISSIONS: dict[str, frozenset[Permission]] = {
    "dono": frozenset(Permission),
    # Anonimizar cliente (LGPD) é irreversível: só o dono (ADR-0021).
    "administrador": frozenset(Permission) - {Permission.CLIENTES_ANONIMIZAR},
    # Sem membros.ver: a lista traz e-mails (LGPD, menor exposição).
    # Catálogo só para consulta e sem custo (decisão do responsável, ADR-0018).
    # Estoque: vê e lança entrada; saída manual, ajuste e estorno não (ADR-0019).
    # Clientes: cadastra e edita no balcão, mas vê o CPF mascarado; fornecedores não (ADR-0021).
    "equipe": frozenset(
        {
            Permission.EMPRESA_VER,
            Permission.CATALOGO_VER,
            Permission.ESTOQUE_VER,
            Permission.ESTOQUE_ENTRADA,
            Permission.CLIENTES_VER,
            Permission.CLIENTES_EDITAR,
        }
    ),
}


def permissions_for(role: str) -> frozenset[Permission]:
    """Papel desconhecido não ganha nada (falha fechada)."""
    return ROLE_PERMISSIONS.get(role, frozenset())
