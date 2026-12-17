/**
 * Leituras da loja pública feitas no servidor do app web (renderização da página), pela rede interna
 * até a API (ADR-0015). Só rotas sem login: nenhum cookie da pessoa é repassado.
 */

import { cache } from "react";

import { codigoValido, enderecoValido, type Loja, type PaginaProdutos, type PedidoLoja, type ProdutoLoja } from "./loja";

const API_INTERNA = process.env.API_INTERNAL_URL ?? "http://localhost:8000";

/** Corpo da resposta; null para 404 (loja ou produto que não existe). Outros erros sobem. */
async function ler<T>(caminho: string): Promise<T | null> {
  const r = await fetch(`${API_INTERNA}/api/v1/storefront/${caminho}`, { cache: "no-store", headers: { Accept: "application/json" } });
  if (r.status === 404) return null;
  if (!r.ok) throw new Error(`loja: resposta ${r.status}`);
  return (await r.json()) as T;
}

/** Os dados da loja, uma vez por página (o layout, os metadados e a página dividem a mesma leitura). */
export const buscarLoja = cache(async (slug: string): Promise<Loja | null> => {
  if (!enderecoValido(slug)) return null;
  return ler<Loja>(encodeURIComponent(slug));
});

export async function buscarProdutos(slug: string, filtros: { q?: string; categoria?: string; cursor?: string }): Promise<PaginaProdutos | null> {
  const p = new URLSearchParams({ limit: "24" });
  if (filtros.q) p.set("q", filtros.q.slice(0, 80));
  if (filtros.categoria) p.set("category_id", filtros.categoria);
  if (filtros.cursor) p.set("cursor", filtros.cursor.slice(0, 400));
  const r = await fetch(`${API_INTERNA}/api/v1/storefront/${encodeURIComponent(slug)}/products?${p}`, { cache: "no-store" });
  if (r.status === 404) return null;
  if (r.status === 422) return { items: [], next_cursor: null }; // filtro ou página inválida: lista vazia
  if (!r.ok) throw new Error(`loja: resposta ${r.status}`);
  return (await r.json()) as PaginaProdutos;
}

export const buscarProduto = cache(async (slug: string, codigo: string): Promise<ProdutoLoja | null> => {
  if (!/^\d{1,9}$/.test(codigo)) return null;
  return ler<ProdutoLoja>(`${encodeURIComponent(slug)}/products/${codigo}`);
});

/** A página do pedido pelo código secreto; nunca guardada em cache. */
export async function buscarPedido(slug: string, token: string): Promise<PedidoLoja | null> {
  if (!enderecoValido(slug) || !codigoValido(token)) return null;
  return ler<PedidoLoja>(`${encodeURIComponent(slug)}/orders/${token}`);
}
