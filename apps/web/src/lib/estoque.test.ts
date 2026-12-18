import { describe, expect, it } from "vitest";

import {
  alteracoesPrecos,
  descontoSobreVarejo,
  diferencaContagem,
  type ItemLista,
  type LinhaMovimento,
  minimoValido,
  montarMovimento,
  nomeItem,
  podeEstornar,
  quantidade,
  quantidadeParaApi,
  textoSaldoInsuficiente,
  tiposPermitidos,
} from "./estoque";

const opcao = (value: string) => ({ attribute: "Tam", attribute_id: "a", swatch: null, value, value_id: "v" });

const linha = (p: Partial<LinhaMovimento> = {}): LinhaMovimento => ({
  variante: "v1", nome: "Camiseta · M", sku: "CAM-M", unidade: "un", fisico: "5", quantidade: "2", custo: "", ...p,
});

const item = (p: Partial<ItemLista> = {}): ItemLista => ({
  variant_id: "v1", product_id: "p", product_code: 1, product_name: "Camiseta", sku: "CAM-M",
  options: [opcao("M")], unit: "un", base_price: "50.00", price: null, cost: null, ...p,
});

describe("quantidades", () => {
  it("aceita vírgula, recusa fração em peças e zero fora da contagem", () => {
    expect(quantidadeParaApi("2", "un")).toBe("2");
    expect(quantidadeParaApi("1,5", "kg")).toBe("1.5");
    expect(quantidadeParaApi("1,5", "un")).toBeNull();
    expect(quantidadeParaApi("0", "un")).toBeNull();
    expect(quantidadeParaApi("0", "un", true)).toBe("0");
    expect(quantidadeParaApi("-1", "un")).toBeNull();
    expect(quantidadeParaApi("abc", "un")).toBeNull();
  });

  it("mostra sem zeros sobrando", () => {
    expect(quantidade("3.000")).toBe("3");
    expect(quantidade("-2")).toBe("-2");
    expect(quantidade("1.500")).toBe("1,5");
  });

  it("nome do item junta produto e grade", () => {
    expect(nomeItem({ product_name: "Camiseta", options: [opcao("M"), opcao("Azul")] })).toBe("Camiseta · M · Azul");
    expect(nomeItem({ product_name: "Bolsa", options: [] })).toBe("Bolsa");
  });
});

describe("lançamento de estoque", () => {
  it("entrada não exige motivo e leva o custo só quando informado", () => {
    const r = montarMovimento("entrada", [linha({ custo: "12,50" }), linha({ variante: "v2", quantidade: "3" })], "");
    expect(r).toEqual({
      corpo: {
        type: "entrada",
        reason: null,
        items: [{ variant_id: "v1", quantity: "2", unit_cost: "12.50" }, { variant_id: "v2", quantity: "3" }],
      },
    });
  });

  it("saída e contagem exigem motivo; contagem manda o contado (zero vale)", () => {
    expect(montarMovimento("saida", [linha()], "")).toEqual({ problema: "Diga o motivo da saída (ex.: peça com defeito)." });
    expect(montarMovimento("ajuste", [linha({ quantidade: "0" })], "Inventário")).toEqual({
      corpo: { type: "ajuste", reason: "Inventário", items: [{ variant_id: "v1", counted: "0" }] },
    });
  });

  it("aponta o item com quantidade ruim e o custo inválido", () => {
    expect(montarMovimento("entrada", [], "")).toEqual({ problema: "Adicione pelo menos um item." });
    expect(montarMovimento("saida", [linha({ quantidade: "1,5" })], "Defeito")).toEqual({
      problema: "Camiseta · M: informe a quantidade (número inteiro).",
    });
    expect(montarMovimento("entrada", [linha({ custo: "abc" })], "")).toEqual({ problema: "Camiseta · M: custo inválido." });
  });

  it("diferença da contagem em relação ao físico", () => {
    expect(diferencaContagem(linha({ quantidade: "7" }))).toBe("+2");
    expect(diferencaContagem(linha({ quantidade: "3" }))).toBe("-2");
    expect(diferencaContagem(linha({ quantidade: "5" }))).toBe("0");
    expect(diferencaContagem(linha({ quantidade: "" }))).toBe("");
  });

  it("explica o saldo insuficiente pelo nome do item", () => {
    const d = [{ variant_id: "v1", available: "1", requested: "2" }];
    expect(textoSaldoInsuficiente(d, [linha()])).toBe("Sem estoque suficiente: Camiseta · M (disponível: 1).");
    expect(textoSaldoInsuficiente(null, [linha()])).toBeNull();
  });

  it("tipos de lançamento pelas permissões; venda e estorno não se estornam", () => {
    expect(tiposPermitidos((p) => p === "estoque.entrada")).toEqual(["entrada"]);
    expect(tiposPermitidos(() => true)).toEqual(["entrada", "saida", "ajuste"]);
    expect(podeEstornar({ type: "entrada", reversed_by_id: null })).toBe(true);
    expect(podeEstornar({ type: "entrada", reversed_by_id: "x" })).toBe(false);
    expect(podeEstornar({ type: "venda", reversed_by_id: null })).toBe(false);
    expect(podeEstornar({ type: "estorno", reversed_by_id: null })).toBe(false);
  });
});

describe("tabelas de preço", () => {
  it("manda só o que mudou; vazio tira da lista", () => {
    const itens = [item(), item({ variant_id: "v2", price: "40.00" }), item({ variant_id: "v3", price: "45.00" })];
    expect(alteracoesPrecos(itens, { v1: "39,90", v2: "", v3: "45" })).toEqual({
      itens: [{ variant_id: "v1", price: "39.90" }, { variant_id: "v2", price: null }],
    });
    expect(alteracoesPrecos(itens, { v1: "0" })).toEqual({ problema: "Camiseta · M: preço inválido." });
    expect(alteracoesPrecos(itens, {})).toEqual({ itens: [] });
  });

  it("desconto sobre o varejo e mínimo do atacado", () => {
    expect(descontoSobreVarejo("50.00", "40.00")).toBe("20% abaixo do varejo");
    expect(descontoSobreVarejo("50.00", "55.00")).toBe("10% acima do varejo");
    expect(descontoSobreVarejo("50.00", null)).toBeNull();
    expect(minimoValido("6")).toBe(6);
    expect(minimoValido("0")).toBeNull();
    expect(minimoValido("1,5")).toBeNull();
  });
});
