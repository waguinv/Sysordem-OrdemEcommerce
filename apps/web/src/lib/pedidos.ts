/**
 * Regras de tela dos pedidos no painel (PNL-001). Só decidem o que mostrar: o servidor confere
 * permissão, estado e prazo de novo em cada ação.
 */
import type { Esquemas } from "./api";

export type Pedido = Esquemas["OrderOut"];
export type ResumoPedido = Esquemas["OrderSummary"];
export type PaginaPedidos = Esquemas["OrderPage"];
export type Cobranca = Esquemas["PaymentOut"];
export type Situacao = Pedido["status"];
export type FormaRecebida = Esquemas["ConfirmIn"]["payment_method"];

export const SITUACOES: readonly { valor: Situacao; nome: string }[] = [
  { valor: "aguardando_pagamento", nome: "Aguardando pagamento" },
  { valor: "confirmado", nome: "Pago" },
  { valor: "em_separacao", nome: "Em separação" },
  { valor: "embalado", nome: "Embalado" },
  { valor: "despachado", nome: "Despachado" },
  { valor: "entregue", nome: "Entregue" },
  { valor: "cancelado", nome: "Cancelado" },
  { valor: "rascunho", nome: "Orçamento" },
];

const NOMES = Object.fromEntries(SITUACOES.map((s) => [s.valor, s.nome])) as Record<Situacao, string>;
export const nomeSituacao = (s: string) => NOMES[s as Situacao] ?? s;

/** Cor da etiqueta: precisa de ação (alerta), terminou bem (ok), cancelado (apagado). */
export function tomSituacao(s: string): "alerta" | "ok" | "apagado" | "normal" {
  if (s === "aguardando_pagamento" || s === "confirmado") return "alerta";
  if (s === "entregue") return "ok";
  if (s === "cancelado") return "apagado";
  return "normal";
}

export const FORMAS_RECEBIDAS: readonly { valor: FormaRecebida; nome: string }[] = [
  { valor: "pix", nome: "Pix" },
  { valor: "dinheiro", nome: "Dinheiro" },
  { valor: "cartao_debito", nome: "Cartão de débito" },
  { valor: "cartao_credito", nome: "Cartão de crédito" },
  { valor: "boleto", nome: "Boleto" },
  { valor: "outro", nome: "Outro" },
];

export interface Passo {
  para: Situacao;
  rotulo: string;
  /** Aviso depois de feito. */
  feito: string;
}

const P = {
  separar: { para: "em_separacao", rotulo: "Começar separação", feito: "Pedido em separação." },
  embalar: { para: "embalado", rotulo: "Marcar como embalado", feito: "Pedido embalado." },
  despachar: { para: "despachado", rotulo: "Marcar como despachado", feito: "Pedido despachado." },
  entregar: { para: "entregue", rotulo: "Marcar como entregue", feito: "Pedido entregue." },
  retirou: { para: "entregue", rotulo: "Cliente retirou", feito: "Pedido entregue ao cliente." },
} as const satisfies Record<string, Passo>;

/**
 * Próximos passos da entrega, só para a frente (spec de pedidos):
 * confirmado → em separação → embalado → despachado → entregue; retirada pode ir direto para entregue.
 */
export function proximosPassos(status: string, metodo: string): Passo[] {
  const retirada = metodo === "retirada";
  switch (status) {
    case "confirmado":
      return retirada ? [P.retirou, P.separar] : [P.separar];
    case "em_separacao":
      return [P.embalar];
    case "embalado":
      return [retirada ? P.retirou : P.despachar];
    case "despachado":
      return [P.entregar];
    default:
      return [];
  }
}

const CANCELAVEIS = new Set(["rascunho", "aguardando_pagamento", "confirmado", "em_separacao", "embalado"]);
export const podeSerCancelado = (status: string) => CANCELAVEIS.has(status);

/** Cancelar depois de pago devolve o estoque e pede a devolução do pagamento online. */
export const cancelarDevolveEstoque = (status: string) =>
  status === "confirmado" || status === "em_separacao" || status === "embalado";

const DEVOLVIVEIS = new Set(["aprovado", "estorno_solicitado"]);
/** Pagamento online de pedido cancelado que ainda pode ter a devolução pedida (de novo). */
export const podeDevolver = (pedido: string, pagamento: string) => pedido === "cancelado" && DEVOLVIVEIS.has(pagamento);

const COBRANCAS: Record<string, string> = {
  pendente: "Aguardando o cliente pagar",
  aprovado: "Pago",
  cancelado: "Cancelada",
  expirado: "Venceu",
  estorno_solicitado: "Devolução pedida",
  estornado: "Devolvido ao cliente",
  falhou: "Recusado",
};
export const nomeCobranca = (s: string) => COBRANCAS[s] ?? s;

/** Pedido aguardando pagamento cujo prazo já passou (o servidor cancela na próxima leitura). */
export function vencido(p: Pick<Pedido, "status" | "expires_at">, agora = Date.now()): boolean {
  return p.status === "aguardando_pagamento" && !!p.expires_at && new Date(p.expires_at).getTime() <= agora;
}

/** Linha de endereço: "Rua, 10 · Bairro · Cidade/UF · CEP 01310-100". */
export function linhaEndereco(a: NonNullable<Pedido["delivery"]["address"]>): string {
  const cep = /^\d{8}$/.test(a.zip_code) ? `${a.zip_code.slice(0, 5)}-${a.zip_code.slice(5)}` : a.zip_code;
  const rua = [a.street, a.number].filter(Boolean).join(", ") + (a.complement ? ` (${a.complement})` : "");
  return [rua, a.district, `${a.city}/${a.state}`, `CEP ${cep}`].filter(Boolean).join(" · ");
}

/** Quantidade sem zeros sobrando: "2.000" → "2", "1.500" → "1,5". */
export function quantidade(q: string): string {
  const n = Number(q);
  return Number.isFinite(n) ? n.toLocaleString("pt-BR", { maximumFractionDigits: 3 }) : q;
}
