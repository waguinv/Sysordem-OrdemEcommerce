"""Formato do dashboard de gestão (DSH-001, ADR-0042).

Definições (spec 07 "Dashboard"; nomes de gestão, não contábeis):
- **Venda:** pedido confirmado ou adiante (confirmado, em separação, embalado, despachado,
  entregue), na data de criação em horário de Brasília. Rascunho, aguardando pagamento e
  cancelado não contam.
- **Faturamento bruto:** soma dos itens antes do desconto (subtotal). Frete fica à parte.
- **Receita líquida gerencial:** faturamento bruto - descontos.
- **Custo:** custo unitário gravado no item na hora da venda x quantidade.
- **Margem estimada:** receita líquida - custo. Não é lucro contábil
  (sem impostos, taxas e despesas).
- **Ticket médio:** receita líquida / vendas.
"""

from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field

Periodo = Literal["7d", "30d", "90d", "mes", "mes_anterior", "12m"]
Valor = Annotated[str, Field(pattern=r"^-?\d{1,12}(\.\d{2})$", description="Reais, 2 casas.")]


class Comparacao(BaseModel):
    """Mesmo indicador no período anterior de mesmo tamanho."""

    anterior: Valor | None = None
    variacao_pct: float | None = Field(
        default=None, description="(atual - anterior) / anterior x 100; null sem base (anterior 0)."
    )


class Indicador(BaseModel):
    valor: Valor
    comparacao: Comparacao


class Contagem(BaseModel):
    valor: int = Field(ge=0)
    anterior: int | None = Field(default=None, ge=0)
    variacao_pct: float | None = None


class Resumo(BaseModel):
    faturamento_bruto: Indicador
    descontos: Indicador
    receita_liquida: Indicador
    frete: Indicador
    vendas: Contagem
    ticket_medio: Indicador
    cancelamentos: Contagem
    valor_cancelado: Valor
    clientes: Contagem = Field(description="Clientes diferentes com venda (com cadastro).")
    custo: Indicador | None = Field(default=None, description="null sem `custos.ver`.")
    margem_estimada: Indicador | None = Field(default=None, description="null sem `custos.ver`.")
    margem_pct: float | None = Field(default=None, description="Margem / receita líquida x 100.")
    custo_cobertura_pct: float | None = Field(
        default=None,
        description="Parte da receita com custo conhecido. Abaixo de 100, a margem é estimada "
        "só sobre essa parte (mostrar aviso).",
    )


class PontoDia(BaseModel):
    dia: date
    receita: Valor
    vendas: int = Field(ge=0)
    receita_anterior: Valor = Field(description="Mesmo dia do período anterior (comparação).")


class Fatia(BaseModel):
    chave: str = Field(description="Canal, forma de pagamento ou status (código da API).")
    receita: Valor
    vendas: int = Field(ge=0)


class ProdutoTop(BaseModel):
    nome: str
    quantidade: str = Field(description="Quantidade vendida (até 3 casas).")
    receita: Valor
    margem_pct: float | None = Field(default=None, description="null sem `custos.ver` ou custo.")


class CelulaCalor(BaseModel):
    dia_semana: int = Field(ge=0, le=6, description="0 = domingo.")
    hora: int = Field(ge=0, le=23)
    vendas: int = Field(ge=0)


class Operacao(BaseModel):
    """Situação agora, sem filtro de período."""

    aguardando_pagamento: int = Field(ge=0)
    a_separar: int = Field(ge=0, description="Confirmados sem separação concluída.")
    em_separacao: int = Field(ge=0)
    prontos_para_envio: int = Field(ge=0, description="Embalados, aguardando despacho ou retirada.")
    tempo_medio_despacho_h: float | None = Field(
        default=None, description="Horas da criação ao despacho, nos pedidos do período."
    )
    caixas_abertos: int = Field(ge=0)


class Estoque(BaseModel):
    """null sem `estoque.ver`. Saldo físico no momento."""

    variantes_ativas: int = Field(ge=0)
    zeradas: int = Field(ge=0)
    negativas: int = Field(ge=0)
    valor_em_estoque: Valor | None = Field(
        default=None, description="Saldo x custo atual; null sem `custos.ver`."
    )
    criticos: list["ItemCritico"] = Field(
        max_length=10, description="Mais vendidos no período com saldo zerado ou baixo."
    )


class ItemCritico(BaseModel):
    nome: str = Field(description="Produto e opções (ex.: Camiseta · Azul / M).")
    saldo: str
    vendidos_periodo: str
    dias_de_cobertura: float | None = Field(
        default=None, description="Saldo / venda média diária no período; null sem venda."
    )


class DashboardOut(BaseModel):
    periodo: Periodo
    inicio: date
    fim: date
    inicio_anterior: date
    fim_anterior: date
    atualizado_em: str = Field(description="Data e hora do cálculo (ISO 8601).")
    resumo: Resumo
    por_dia: list[PontoDia] = Field(description="Por dia; no período 12m, por mês (dia = 1º).")
    por_canal: list[Fatia]
    por_pagamento: list[Fatia]
    produtos_top: list[ProdutoTop] = Field(max_length=10)
    calor_semana_hora: list[CelulaCalor] = Field(description="Só células com venda.")
    operacao: Operacao
    estoque: Estoque | None = None


Estoque.model_rebuild()
