import { describe, expect, it } from "vitest";

import {
  adicionar,
  centavos,
  descontoEmCentavos,
  descontoParaApi,
  type LinhaPagamento,
  mudarQuantidade,
  pagamentoVazio,
  pagamentosParaApi,
  paraApi,
  situacaoPagamento,
  textoDiferenca,
  textoErroPagamento,
} from "./caixa";

const item = { variante: "v1", nome: "Vestido", opcoes: "M", codigo: "2000000000015", unidade: "un" };
/** O formato de moeda usa espaço que não quebra entre "R$" e o número. */
const sem = (t: unknown) => JSON.parse(JSON.stringify(t).replace(/\u00a0| /g, " "));
const pg = (forma: LinhaPagamento["forma"], valor: string, extra: Partial<LinhaPagamento> = {}) => ({ ...pagamentoVazio(forma, valor), ...extra });

describe("caixa: valores", () => {
  it("centavos e volta", () => {
    expect(centavos("45,90")).toBe(4590);
    expect(centavos("1.234,5")).toBe(123450);
    expect(centavos("abc")).toBeNull();
    expect(paraApi(4590)).toBe("45.90");
    expect(paraApi(5)).toBe("0.05");
  });
});

describe("caixa: carrinho", () => {
  it("ler o mesmo código soma, não duplica", () => {
    let c = adicionar([], item);
    c = adicionar(c, item);
    expect(c).toHaveLength(1);
    expect(c[0]!.quantidade).toBe(2);
  });
  it("quantidade zero tira o item; peça é inteira", () => {
    const c = adicionar([], item, 3);
    expect(mudarQuantidade(c, "v1", 0)).toEqual([]);
    expect(mudarQuantidade(c, "v1", 2.7)[0]!.quantidade).toBe(2);
    const kg = adicionar([], { ...item, unidade: "kg" });
    expect(mudarQuantidade(kg, "v1", 1.2345)[0]!.quantidade).toBe(1.235);
  });
});

describe("caixa: desconto", () => {
  it("percentual arredonda meio para cima, como o servidor", () => {
    expect(descontoEmCentavos(4590, "percent", "10")).toBe(459);
    expect(descontoEmCentavos(1005, "percent", "50")).toBe(503); // 502,5 → 503
    expect(descontoEmCentavos(1000, "percent", "101")).toBeNull();
    expect(descontoEmCentavos(1000, "amount", "2,50")).toBe(250);
    expect(descontoEmCentavos(1000, "amount", "")).toBe(0);
  });
  it("sem valor, a venda vai sem desconto", () => {
    expect(descontoParaApi("percent", "")).toBeNull();
    expect(descontoParaApi("percent", "0")).toBeNull();
    expect(descontoParaApi("amount", "5")).toEqual({ type: "amount", value: "5.00" });
  });
});

describe("caixa: pagamento", () => {
  it("dinheiro cobre o resto e o excesso vira troco", () => {
    expect(situacaoPagamento([pg("pix", "20"), pg("dinheiro", "50")], 4590)).toEqual({ falta: 0, troco: 2410 });
    const r = pagamentosParaApi([pg("pix", "20"), pg("dinheiro", "50")], 4590);
    expect(r).toEqual({ ok: [{ method: "pix", amount: "20.00" }, { method: "dinheiro", amount: "50.00" }] });
  });
  it("barra o que o servidor recusaria", () => {
    expect(pagamentosParaApi([], 1000)).toHaveProperty("erro");
    expect(sem(pagamentosParaApi([pg("pix", "5")], 1000))).toEqual({ erro: "Falta receber R$ 5,00." });
    expect(pagamentosParaApi([pg("pix", "11")], 1000)).toHaveProperty("erro");
    expect(pagamentosParaApi([pg("pix", "10"), pg("dinheiro", "5")], 1000)).toHaveProperty("erro");
    expect(pagamentosParaApi([pg("dinheiro", "5"), pg("dinheiro", "5")], 1000)).toHaveProperty("erro");
    expect(pagamentosParaApi(Array.from({ length: 6 }, () => pg("outro", "1")), 1000)).toHaveProperty("erro");
    expect(pagamentosParaApi([pg("cartao_credito", "10", { parcelas: "13" })], 1000)).toHaveProperty("erro");
    expect(pagamentosParaApi([pg("cartao_debito", "10", { nsu: "12 34" })], 1000)).toHaveProperty("erro");
  });
  it("cartão leva parcelas, NSU e autorização opcionais", () => {
    expect(pagamentosParaApi([pg("cartao_credito", "10", { parcelas: "3", nsu: "123456" })], 1000)).toEqual({
      ok: [{ method: "cartao_credito", amount: "10.00", installments: 3, nsu: "123456", authorization: null }],
    });
  });
  it("venda de valor zero não pede pagamento", () => {
    expect(pagamentosParaApi([], 0)).toEqual({ ok: [] });
  });
  it("erro do servidor mostra o total certo", () => {
    expect(sem(textoErroPagamento("pagamento_incompleto", { total: "45.90", missing: "5.90" }))).toBe(
      "O total da venda é R$ 45,90: faltam R$ 5,90. Ajuste o pagamento.",
    );
    expect(textoErroPagamento("saldo_insuficiente", null)).toBeNull();
  });
});

describe("caixa: fechamento", () => {
  it("sobra, falta ou bateu", () => {
    expect(textoDiferenca("0.00")).toMatch(/Bateu/);
    expect(sem(textoDiferenca("5.00"))).toBe("Sobrou R$ 5,00 na gaveta.");
    expect(sem(textoDiferenca("-2.50"))).toBe("Faltou R$ 2,50 na gaveta.");
    expect(textoDiferenca(null)).toBeNull();
  });
});
