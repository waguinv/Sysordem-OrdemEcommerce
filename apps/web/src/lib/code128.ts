/**
 * Código de barras Code 128 (FUL-003) para as etiquetas de volume e de produto, desenhado em SVG
 * sem biblioteca. Usa o conjunto B (letras, números e símbolos do teclado) e troca para o C
 * (pares de dígitos) quando a sequência de números é longa, o que deixa a etiqueta mais curta.
 */

/** Larguras de barra e espaço de cada símbolo (0 a 105) e o de parada (106), em módulos. */
const PADROES = [
  "212222", "222122", "222221", "121223", "121322", "131222", "122213", "122312", "132212", "221213",
  "221312", "231212", "112232", "122132", "122231", "113222", "123122", "123221", "223211", "221132",
  "221231", "213212", "223112", "312131", "311222", "321122", "321221", "312212", "322112", "322211",
  "212123", "212321", "232121", "111323", "131123", "131321", "112313", "132113", "132311", "211313",
  "231113", "231311", "112133", "112331", "132131", "113123", "113321", "133121", "313121", "211331",
  "231131", "213113", "213311", "213131", "311123", "311321", "331121", "312113", "312311", "332111",
  "314111", "221411", "431111", "111224", "111422", "121124", "121421", "141122", "141221", "112214",
  "112412", "122114", "122411", "142112", "142211", "241211", "221114", "413111", "241112", "134111",
  "111242", "121142", "121241", "114212", "124112", "124211", "411212", "421112", "421211", "212141",
  "214121", "412121", "111143", "111341", "131141", "114113", "114311", "411113", "411311", "113141",
  "114131", "311141", "411131", "211412", "211214", "211232", "2331112",
] as const;

const INICIO_B = 104;
const INICIO_C = 105;
const TROCA_PARA_B = 100;
const TROCA_PARA_C = 99;
const PARADA = 106;

/** Só os caracteres do conjunto B: ASCII imprimível (espaço a "~"). */
export const textoCodificavel = (texto: string) => texto.length > 0 && texto.length <= 48 && /^[\x20-\x7e]+$/.test(texto);

/** Quantos dígitos seguidos a partir da posição. */
function digitosDesde(texto: string, i: number): number {
  let n = 0;
  while (i + n < texto.length && texto.charCodeAt(i + n) >= 48 && texto.charCodeAt(i + n) <= 57) n++;
  return n;
}

/**
 * Símbolos do código, do início ao dígito verificador (sem a parada). O conjunto C só compensa com
 * 4 ou mais dígitos seguidos (6 no meio do texto); com quantidade ímpar, o primeiro dígito vai no B.
 */
export function simbolos(texto: string): number[] {
  if (!textoCodificavel(texto)) throw new Error("Texto fora do Code 128 B");
  const out: number[] = [];
  let conjunto: "B" | "C" | null = null;
  let i = 0;
  while (i < texto.length) {
    const d = digitosDesde(texto, i);
    const inicio = i === 0;
    const fim = i + d === texto.length;
    const compensaC = d >= (inicio || fim ? 4 : 6);
    if (compensaC && d % 2 === 1 && conjunto !== "C") {
      // Número ímpar: o primeiro dígito vai no B e o resto em pares no C.
      if (conjunto === null) out.push(INICIO_B);
      conjunto = "B";
      out.push(texto.charCodeAt(i) - 32);
      i++;
      continue;
    }
    if (compensaC && d >= 2) {
      if (conjunto === null) out.push(INICIO_C);
      else if (conjunto !== "C") out.push(TROCA_PARA_C);
      conjunto = "C";
      for (let k = 0; k + 1 < d; k += 2) out.push(Number(texto.slice(i + k, i + k + 2)));
      i += d - (d % 2);
      continue;
    }
    if (conjunto === null) out.push(INICIO_B);
    else if (conjunto === "C") out.push(TROCA_PARA_B);
    conjunto = "B";
    out.push(texto.charCodeAt(i) - 32);
    i++;
  }
  const soma = out.reduce((s, v, n) => s + v * Math.max(1, n), 0);
  out.push(soma % 103);
  return out;
}

/** Larguras alternadas (barra, espaço, barra...) do código inteiro, com a parada. */
export function larguras(texto: string): number[] {
  return [...simbolos(texto), PARADA].flatMap((s) => [...PADROES[s]!].map(Number));
}

/** Barras como retângulos (x e largura em módulos) e a largura total, já com a margem de 10 módulos. */
export function barras(texto: string): { x: number; largura: number }[] & { total: number } {
  const MARGEM = 10;
  const lista: { x: number; largura: number }[] = [];
  let x = MARGEM;
  larguras(texto).forEach((w, n) => {
    if (n % 2 === 0) lista.push({ x, largura: w });
    x += w;
  });
  return Object.assign(lista, { total: x + MARGEM });
}

/** Tabela exposta só para os testes conferirem (11 módulos por símbolo, 13 na parada). */
export const PADROES_CODE128: readonly string[] = PADROES;
