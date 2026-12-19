import { describe, expect, it } from "vitest";

import { codigoDaEtiqueta, linhasEndereco, quantidadeEtiquetas, regraPagina, repetir } from "./etiquetas";

describe("etiquetas", () => {
  it("quantidade de 0 a 500; vazio vale 0", () => {
    expect(quantidadeEtiquetas("")).toBe(0);
    expect(quantidadeEtiquetas(" 12 ")).toBe(12);
    expect(quantidadeEtiquetas("501")).toBeNull();
    expect(quantidadeEtiquetas("1,5")).toBeNull();
    expect(quantidadeEtiquetas("-1")).toBeNull();
  });

  it("repete na ordem da lista", () => {
    expect(repetir([{ item: "P", quantidade: 2 }, { item: "M", quantidade: 0 }, { item: "G", quantidade: 1 }])).toEqual(["P", "P", "G"]);
  });

  it("código interno vai no código de barras só se couber no Code 128", () => {
    expect(codigoDaEtiqueta({ internal_code: "P0001-02" })).toBe("P0001-02");
    expect(codigoDaEtiqueta({ internal_code: "ção" })).toBeNull();
  });

  it("página térmica sem margem, A4 com margem", () => {
    expect(regraPagina("100mm 70mm")).toBe("@page { size: 100mm 70mm; margin: 0; }");
    expect(regraPagina("A4")).toContain("margin: 8mm");
  });

  it("endereço em três linhas com CEP formatado", () => {
    expect(
      linhasEndereco({ street: "Rua A", number: "10", complement: "ap 2", district: "Centro", city: "Lins", state: "SP", zip_code: "16400000" }),
    ).toEqual(["Rua A, 10 - ap 2", "Centro · Lins/SP", "CEP 16400-000"]);
  });
});
