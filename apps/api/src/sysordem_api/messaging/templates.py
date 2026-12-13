"""Textos das mensagens por WhatsApp. Puros: recebem o pedido já calculado pelo servidor."""

from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sysordem_api.orders.schemas import OrderItemOut, OrderOut

MAX_ITEMS = 15
FUSO = ZoneInfo("America/Sao_Paulo")


def brl(v: Decimal) -> str:
    """R$ 1.234,56."""
    s = f"{v:,.2f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"R$ {s}"


def quantity(q: Decimal) -> str:
    """2, 1,5, 0,25: sem zeros sobrando, vírgula decimal."""
    s = format(q.normalize(), "f")
    return s.replace(".", ",")


def _item(i: OrderItemOut) -> str:
    nome = f"{i.product_name} ({i.options})" if i.options else i.product_name
    q = quantity(i.quantity)
    qtd = f"{q}x" if i.unit == "un" else f"{q} {i.unit}"
    return f"• {qtd} {nome}: {brl(i.total)}"


def _prazo(expires_at: datetime) -> str:
    local = expires_at.astimezone(FUSO)
    return local.strftime("%d/%m às %H:%M")


def _situacao(o: OrderOut) -> str:
    match o.status:
        case "rascunho":
            return "Este é um orçamento: os preços podem mudar até o pedido ser fechado."
        case "aguardando_pagamento":
            if o.expires_at is not None:
                return f"Aguardando pagamento até {_prazo(o.expires_at)}."
            return "Aguardando pagamento."
        case "confirmado":
            return "Pagamento confirmado! Já vamos separar seu pedido."
        case "em_separacao":
            return "Estamos separando seu pedido."
        case "embalado":
            if o.delivery.method == "retirada":
                return "Seu pedido está pronto para retirada."
            return "Seu pedido está embalado e sai em breve."
        case "despachado":
            return "Seu pedido saiu para entrega."
        case "entregue":
            return "Pedido entregue. Obrigado pela compra!"
        case _:
            return "Este pedido foi cancelado."


def first_name(name: str) -> str:
    return name.split()[0] if name.split() else name


def order_message(o: OrderOut, store_name: str) -> str:
    """Mensagem da loja para o cliente sobre o pedido."""
    nome = first_name(o.customer.name) if o.customer else ""
    linhas = [f"Olá, {nome}! Aqui é da {store_name}." if nome else f"Olá! Aqui é da {store_name}."]
    titulo = "Orçamento" if o.status == "rascunho" else "Pedido"
    linhas += ["", f"{titulo} nº {o.number}"]
    linhas += [_item(i) for i in o.items[:MAX_ITEMS]]
    resto = len(o.items) - MAX_ITEMS
    if resto > 0:
        linhas.append(f"• e mais {resto} {'item' if resto == 1 else 'itens'}")
    linhas.append("")
    if o.discount is not None and o.discount.amount > 0:
        linhas.append(f"Desconto: -{brl(o.discount.amount)}")
    if o.shipping_amount > 0:
        linhas.append(f"Frete: {brl(o.shipping_amount)}")
    linhas.append(f"Total: {brl(o.total)}")
    linhas += ["", _situacao(o)]
    return "\n".join(linhas)
