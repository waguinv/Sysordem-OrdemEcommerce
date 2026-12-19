import { describe, expect, it } from "vitest";

import { dividir, hojeISO, nomeForma, situacao, somarMeses, textoParcela } from "./financeiro";

describe("parcelas", () => {
  it("divide e põe a sobra dos centavos na primeira", () => {
    expect(dividir(10000, 3, "2027-01-10")).toEqual([
      { due_date: "2027-01-10", amount: "33.34" },
      { due_date: "2027-02-10", amount: "33.33" },
      { due_date: "2027-03-10", amount: "33.33" },
    ]);
  });
  it("soma sempre o total", () => {
    const p = dividir(123457, 7, "2027-01-31");
    expect(p.reduce((s, x) => s + Math.round(Number(x.amount) * 100), 0)).toBe(123457);
  });
  it("recusa quantidade inválida ou total menor que as parcelas", () => {
    expect(dividir(1000, 0, "2027-01-10")).toEqual([]);
    expect(dividir(1000, 37, "2027-01-10")).toEqual([]);
    expect(dividir(2, 3, "2027-01-10")).toEqual([]);
    expect(dividir(1000, 1.5, "2027-01-10")).toEqual([]);
  });
  it("dia que não existe vira o último do mês, sem perder o dia original", () => {
    expect(somarMeses("2027-01-31", 1)).toBe("2027-02-28");
    expect(somarMeses("2028-01-31", 1)).toBe("2028-02-29");
    expect(somarMeses("2027-01-31", 2)).toBe("2027-03-31");
    expect(somarMeses("2027-11-15", 3)).toBe("2028-02-15");
  });
});

describe("situação da parcela", () => {
  const base = { status: "aberta" as const, overdue: false, paid_amount: "0.00", due_date: "2027-01-20" };
  it("mostra em palavras", () => {
    expect(situacao(base, "2027-01-10").nome).toBe("Em aberto");
    expect(situacao({ ...base, due_date: "2027-01-10" }, "2027-01-10")).toEqual({ nome: "Vence hoje", tom: "alerta" });
    expect(situacao({ ...base, overdue: true }, "2027-01-30")).toEqual({ nome: "Vencida", tom: "alerta" });
    expect(situacao({ ...base, paid_amount: "10.00" }, "2027-01-10").nome).toBe("Paga em parte");
    expect(situacao({ ...base, status: "paga" }, "2027-01-10")).toEqual({ nome: "Paga", tom: "ok" });
    expect(situacao({ ...base, status: "cancelada", overdue: false }, "2027-02-10").nome).toBe("Cancelada");
  });
  it("número da parcela e forma", () => {
    expect(textoParcela({ number: 2, count: 3 })).toBe("2/3");
    expect(textoParcela({ number: 1, count: 1 })).toBe("Única");
    expect(nomeForma("transferencia")).toBe("Transferência");
    expect(nomeForma(null)).toBe("—");
  });
  it("hoje no fuso de São Paulo", () => {
    expect(hojeISO(new Date("2027-01-10T02:30:00Z"))).toBe("2027-01-09");
    expect(hojeISO(new Date("2027-01-10T15:00:00Z"))).toBe("2027-01-10");
  });
});
