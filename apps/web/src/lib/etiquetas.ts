/**
 * Etiquetas para imprimir (FUL-003): de volume (pedido nº e volume, lida no romaneio) e de produto
 * (código interno, lido na separação e na conferência). Só monta o que vai no papel.
 */
import { textoCodificavel } from "./code128";

export type FormatoVolume = "termica" | "a4";
export type FormatoProduto = "termica" | "a4";

/** Tamanho da página na impressão (`@page`) e da etiqueta na tela, em milímetros. */
export const FORMATOS_VOLUME: Record<FormatoVolume, { nome: string; pagina: string; largura: number; altura: number }> = {
  termica: { nome: "Impressora de etiqueta (100 × 70 mm, uma por etiqueta)", pagina: "100mm 70mm", largura: 100, altura: 70 },
  a4: { nome: "Folha A4 (várias por folha)", pagina: "A4", largura: 95, altura: 65 },
};

export const FORMATOS_PRODUTO: Record<FormatoProduto, { nome: string; pagina: string; largura: number; altura: number }> = {
  termica: { nome: "Impressora de etiqueta (40 × 25 mm, uma por etiqueta)", pagina: "40mm 25mm", largura: 40, altura: 25 },
  a4: { nome: "Folha A4 (várias por folha)", pagina: "A4", largura: 47, altura: 28 },
};

/** Regra de página da impressão: etiqueta térmica sem margem, A4 com margem para a impressora comum. */
export const regraPagina = (pagina: string) => `@page { size: ${pagina}; margin: ${pagina === "A4" ? "8mm" : "0"}; }`;

/** Quantas etiquetas de uma variante: inteiro de 0 a 500 (campo vazio vale 0). */
export function quantidadeEtiquetas(texto: string): number | null {
  const t = texto.trim();
  if (!t) return 0;
  if (!/^\d{1,3}$/.test(t)) return null;
  const n = Number(t);
  return n <= 500 ? n : null;
}

/** Repete cada item pela quantidade pedida, na ordem da lista (para a folha sair na ordem da prateleira). */
export function repetir<T>(itens: readonly { item: T; quantidade: number }[]): T[] {
  return itens.flatMap(({ item, quantidade }) => Array.from({ length: quantidade }, () => item));
}

/** Código que vai no código de barras da etiqueta de produto: o interno, que a expedição sempre lê. */
export function codigoDaEtiqueta(v: { internal_code: string }): string | null {
  return textoCodificavel(v.internal_code) ? v.internal_code : null;
}

/** Linha de endereço curta para a etiqueta do volume: "Rua X, 10 · Bairro · Cidade/UF · CEP 01310-100". */
export function linhasEndereco(a: {
  street: string; number: string | null; complement: string | null; district: string | null; city: string; state: string; zip_code: string;
}): string[] {
  const cep = /^\d{8}$/.test(a.zip_code) ? `${a.zip_code.slice(0, 5)}-${a.zip_code.slice(5)}` : a.zip_code;
  const rua = [a.street, a.number].filter(Boolean).join(", ") + (a.complement ? ` - ${a.complement}` : "");
  return [rua, [a.district, `${a.city}/${a.state}`].filter(Boolean).join(" · "), `CEP ${cep}`];
}
