import { describe, expect, it } from "vitest";

import { combinacoes, faixaPreco, valorParaApi, valorParaCampo } from "./catalogo";

describe("valorParaApi", () => {
  it.each([
    ["59,90", "59.90"],
    ["59,9", "59.90"],
    ["59.9", "59.90"],
    ["59", "59.00"],
    ["1.234,50", "1234.50"],
    ["1.234", "1234.00"],
    ["R$ 10", "10.00"],
    ["007,5", "7.50"],
  ])("%s → %s", (entrada, saida) => expect(valorParaApi(entrada)).toBe(saida));

  it.each(["", "abc", "10,999", "-5", "1,2,3"])("recusa %j", (entrada) => expect(valorParaApi(entrada)).toBeNull());
});

it("valorParaCampo", () => {
  expect(valorParaCampo("59.90")).toBe("59,90");
  expect(valorParaCampo(null)).toBe("");
});

it("combinacoes", () => {
  expect(combinacoes([])).toBe(1);
  expect(combinacoes([5, 4])).toBe(20);
  expect(combinacoes([5, 0, 2])).toBe(10);
});

it("faixaPreco", () => {
  expect(faixaPreco("59.90", "59.90")).toMatch(/^R\$\s59,90$/);
  expect(faixaPreco("49.90", "59.90")).toMatch(/49,90 a R\$\s59,90$/);
});
