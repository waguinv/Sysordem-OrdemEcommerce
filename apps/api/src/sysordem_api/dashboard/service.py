"""Cálculo do dashboard de gestão (DSH-001, ADR-0042).

Consultas só de leitura, sempre filtradas pela empresa (além da RLS). Nenhum dado pessoal sai daqui.
"""

import uuid
from collections import defaultdict
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from sysordem_api.dashboard import periodos as P
from sysordem_api.dashboard.schemas import (
    CelulaCalor,
    Comparacao,
    Contagem,
    DashboardOut,
    Estoque,
    Fatia,
    Indicador,
    ItemCritico,
    Operacao,
    Periodo,
    PontoDia,
    ProdutoTop,
    Resumo,
)

# Venda: confirmado ou adiante (ADR-0042 §2).
VENDA = ("confirmado", "em_separacao", "embalado", "despachado", "entregue")
_CENTAVO = Decimal("0.01")
COBERTURA_CRITICA_DIAS = 14
_ZERO = Decimal(0)


def _r(v: Decimal | int | float | None) -> str:
    return str(Decimal(v or 0).quantize(_CENTAVO))


def _qtd(v: Decimal | None) -> str:
    return str((v or _ZERO).normalize()) if v else "0"


def _ind(atual: Decimal, anterior: Decimal) -> Indicador:
    return Indicador(
        valor=_r(atual),
        comparacao=Comparacao(
            anterior=_r(anterior), variacao_pct=P.variacao(float(atual), float(anterior))
        ),
    )


def _cont(atual: int, anterior: int) -> Contagem:
    return Contagem(valor=atual, anterior=anterior, variacao_pct=P.variacao(atual, anterior))


_ITENS = " FROM order_items i JOIN orders o ON o.tenant_id = i.tenant_id AND o.id = i.order_id"
_VENDAS_WHERE = (
    "o.tenant_id = :t AND o.created_at >= :a AND o.created_at < :b AND o.status = ANY(:venda)"
)


async def _resumo_bruto(db: AsyncSession, t: uuid.UUID, a: datetime, b: datetime) -> dict[str, Any]:
    p = {"t": t, "a": a, "b": b, "venda": list(VENDA)}
    linha = (
        await db.execute(
            text(
                "SELECT count(*), coalesce(sum(o.subtotal),0), coalesce(sum(o.discount_amount),0),"  # noqa: S608 (só trechos fixos do módulo; valores vão como parâmetros)
                " coalesce(sum(o.shipping_amount),0), count(DISTINCT o.customer_id)"
                f" FROM orders o WHERE {_VENDAS_WHERE}"
            ),
            p,
        )
    ).one()
    canc = (
        await db.execute(
            text(
                "SELECT count(*), coalesce(sum(o.total),0) FROM orders o WHERE o.tenant_id = :t"
                " AND o.created_at >= :a AND o.created_at < :b AND o.status = 'cancelado'"
            ),
            p,
        )
    ).one()
    custo = (
        await db.execute(
            text(
                "SELECT coalesce(sum(i.unit_cost * i.quantity)"
                " FILTER (WHERE i.unit_cost IS NOT NULL),0),"
                " coalesce(sum(i.total) FILTER (WHERE i.unit_cost IS NOT NULL),0),"
                " coalesce(sum(i.total),0)" + _ITENS + f" WHERE {_VENDAS_WHERE}"
            ),
            p,
        )
    ).one()
    vendas, bruto, desc, frete, clientes = linha
    return {
        "vendas": int(vendas),
        "bruto": Decimal(bruto),
        "descontos": Decimal(desc),
        "frete": Decimal(frete),
        "clientes": int(clientes),
        "cancelamentos": int(canc[0]),
        "valor_cancelado": Decimal(canc[1]),
        "custo": Decimal(custo[0]),
        "itens_com_custo": Decimal(custo[1]),
        "itens": Decimal(custo[2]),
    }


def _margem(r: dict[str, Any]) -> tuple[Decimal, Decimal, float | None]:
    """Receita líquida, margem estimada (só sobre a parte com custo) e cobertura em %."""
    liquida: Decimal = r["bruto"] - r["descontos"]
    if r["itens"] == 0:
        return liquida, _ZERO, None
    cobertura = r["itens_com_custo"] / r["itens"]
    margem = liquida * cobertura - r["custo"]
    return liquida, margem, round(float(cobertura) * 100, 1)


def montar_resumo(atual: dict[str, Any], anterior: dict[str, Any], ver_custos: bool) -> Resumo:
    liq, margem, cobertura = _margem(atual)
    liq_a, margem_a, _ = _margem(anterior)
    ticket = liq / atual["vendas"] if atual["vendas"] else _ZERO
    ticket_a = liq_a / anterior["vendas"] if anterior["vendas"] else _ZERO
    resumo = Resumo(
        faturamento_bruto=_ind(atual["bruto"], anterior["bruto"]),
        descontos=_ind(atual["descontos"], anterior["descontos"]),
        receita_liquida=_ind(liq, liq_a),
        frete=_ind(atual["frete"], anterior["frete"]),
        vendas=_cont(atual["vendas"], anterior["vendas"]),
        ticket_medio=_ind(ticket, ticket_a),
        cancelamentos=_cont(atual["cancelamentos"], anterior["cancelamentos"]),
        valor_cancelado=_r(atual["valor_cancelado"]),
        clientes=_cont(atual["clientes"], anterior["clientes"]),
    )
    if ver_custos:
        resumo.custo = _ind(atual["custo"], anterior["custo"])
        resumo.margem_estimada = _ind(margem, margem_a)
        base = liq * Decimal(cobertura or 0) / 100
        resumo.margem_pct = round(float(margem / base) * 100, 1) if base else None
        resumo.custo_cobertura_pct = cobertura
    return resumo


async def _serie(
    db: AsyncSession, t: uuid.UUID, a: datetime, b: datetime, mensal: bool
) -> dict[date, tuple[Decimal, int]]:
    unidade = "month" if mensal else "day"
    rows = await db.execute(
        text(
            f"SELECT date_trunc('{unidade}', o.created_at AT TIME ZONE 'America/Sao_Paulo')::date,"  # noqa: S608 (só trechos fixos do módulo; valores vão como parâmetros)
            " coalesce(sum(o.subtotal - coalesce(o.discount_amount,0)),0), count(*)"
            f" FROM orders o WHERE {_VENDAS_WHERE} GROUP BY 1"
        ),
        {"t": t, "a": a, "b": b, "venda": list(VENDA)},
    )
    return {d: (Decimal(v), int(n)) for d, v, n in rows}


def _passos(j: P.Janela, inicio: date, fim: date) -> list[date]:
    out = []
    d = inicio
    while d <= fim:
        out.append(d)
        d = P._somar_meses(d, 1) if j.mensal else d + timedelta(days=1)
    return out


def montar_serie(
    j: P.Janela, atual: dict[date, tuple[Decimal, int]], anterior: dict[date, tuple[Decimal, int]]
) -> list[PontoDia]:
    dias = _passos(j, j.inicio, j.fim)
    antes = _passos(j, j.inicio_anterior, j.fim_anterior)
    pontos = []
    for i, d in enumerate(dias):
        v, n = atual.get(d, (_ZERO, 0))
        va = anterior.get(antes[i], (_ZERO, 0))[0] if i < len(antes) else _ZERO
        pontos.append(PontoDia(dia=d, receita=_r(v), vendas=n, receita_anterior=_r(va)))
    return pontos


async def _fatias(
    db: AsyncSession, t: uuid.UUID, a: datetime, b: datetime, coluna: str
) -> list[Fatia]:
    if coluna not in ("channel", "payment_method"):
        raise ValueError(coluna)
    rows = await db.execute(
        text(
            f"SELECT coalesce(o.{coluna}, 'nao_informado'),"  # noqa: S608 (só trechos fixos do módulo; valores vão como parâmetros)
            " coalesce(sum(o.subtotal - coalesce(o.discount_amount,0)),0), count(*)"
            f" FROM orders o WHERE {_VENDAS_WHERE} GROUP BY 1 ORDER BY 2 DESC, 1"
        ),
        {"t": t, "a": a, "b": b, "venda": list(VENDA)},
    )
    return [Fatia(chave=k, receita=_r(v), vendas=int(n)) for k, v, n in rows]


async def _top(
    db: AsyncSession, t: uuid.UUID, a: datetime, b: datetime, ver_custos: bool
) -> list[ProdutoTop]:
    rows = await db.execute(
        text(
            "SELECT coalesce(i.product_name, 'Sem nome'), sum(i.quantity),"
            " coalesce(sum(i.total),0),"
            " sum(i.unit_cost * i.quantity) FILTER (WHERE i.unit_cost IS NOT NULL),"
            " coalesce(sum(i.total) FILTER (WHERE i.unit_cost IS NOT NULL),0)"
            + _ITENS
            + f" WHERE {_VENDAS_WHERE} GROUP BY 1 ORDER BY 3 DESC, 1 LIMIT 10"
        ),
        {"t": t, "a": a, "b": b, "venda": list(VENDA)},
    )
    out = []
    for nome, qtd, receita, custo, receita_custo in rows:
        margem = None
        if ver_custos and custo is not None and receita_custo:
            margem = round(float((receita_custo - custo) / receita_custo) * 100, 1)
        out.append(
            ProdutoTop(nome=nome, quantidade=_qtd(qtd), receita=_r(receita), margem_pct=margem)
        )
    return out


async def _calor(db: AsyncSession, t: uuid.UUID, a: datetime, b: datetime) -> list[CelulaCalor]:
    rows = await db.execute(
        text(
            "SELECT extract(dow FROM o.created_at AT TIME ZONE 'America/Sao_Paulo')::int,"  # noqa: S608 (só trechos fixos do módulo; valores vão como parâmetros)
            " extract(hour FROM o.created_at AT TIME ZONE 'America/Sao_Paulo')::int, count(*)"
            f" FROM orders o WHERE {_VENDAS_WHERE} GROUP BY 1, 2 ORDER BY 1, 2"
        ),
        {"t": t, "a": a, "b": b, "venda": list(VENDA)},
    )
    return [CelulaCalor(dia_semana=d, hora=h, vendas=int(n)) for d, h, n in rows]


async def _operacao(db: AsyncSession, t: uuid.UUID, a: datetime, b: datetime) -> Operacao:
    rows = await db.execute(
        text(
            "SELECT status, count(*) FROM orders"
            " WHERE tenant_id = :t AND status = ANY(:s) GROUP BY 1"
        ),
        {"t": t, "s": ["aguardando_pagamento", "confirmado", "em_separacao", "embalado"]},
    )
    por = defaultdict(int, {s: int(n) for s, n in rows})
    horas = await db.scalar(
        text(
            "SELECT avg(extract(epoch FROM (e.created_at - o.created_at)) / 3600)"
            " FROM order_events e JOIN orders o ON o.tenant_id = e.tenant_id AND o.id = e.order_id"
            " WHERE e.tenant_id = :t AND e.to_status = 'despachado'"
            " AND e.created_at >= :a AND e.created_at < :b"
        ),
        {"t": t, "a": a, "b": b},
    )
    caixas = await db.scalar(
        text("SELECT count(*) FROM cash_sessions WHERE tenant_id = :t AND status = 'aberto'"),
        {"t": t},
    )
    return Operacao(
        aguardando_pagamento=por["aguardando_pagamento"],
        a_separar=por["confirmado"],
        em_separacao=por["em_separacao"],
        prontos_para_envio=por["embalado"],
        tempo_medio_despacho_h=round(float(horas), 1) if horas is not None else None,
        caixas_abertos=int(caixas or 0),
    )


async def _estoque(
    db: AsyncSession, t: uuid.UUID, a: datetime, b: datetime, dias: int, ver_custos: bool
) -> Estoque:
    saldo_sql = (
        "SELECT v.id, coalesce(sum(s.on_hand),0) AS saldo, v.cost FROM product_variants v"
        " JOIN products p ON p.tenant_id = v.tenant_id AND p.id = v.product_id"
        " LEFT JOIN stock_balances s ON s.tenant_id = v.tenant_id AND s.variant_id = v.id"
        " WHERE v.tenant_id = :t AND v.status = 'ativo' AND p.status = 'ativo'"
        " GROUP BY v.id, v.cost"
    )
    tot = (
        await db.execute(
            text(
                "SELECT count(*), count(*) FILTER (WHERE saldo = 0),"  # noqa: S608 (só trechos fixos do módulo; valores vão como parâmetros)
                " count(*) FILTER (WHERE saldo < 0),"
                " coalesce(sum(greatest(saldo,0) * cost) FILTER (WHERE cost IS NOT NULL),0)"
                f" FROM ({saldo_sql}) x"
            ),
            {"t": t},
        )
    ).one()
    rows = await db.execute(
        text(
            "WITH vendidos AS ("  # noqa: S608 (só trechos fixos do módulo; valores vão como parâmetros)
            " SELECT i.variant_id, sum(i.quantity) AS qtd, max(i.product_name) AS nome,"
            " max(i.options) AS opcoes" + _ITENS + f" WHERE {_VENDAS_WHERE} GROUP BY 1),"  # noqa: S608 (só trechos fixos do módulo; valores vão como parâmetros)
            f" saldos AS ({saldo_sql})"
            " SELECT vd.nome, vd.opcoes, s.saldo, vd.qtd FROM vendidos vd"
            " JOIN saldos s ON s.id = vd.variant_id"
            " WHERE s.saldo <= 0 OR s.saldo / (vd.qtd / :dias) < :limite"
            " ORDER BY s.saldo / (vd.qtd / :dias), vd.qtd DESC LIMIT 10"
        ),
        {
            "t": t,
            "a": a,
            "b": b,
            "venda": list(VENDA),
            "dias": dias,
            "limite": COBERTURA_CRITICA_DIAS,
        },
    )
    criticos = []
    for nome, opcoes, saldo, qtd in rows:
        media = Decimal(qtd) / dias
        cobertura = round(float(max(Decimal(saldo), _ZERO) / media), 1) if media else None
        rotulo = f"{nome or 'Sem nome'} · {opcoes}" if opcoes else (nome or "Sem nome")
        criticos.append(
            ItemCritico(
                nome=rotulo,
                saldo=_qtd(saldo),
                vendidos_periodo=_qtd(qtd),
                dias_de_cobertura=cobertura,
            )
        )
    return Estoque(
        variantes_ativas=int(tot[0]),
        zeradas=int(tot[1]),
        negativas=int(tot[2]),
        valor_em_estoque=_r(tot[3]) if ver_custos else None,
        criticos=criticos,
    )


async def dashboard(
    db: AsyncSession,
    tenant_id: uuid.UUID,
    periodo: Periodo,
    *,
    ver_custos: bool,
    ver_estoque: bool,
    agora: datetime,
) -> DashboardOut:
    j = P.janela(periodo, agora.astimezone(P.FUSO).date())
    a, b = P.limite(j.inicio), P.limite(j.fim + timedelta(days=1))
    aa, bb = P.limite(j.inicio_anterior), P.limite(j.fim_anterior + timedelta(days=1))
    atual = await _resumo_bruto(db, tenant_id, a, b)
    anterior = await _resumo_bruto(db, tenant_id, aa, bb)
    return DashboardOut(
        periodo=periodo,
        inicio=j.inicio,
        fim=j.fim,
        inicio_anterior=j.inicio_anterior,
        fim_anterior=j.fim_anterior,
        atualizado_em=agora.isoformat(),
        resumo=montar_resumo(atual, anterior, ver_custos),
        por_dia=montar_serie(
            j,
            await _serie(db, tenant_id, a, b, j.mensal),
            await _serie(db, tenant_id, aa, bb, j.mensal),
        ),
        por_canal=await _fatias(db, tenant_id, a, b, "channel"),
        por_pagamento=await _fatias(db, tenant_id, a, b, "payment_method"),
        produtos_top=await _top(db, tenant_id, a, b, ver_custos),
        calor_semana_hora=await _calor(db, tenant_id, a, b),
        operacao=await _operacao(db, tenant_id, a, b),
        estoque=await _estoque(db, tenant_id, a, b, j.dias, ver_custos) if ver_estoque else None,
    )
