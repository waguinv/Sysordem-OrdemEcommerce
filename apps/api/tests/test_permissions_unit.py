"""Catálogo de permissões por papel (TEN-002, ADR-0017)."""

from typing import get_args

from sysordem_api.tenants.models import ROLES
from sysordem_api.tenants.permissions import ROLE_PERMISSIONS, Permission, Role, permissions_for


def test_todo_papel_do_banco_tem_permissoes_declaradas() -> None:
    assert set(ROLE_PERMISSIONS) == set(ROLES) == set(get_args(Role))


def test_dono_tem_todas_as_permissoes() -> None:
    assert permissions_for("dono") == frozenset(Permission)


def test_equipe_nao_ve_nem_gerencia_membros() -> None:
    equipe = permissions_for("equipe")
    assert Permission.EMPRESA_VER in equipe
    assert Permission.MEMBROS_VER not in equipe
    assert Permission.MEMBROS_GERENCIAR not in equipe
    assert Permission.EMPRESA_EDITAR not in equipe


def test_papel_desconhecido_nao_ganha_nada() -> None:
    assert permissions_for("superadmin") == frozenset()
    assert permissions_for("") == frozenset()


def test_nomes_seguem_recurso_ponto_acao() -> None:
    for p in Permission:
        recurso, _, acao = p.value.partition(".")
        assert recurso and acao and p.value == p.value.lower()


def test_equipe_so_consulta_o_catalogo_e_nao_ve_custo() -> None:
    """Decisão do responsável (ADR-0018)."""
    equipe = permissions_for("equipe")
    assert Permission.CATALOGO_VER in equipe
    assert Permission.CATALOGO_EDITAR not in equipe
    assert Permission.CUSTOS_VER not in equipe
    assert {Permission.CATALOGO_EDITAR, Permission.CUSTOS_VER} <= permissions_for("administrador")


def test_equipe_ve_estoque_e_lanca_entrada_mas_nao_ajusta() -> None:
    """Decisão do responsável (ADR-0019)."""
    equipe = permissions_for("equipe")
    assert {Permission.ESTOQUE_VER, Permission.ESTOQUE_ENTRADA} <= equipe
    assert Permission.ESTOQUE_AJUSTAR not in equipe
    assert Permission.ESTOQUE_AJUSTAR in permissions_for("administrador")


def test_equipe_cadastra_cliente_mas_nao_ve_documento_nem_fornecedor() -> None:
    """Decisão do responsável (ADR-0021)."""
    equipe = permissions_for("equipe")
    assert {Permission.CLIENTES_VER, Permission.CLIENTES_EDITAR} <= equipe
    assert Permission.CLIENTES_DOCUMENTO not in equipe
    assert Permission.CLIENTES_ANONIMIZAR not in equipe
    assert not {Permission.FORNECEDORES_VER, Permission.FORNECEDORES_EDITAR} & equipe


def test_so_o_dono_anonimiza_cliente() -> None:
    """Anonimizar é irreversível (ADR-0021)."""
    assert Permission.CLIENTES_ANONIMIZAR in permissions_for("dono")
    admin = permissions_for("administrador")
    assert Permission.CLIENTES_ANONIMIZAR not in admin
    assert Permission.CLIENTES_DOCUMENTO in admin
    assert Permission.CLIENTES_ANONIMIZAR not in admin


def test_equipe_vende_confirma_e_expede_mas_nao_cancela() -> None:
    """Decisão do responsável (ADR-0022)."""
    equipe = permissions_for("equipe")
    assert {
        Permission.PEDIDOS_VER,
        Permission.PEDIDOS_CRIAR,
        Permission.PEDIDOS_CONFIRMAR,
        Permission.PEDIDOS_EXPEDIR,
    } <= equipe
    assert (
        not {
            Permission.PEDIDOS_CANCELAR,
            Permission.PEDIDOS_DESCONTO,
            Permission.PEDIDOS_ABAIXO_CUSTO,
        }
        & equipe
    )


def test_so_o_dono_vende_abaixo_do_custo() -> None:
    admin = permissions_for("administrador")
    assert {Permission.PEDIDOS_CANCELAR, Permission.PEDIDOS_DESCONTO} <= admin
    assert Permission.PEDIDOS_ABAIXO_CUSTO not in admin
    assert Permission.PEDIDOS_ABAIXO_CUSTO in permissions_for("dono")
    assert admin == frozenset(Permission) - {
        Permission.CLIENTES_ANONIMIZAR,
        Permission.PEDIDOS_ABAIXO_CUSTO,
        Permission.PAGAMENTOS_CONFIGURAR,
    }


def test_so_o_dono_liga_a_conta_de_recebimento() -> None:
    """ADR-0023: quem recebe o dinheiro é decisão do dono; administrador só vê a situação."""
    assert Permission.PAGAMENTOS_CONFIGURAR in permissions_for("dono")
    assert Permission.PAGAMENTOS_CONFIGURAR not in permissions_for("administrador")
    assert Permission.PAGAMENTOS_VER in permissions_for("administrador")
    assert not {Permission.PAGAMENTOS_VER, Permission.PAGAMENTOS_CONFIGURAR} & permissions_for(
        "equipe"
    )


def test_dono_e_administrador_cuidam_da_marca_e_a_equipe_nao() -> None:
    """ADR-0025: todos veem a marca publicada (empresa.ver); editar e publicar, não a equipe."""
    assert Permission.MARCA_EDITAR in permissions_for("dono")
    assert Permission.MARCA_EDITAR in permissions_for("administrador")
    assert Permission.MARCA_EDITAR not in permissions_for("equipe")
    assert Permission.EMPRESA_VER in permissions_for("equipe")


def test_caixa_equipe_opera_mas_nao_confere() -> None:
    """ADR-0035: todos operam o caixa; esperado e diferença só dono e administrador
    (fechamento cego para a equipe)."""
    for role in ("dono", "administrador", "equipe"):
        assert Permission.CAIXA_OPERAR in permissions_for(role)
    assert Permission.CAIXA_CONFERIR in permissions_for("dono")
    assert Permission.CAIXA_CONFERIR in permissions_for("administrador")
    assert Permission.CAIXA_CONFERIR not in permissions_for("equipe")
