"""Contrato do suporte padrão SysOrdem (SUP-001, ADR-0037): validação dos formatos."""

import pytest
from pydantic import ValidationError

from sysordem_api.support.schemas import SupportTicketCreate


def test_chamado_minimo_vale_com_o_relato() -> None:
    t = SupportTicketCreate(happened="  O pedido não salva  ")
    assert t.happened == "O pedido não salva"
    assert t.urgency == "normal"
    assert t.screen_code is None


def test_relato_e_obrigatorio_e_tem_tamanho_minimo() -> None:
    with pytest.raises(ValidationError):
        SupportTicketCreate()  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        SupportTicketCreate(happened="   ok  ")


@pytest.mark.parametrize("code", ["ECO-PED-01", "PED-01", "ECO-SUP-03"])
def test_codigo_de_tela_valido(code: str) -> None:
    assert SupportTicketCreate(happened="Deu erro ao salvar", screen_code=code).screen_code == code


@pytest.mark.parametrize("code", ["ped-01", "PED", "ECO PED 01", "ECO-PED-01<script>", "A" * 30])
def test_codigo_de_tela_invalido(code: str) -> None:
    with pytest.raises(ValidationError):
        SupportTicketCreate(happened="Deu erro ao salvar", screen_code=code)


def test_rota_modelo_nao_aceita_consulta_nem_endereco_completo() -> None:
    SupportTicketCreate(happened="Deu erro ao salvar", screen_path="/painel/pedidos/[id]")
    for path in ("https://x.com/painel", "/painel?cpf=1", "painel/pedidos"):
        with pytest.raises(ValidationError):
            SupportTicketCreate(happened="Deu erro ao salvar", screen_path=path)


def test_urgencia_so_normal_ou_urgente() -> None:
    assert SupportTicketCreate(happened="Parou tudo aqui", urgency="urgente").urgency == "urgente"
    with pytest.raises(ValidationError):
        SupportTicketCreate(happened="Parou tudo aqui", urgency="altissima")  # type: ignore[arg-type]
