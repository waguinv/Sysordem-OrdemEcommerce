"""Gravar na trilha de auditoria, na MESMA transação da operação auditada.

Se a operação falhar e voltar atrás, o registro volta junto: não há auditoria de algo
que não aconteceu, nem operação crítica sem auditoria.

Em `changes`, só identificadores e valores de negócio (ex.: papel antes/depois).
Nunca senha, token, e-mail ou outro dado pessoal (regra 11 do CLAUDE.md).
"""

import uuid
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Literal

from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.audit.models import AuditEntry

Origin = Literal["api", "cli", "worker", "webhook", "central"]


class AuditAction(StrEnum):
    EMPRESA_CRIADA = "empresa.criada"
    EMPRESA_SUSPENSA = "empresa.suspensa"
    EMPRESA_REATIVADA = "empresa.reativada"
    ASSINATURA_ALTERADA = "assinatura.alterada"
    EMPRESA_RENOMEADA = "empresa.renomeada"
    MEMBRO_PAPEL_ALTERADO = "membro.papel_alterado"
    MEMBRO_REMOVIDO = "membro.removido"
    MEMBRO_SAIU = "membro.saiu"
    PRODUTO_CRIADO = "produto.criado"
    PRODUTO_ALTERADO = "produto.alterado"
    VARIANTES_CRIADAS = "produto.variantes_criadas"
    VARIANTE_ALTERADA = "variante.alterada"
    ESTOQUE_AJUSTADO = "estoque.ajustado"
    ESTOQUE_ESTORNADO = "estoque.estornado"
    LISTA_PRECO_CRIADA = "lista_preco.criada"
    LISTA_PRECO_ALTERADA = "lista_preco.alterada"
    PRECOS_ALTERADOS = "lista_preco.precos_alterados"
    CLIENTE_CRIADO = "cliente.criado"
    CLIENTE_ALTERADO = "cliente.alterado"
    CLIENTE_ANONIMIZADO = "cliente.anonimizado"
    FORNECEDOR_CRIADO = "fornecedor.criado"
    FORNECEDOR_ALTERADO = "fornecedor.alterado"
    PEDIDO_CRIADO = "pedido.criado"
    PEDIDO_ALTERADO = "pedido.alterado"
    PEDIDO_FECHADO = "pedido.fechado"
    PEDIDO_CONFIRMADO = "pedido.confirmado"
    PEDIDO_AVANCADO = "pedido.avancado"
    PEDIDO_CANCELADO = "pedido.cancelado"
    PEDIDOS_CONFIG_ALTERADA = "pedidos.configuracao_alterada"
    PAGAMENTO_CONTA_CONECTADA = "pagamento.conta_conectada"
    PAGAMENTO_CONTA_DESCONECTADA = "pagamento.conta_desconectada"
    PAGAMENTO_COBRANCA_CRIADA = "pagamento.cobranca_criada"
    PAGAMENTO_ATUALIZADO = "pagamento.atualizado"
    MARCA_PUBLICADA = "marca.publicada"
    MENSAGENS_CONFIG_ALTERADA = "mensagens.configuracao_alterada"
    MEMBRO_CONVIDADO = "membro.convidado"
    CONVITE_CANCELADO = "membro.convite_cancelado"
    MEMBRO_ENTROU = "membro.entrou_por_convite"
    EXPEDICAO_CONFIG_ALTERADA = "expedicao.configuracao_alterada"
    EXPEDICAO_ASSUMIDA = "expedicao.tarefa_assumida"
    EXPEDICAO_FALTA = "expedicao.falta_registrada"
    EXPEDICAO_FALTA_DECIDIDA = "expedicao.falta_decidida"
    EXPEDICAO_DEVOLVIDA = "expedicao.devolvida_a_separacao"
    EXPEDICAO_EMBALADA = "expedicao.embalada"
    EXPEDICAO_ROMANEIO_DESPACHADO = "expedicao.romaneio_despachado"
    EXPEDICAO_ROMANEIO_CANCELADO = "expedicao.romaneio_cancelado"
    EXPEDICAO_RETIRADA = "expedicao.retirada_por_codigo"
    EXPEDICAO_RETIRADA_CODIGO_ERRADO = "expedicao.codigo_de_retirada_errado"
    FINANCEIRO_CONTA_CRIADA = "financeiro.conta_criada"
    FINANCEIRO_CONTA_ALTERADA = "financeiro.conta_alterada"
    FINANCEIRO_CONTA_CANCELADA = "financeiro.conta_cancelada"
    FINANCEIRO_VENCIMENTO_ALTERADO = "financeiro.vencimento_alterado"
    FINANCEIRO_BAIXA = "financeiro.baixa"
    FINANCEIRO_ESTORNO = "financeiro.estorno"
    FRETE_CONTA_CONECTADA = "frete.conta_conectada"
    FRETE_CONTA_DESCONECTADA = "frete.conta_desconectada"
    FRETE_ORIGEM_ALTERADA = "frete.origem_alterada"
    ENTREGA_CONFIGURACAO_ALTERADA = "entrega.configuracao_alterada"
    ENTREGA_FAIXA_CRIADA = "entrega.faixa_criada"
    ENTREGA_FAIXA_ALTERADA = "entrega.faixa_alterada"
    ENTREGA_FAIXA_REMOVIDA = "entrega.faixa_removida"
    CAIXA_ABERTO = "caixa.aberto"
    CAIXA_MOVIMENTO = "caixa.movimento"
    CAIXA_FECHADO = "caixa.fechado"
    CAIXA_VENDA_CANCELADA = "caixa.venda_cancelada"
    AUTOMACOES_ALTERADAS = "automacoes.alteradas"
    SUPORTE_CHAMADO_ABERTO = "suporte.chamado_aberto"
    SUPORTE_CHAMADO_ATUALIZADO = "suporte.chamado_atualizado"
    SUPORTE_REMOTO_PEDIDO = "suporte.remoto_pedido"


@dataclass(frozen=True)
class Actor:
    """Quem fez e por onde. `user_id` vazio só para ações do sistema (worker, n8n)."""

    user_id: uuid.UUID | None
    origin: Origin
    request_id: str | None = None


def record(
    db: AsyncSession,
    *,
    tenant_id: uuid.UUID,
    actor: Actor,
    action: AuditAction,
    entity_type: str,
    entity_id: uuid.UUID | str,
    changes: dict[str, Any] | None = None,
    reason: str | None = None,
) -> None:
    """Adiciona o registro à transação aberta; quem chama faz o commit."""
    db.add(
        AuditEntry(
            tenant_id=tenant_id,
            actor_user_id=actor.user_id,
            origin=actor.origin,
            request_id=actor.request_id,
            action=action.value,
            entity_type=entity_type,
            entity_id=str(entity_id),
            reason=reason,
            changes=changes,
        )
    )
