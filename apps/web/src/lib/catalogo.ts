/** Regras puras das telas de produtos (CAT-003). Testadas em catalogo.test.ts. */
import { moeda } from "./painel";

/**
 * Valor digitado pela pessoa → formato da API ("59.90"). Aceita "59,90", "59.9", "1.234,50", "R$ 10".
 * Vazio ou inválido → null.
 */
export function valorParaApi(texto: string): string | null {
  let t = texto.replace(/R\$|\s/g, "");
  if (!t) return null;
  if (t.includes(",")) t = t.replace(/\./g, "").replace(",", ".");
  else if (/^\d{1,3}(\.\d{3})+$/.test(t)) t = t.replace(/\./g, "");
  if (!/^\d{1,10}(\.\d{1,2})?$/.test(t)) return null;
  const [inteira, centavos = ""] = t.split(".");
  return `${String(Number(inteira))}.${centavos.padEnd(2, "0")}`;
}

/** Valor da API → texto para editar ("59.90" → "59,90"). */
export const valorParaCampo = (v: string | null | undefined) => (v ? v.replace(".", ",") : "");

/** Quantas variantes a grade gera: o produto das quantidades de valores escolhidos (sem grade: 1). */
export function combinacoes(escolhas: readonly number[]): number {
  return escolhas.filter((n) => n > 0).reduce((a, n) => a * n, 1);
}

export const LIMITE_VARIANTES = 200;
export const LIMITE_ATRIBUTOS = 3;

/** "R$ 59,90" ou "R$ 49,90 a R$ 59,90". */
export function faixaPreco(min: string, max: string): string {
  return min === max ? moeda(min) : `${moeda(min)} a ${moeda(max)}`;
}

export const UNIDADES: Record<string, string> = {
  un: "Unidade",
  par: "Par",
  cx: "Caixa",
  pct: "Pacote",
  kg: "Quilo",
  g: "Grama",
  m: "Metro",
  cm: "Centímetro",
  l: "Litro",
  ml: "Mililitro",
};
