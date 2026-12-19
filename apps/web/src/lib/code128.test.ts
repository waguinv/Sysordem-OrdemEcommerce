import { describe, expect, it } from "vitest";

import { barras, larguras, PADROES_CODE128, simbolos, textoCodificavel } from "./code128";

/** Lê as larguras de volta para texto, sem usar o codificador: confere início, verificador e parada. */
function decodificar(w: number[]): string {
  const tabela = new Map(PADROES_CODE128.map((p, i) => [p, i]));
  const valores: number[] = [];
  for (let i = 0; i < w.length - 7; i += 6) valores.push(tabela.get(w.slice(i, i + 6).join(""))!);
  expect(w.slice(-7).join("")).toBe("2331112");
  const verificador = valores.pop()!;
  expect(valores.reduce((s, v, n) => s + v * (n === 0 ? 1 : n), 0) % 103).toBe(verificador);
  let conjunto = valores[0] === 105 ? "C" : valores[0] === 104 ? "B" : "?";
  let texto = "";
  for (const v of valores.slice(1)) {
    if (v === 99) conjunto = "C";
    else if (v === 100) conjunto = "B";
    else texto += conjunto === "C" ? String(v).padStart(2, "0") : String.fromCharCode(v + 32);
  }
  return texto;
}

describe("Code 128", () => {
  it("cada símbolo tem 11 módulos e a parada 13, sem repetição", () => {
    const soma = (p: string) => [...p].reduce((s, c) => s + Number(c), 0);
    expect(PADROES_CODE128).toHaveLength(107);
    PADROES_CODE128.slice(0, 106).forEach((p) => expect(soma(p)).toBe(11));
    expect(soma(PADROES_CODE128[106]!)).toBe(13);
    expect(new Set(PADROES_CODE128).size).toBe(107);
  });

  it.each(["1042-2", "P0001", "VES-M-AZUL", "7891234567895", "A1234567B", "12345", "x", "Camisa 100% algodão".normalize("NFD").replace(/[^\x20-\x7e]/g, "")])(
    "lê de volta %s",
    (texto) => expect(decodificar(larguras(texto))).toBe(texto),
  );

  it("usa pares de dígitos (conjunto C) quando a sequência é longa", () => {
    expect(simbolos("7891234567895")[0]).toBe(104); // 13 dígitos: o primeiro no B, o resto em pares
    expect(simbolos("78912345678950")[0]).toBe(105);
    expect(simbolos("78912345678950")).toHaveLength(1 + 7 + 1);
    expect(simbolos("A1042B").slice(0, 3)).toEqual([104, 33, 17]); // 4 dígitos no meio ficam no B
  });

  // Barras geradas pela biblioteca python-barcode 0.15.1 para o mesmo texto (conferência independente).
  it.each([
    ["PJJ123C", "2112143131211121331121331232212232112211321313213113212331112"],
    ["1042-2", "2112322213121121331141311221322232113121312331112"],
    ["P0001", "2112143131211131412122222221221131232331112"],
    ["HELLO", "2112142311131321131321311321311331212311132331112"],
  ])("igual à referência: %s", (texto, ref) => expect(larguras(texto).join("")).toBe(ref));

  it("recusa texto fora do teclado e vazio", () => {
    expect(textoCodificavel("ação")).toBe(false);
    expect(textoCodificavel("")).toBe(false);
    expect(() => larguras("ç")).toThrow();
  });

  it("barras com margem dos dois lados", () => {
    const b = barras("1042-2");
    expect(b[0]!.x).toBe(10);
    expect(b.total).toBe(10 + larguras("1042-2").reduce((s, w) => s + w, 0) + 10);
  });
});
