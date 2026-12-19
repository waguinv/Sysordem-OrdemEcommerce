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
    PEDIDOS_VER = "pedidos.ver"
    PEDIDOS_CRIAR = "pedidos.criar"
    PEDIDOS_CONFIRMAR = "pedidos.confirmar"
    PEDIDOS_EXPEDIR = "pedidos.expedir"
    PEDIDOS_CANCELAR = "pedidos.cancelar"
    PEDIDOS_DESCONTO = "pedidos.desconto"
    PEDIDOS_ABAIXO_CUSTO = "pedidos.abaixo_custo"
    PAGAMENTOS_VER = "pagamentos.ver"
    PAGAMENTOS_CONFIGURAR = "pagamentos.configurar"
    MARCA_EDITAR = "marca.editar"
    CAIXA_OPERAR = "caixa.operar"
    CAIXA_CONFERIR = "caixa.conferir"
    FINANCEIRO_VER = "financeiro.ver"
    FINANCEIRO_LANCAR = "financeiro.lancar"
    FINANCEIRO_ESTORNAR = "financeiro.estornar"


ROLE_PERMISSIONS: dict[str, frozenset[Permission]] = {
    "dono": frozenset(Permission),
    # Só o dono: anonimizar cliente (irreversível, ADR-0021), vender abaixo do custo (ADR-0022)
    # e ligar ou desligar a conta que recebe o dinheiro (ADR-0023).
    "administrador": frozenset(Permission)
    - {
        Permission.CLIENTES_ANONIMIZAR,
        Permission.PEDIDOS_ABAIXO_CUSTO,
        Permission.PAGAMENTOS_CONFIGURAR,
    },
    # Sem membros.ver: a lista traz e-mails (LGPD, menor exposição).
    # Catálogo só para consulta e sem custo (decisão do responsável, ADR-0018).
    # Estoque: vê e lança entrada; saída manual, ajuste e estorno não (ADR-0019).
    # Clientes: cadastra e edita no balcão, mas vê o CPF mascarado; fornecedores não (ADR-0021).
    # Pedidos: vende, confirma pagamento recebido e expede; desconto até o limite da empresa;
    # cancelar não (ADR-0022).
    # Caixa: abre, vende, lança sangria e suprimento e fecha sem ver o esperado (ADR-0035).
    # Financeiro: nada (contas da empresa ficam com quem administra, ADR-0046).
    "equipe": frozenset(
        {
            Permission.EMPRESA_VER,
            Permission.CATALOGO_VER,
            Permission.ESTOQUE_VER,
            Permission.ESTOQUE_ENTRADA,
            Permission.CLIENTES_VER,
            Permission.CLIENTES_EDITAR,
            Permission.PEDIDOS_VER,
            Permission.PEDIDOS_CRIAR,
            Permission.PEDIDOS_CONFIRMAR,
            Permission.PEDIDOS_EXPEDIR,
            Permission.CAIXA_OPERAR,
        }
    ),
}


def permissions_for(role: str) -> frozenset[Permission]:
    """Papel desconhecido não ganha nada (falha fechada)."""
    return ROLE_PERMISSIONS.get(role, frozenset())
