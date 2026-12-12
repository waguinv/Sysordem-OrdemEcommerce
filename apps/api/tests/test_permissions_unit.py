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
    assert admin == frozenset(Permission) - {Permission.CLIENTES_ANONIMIZAR}
