/**
 * Loja pública (WEB-001, ADR-0044): funções puras da vitrine, do produto e da sacola.
 * Testadas em loja.test.ts. A sacola fica no aparelho e o servidor confere preço e estoque.
 */

import type { CSSProperties } from "react";

import type { Esquemas } from "./api";

export type Loja = Esquemas["StoreOut"];
export type TokensLoja = Esquemas["BrandTokens"];
export type CartaoProduto = Esquemas["StoreProductCard"];
export type PaginaProdutos = Esquemas["StoreProductPage"];
export type ProdutoLoja = Esquemas["StoreProduct"];
export type VarianteLoja = Esquemas["StoreVariant"];
export type Conferencia = Esquemas["CartQuoteOut"];
export type LinhaConferida = Esquemas["CartLineOut"];
export type EntregaLoja = Esquemas["StoreDeliveryOut"];
export type OpcaoEntrega = Esquemas["StoreDeliveryOption"];
export type PedidoLoja = Esquemas["StoreOrderOut"];
export type PedidoCriado = Esquemas["StoreOrderCreated"];
export type PixLoja = Esquemas["StorePixOut"];
export type SituacaoPedido = PedidoLoja["status"];

export const MAX_ITENS = 50;
export const MAX_QUANTIDADE = 99;

const SLUG_RE = /^[a-z0-9][a-z0-9-]{1,38}[a-z0-9]$/;
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** O endereço tem o formato de uma loja? (evita chamar a API com qualquer coisa) */
export const enderecoValido = (slug: string) => SLUG_RE.test(slug) && !slug.includes("--");

const MOEDA = new Intl.NumberFormat("pt-BR", { style: "currency", currency: "BRL" });
export const reais = (v: string | number) => MOEDA.format(Number(v));

/** "R$ 59,90" ou "R$ 39,90 a R$ 59,90". */
export function faixaDePreco(de: string, ate: string): string {
  return Number(de) === Number(ate) ? reais(de) : `${reais(de)} a ${reais(ate)}`;
}

/** Primeira letra do nome, para o espaço da foto enquanto o catálogo não guarda fotos. */
export const inicial = (nome: string) => (nome.trim().charAt(0) || "?").toLocaleUpperCase("pt-BR");

const PILHA_FONTE: Record<string, string> = {
  inter: "Inter, system-ui, sans-serif",
  roboto: "Roboto, system-ui, sans-serif",
  nunito: "Nunito, system-ui, sans-serif",
  montserrat: "Montserrat, system-ui, sans-serif",
  lora: "Lora, Georgia, serif",
};

/** Tokens da marca publicada → variáveis CSS da loja (as cores já vêm corrigidas pelo servidor). */
export function estiloDaMarca(t: TokensLoja): CSSProperties {
  return {
    "--m-fundo": t.background,
    "--m-superficie": t.surface,
    "--m-texto": t.text,
    "--m-texto-2": t.text_muted,
    "--m-principal": t.primary,
    "--m-principal-hover": t.primary_hover,
    "--m-sobre-principal": t.on_primary,
    "--m-suave": t.primary_soft,
    "--m-apoio": t.secondary,
    "--m-sobre-apoio": t.on_secondary,
    "--m-link": t.link,
    "--m-foco": t.focus,
    "--m-sucesso": t.success,
    "--m-alerta": t.warning,
    "--m-erro": t.error,
    "--m-esgotado": t.sold_out,
    "--m-raio": `${t.radius_px}px`,
    "--m-fonte": PILHA_FONTE[t.font_family] ?? "system-ui, sans-serif",
  } as CSSProperties;
}

// ---------- escolha da variante ----------

export type Escolha = Record<string, string>; // attribute_id -> value_id

function casa(v: VarianteLoja, escolha: Escolha): boolean {
  return Object.entries(escolha).every(([attr, valor]) => v.options.some((o) => o.attribute_id === attr && o.value_id === valor));
}

/** A variante da escolha completa (um valor por atributo), ou null. */
export function varianteDa(p: ProdutoLoja, escolha: Escolha): VarianteLoja | null {
  if (p.options.length === 0) return p.variants[0] ?? null;
  if (p.options.some((g) => !escolha[g.attribute_id])) return null;
  return p.variants.find((v) => casa(v, escolha)) ?? null;
}

/**
 * Situação de um valor, dado o que já foi escolhido nos outros atributos:
 * "disponivel", "esgotado" (existe, sem estoque) ou "inexistente" (essa combinação não existe).
 */
export function situacaoDoValor(p: ProdutoLoja, escolha: Escolha, atributo: string, valor: string): "disponivel" | "esgotado" | "inexistente" {
  const outros = Object.fromEntries(Object.entries(escolha).filter(([a]) => a !== atributo));
  const candidatas = p.variants.filter((v) => casa(v, { ...outros, [atributo]: valor }));
  if (candidatas.length === 0) return "inexistente";
  return candidatas.some((v) => v.available) ? "disponivel" : "esgotado";
}

/** Escolha inicial: com um valor só num atributo, ele já vem marcado. */
export function escolhaInicial(p: ProdutoLoja): Escolha {
  return Object.fromEntries(p.options.filter((g) => g.values.length === 1).map((g) => [g.attribute_id, g.values[0]!.value_id]));
}

// ---------- sacola no aparelho ----------

export interface ItemSacola {
  variant_id: string;
  quantity: number;
}

export const chaveSacola = (slug: string) => `ordem-sacola:${slug}`;

/** Lê o que está guardado, descartando o que não tem o formato certo (o aparelho não é confiável). */
export function lerSacola(bruto: string | null): ItemSacola[] {
  if (!bruto) return [];
  let dados: unknown;
  try {
    dados = JSON.parse(bruto);
  } catch {
    return [];
  }
  if (!Array.isArray(dados)) return [];
  const vistos = new Set<string>();
  const itens: ItemSacola[] = [];
  for (const d of dados) {
    if (typeof d !== "object" || d === null) continue;
    const { variant_id, quantity } = d as Record<string, unknown>;
    if (typeof variant_id !== "string" || !UUID_RE.test(variant_id) || vistos.has(variant_id)) continue;
    if (typeof quantity !== "number" || !Number.isInteger(quantity) || quantity < 1) continue;
    vistos.add(variant_id);
    itens.push({ variant_id, quantity: Math.min(quantity, MAX_QUANTIDADE) });
    if (itens.length === MAX_ITENS) break;
  }
  return itens;
}

/** Soma à sacola; a mesma variante só aumenta a quantidade (até 99). null = sacola cheia. */
export function adicionar(sacola: ItemSacola[], variante: string, quantidade: number): ItemSacola[] | null {
  const existe = sacola.find((i) => i.variant_id === variante);
  if (existe) {
    return sacola.map((i) => (i.variant_id === variante ? { ...i, quantity: Math.min(i.quantity + quantidade, MAX_QUANTIDADE) } : i));
  }
  if (sacola.length >= MAX_ITENS) return null;
  return [...sacola, { variant_id: variante, quantity: Math.min(Math.max(quantidade, 1), MAX_QUANTIDADE) }];
}

export function alterarQuantidade(sacola: ItemSacola[], variante: string, quantidade: number): ItemSacola[] {
  if (quantidade < 1) return sacola.filter((i) => i.variant_id !== variante);
  return sacola.map((i) => (i.variant_id === variante ? { ...i, quantity: Math.min(quantidade, MAX_QUANTIDADE) } : i));
}

/** Depois da conferência: tira o indisponível e corrige o que foi ajustado ao estoque. */
export function aplicarConferencia(sacola: ItemSacola[], c: Conferencia): ItemSacola[] {
  const porId = new Map(c.items.map((l) => [l.variant_id, l]));
  return sacola.flatMap((i) => {
    const l = porId.get(i.variant_id);
    if (!l || l.status === "indisponivel" || l.quantity < 1) return [];
    return [{ variant_id: i.variant_id, quantity: l.quantity }];
  });
}

export const pecas = (sacola: ItemSacola[]) => sacola.reduce((s, i) => s + i.quantity, 0);

/** Texto de cada linha conferida que mudou, para avisar a pessoa. */
export function avisoDaLinha(l: LinhaConferida): string | null {
  if (l.status === "ajustado") return `Só temos ${l.max_quantity} em estoque; ajustamos a quantidade.`;
  if (l.status === "indisponivel") return "Este item não está mais disponível e saiu da sacola.";
  return null;
}

// ---------- finalização e página do pedido (WEB-002, ADR-0045) ----------

/** "Pronto em 1 dia útil", "Chega em 2 a 5 dias úteis", "Pronto hoje". */
export function prazoDaOpcao(o: Pick<OpcaoEntrega, "kind" | "days_min" | "days_max">): string | null {
  const { days_min: de, days_max: ate } = o;
  if (de === null && ate === null) return null;
  const verbo = o.kind === "retirada" ? "Pronto" : "Chega";
  const a = de ?? ate ?? 0;
  const b = ate ?? de ?? 0;
  if (b === 0) return o.kind === "retirada" ? "Pronto hoje" : "Chega hoje";
  const dias = a === b ? `${b}` : `${a} a ${b}`;
  return `${verbo} em ${dias} ${b === 1 ? "dia útil" : "dias úteis"}`;
}

const SITUACOES: Record<SituacaoPedido, string> = {
  rascunho: "Em montagem",
  aguardando_pagamento: "Aguardando pagamento",
  confirmado: "Pagamento confirmado",
  em_separacao: "Em separação",
  embalado: "Embalado",
  despachado: "A caminho",
  entregue: "Entregue",
  cancelado: "Cancelado",
};

export const situacaoDoPedido = (s: SituacaoPedido) => SITUACOES[s] ?? s;

/** "01310-100" a partir de 8 dígitos (ou o texto como veio). */
export function formatarCep(cep: string): string {
  const d = cep.replace(/\D/g, "");
  return d.length === 8 ? `${d.slice(0, 5)}-${d.slice(5)}` : cep;
}

/** "(11) 98765-4321" a partir de 10 ou 11 dígitos. */
export function formatarFone(fone: string): string {
  const d = fone.replace(/\D/g, "");
  if (d.length === 11) return `(${d.slice(0, 2)}) ${d.slice(2, 7)}-${d.slice(7)}`;
  if (d.length === 10) return `(${d.slice(0, 2)}) ${d.slice(2, 6)}-${d.slice(6)}`;
  return fone;
}

/** Link do WhatsApp da loja com a mensagem pronta (número brasileiro, só dígitos com DDD). */
export function linkWhatsApp(numero: string, texto: string): string {
  const d = numero.replace(/\D/g, "");
  const completo = d.length <= 11 ? `55${d}` : d;
  return `https://wa.me/${completo}?text=${encodeURIComponent(texto)}`;
}

export const mensagemDoPedido = (loja: string, numero: number) =>
  `Olá, ${loja}! Fiz o pedido nº ${numero} na loja virtual e quero combinar o pagamento.`;

/** Últimos pedidos feitos neste aparelho (o código é o acesso à página do pedido). */
export interface PedidoGuardado {
  token: string;
  number: number;
}

export const chavePedidos = (slug: string) => `ordem-pedidos:${slug}`;
const TOKEN_RE = /^[A-Za-z0-9_-]{43}$/;
export const codigoValido = (token: string) => TOKEN_RE.test(token);

export function lerPedidos(bruto: string | null): PedidoGuardado[] {
  if (!bruto) return [];
  try {
    const lista: unknown = JSON.parse(bruto);
    if (!Array.isArray(lista)) return [];
    return lista
      .filter((p): p is PedidoGuardado => typeof p?.token === "string" && codigoValido(p.token) && Number.isInteger(p?.number) && p.number > 0)
      .slice(0, 5);
  } catch {
    return [];
  }
}

/** Põe o pedido no topo da lista (sem repetir número) e guarda no máximo 5. */
export function lembrarPedido(lista: PedidoGuardado[], novo: PedidoGuardado): PedidoGuardado[] {
  return [novo, ...lista.filter((p) => p.number !== novo.number)].slice(0, 5);
}
