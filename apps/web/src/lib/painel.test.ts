import { describe, expect, it } from "vitest";

import { escala, intensidade, moeda, moedaCurta, nomePagamento, rotuloDia, variacao } from "./painel";

describe("variação", () => {
  it("sem base não inventa número", () => {
    expect(variacao(null)).toMatchObject({ texto: "sem base de comparação", tendencia: "neutra", seta: "" });
  });
  it("subir é bom para receita e ruim para custo", () => {
    expect(variacao(12.34).tendencia).toBe("boa");
    expect(variacao(12.34, true).tendencia).toBe("ruim");
    expect(variacao(-5, true)).toMatchObject({ tendencia: "boa", seta: "▼" });
    expect(variacao(12.34)).toMatchObject({ texto: "+12,3% vs. período anterior", curto: "+12,3%" });
  });
});

describe("escala", () => {
  it("topo redondo que cobre o máximo", () => {
    expect(escala(950)).toEqual([0, 250, 500, 750, 1000]);
    expect(escala(140)).toEqual([0, 50, 100, 150]);
    expect(escala(0)).toEqual([0, 1]);
  });
});

describe("formatos", () => {
  it("moeda brasileira", () => {
    expect(moeda("1234.5").replace(/\s/g, " ")).toBe("R$ 1.234,50");
    expect(moedaCurta(950).replace(/\s/g, " ")).toBe("R$ 950");
    expect(moedaCurta(12500).replace(/\s/g, " ")).toBe("R$ 12,5 mil");
  });
  it("rótulos", () => {
    expect(rotuloDia("2026-12-05", false)).toBe("05/12");
    expect(rotuloDia("2026-12-01", true)).toBe("dez/26");
    expect(nomePagamento("cartao_credito")).toBe("Cartão de crédito");
    expect(nomePagamento("desconhecido")).toBe("desconhecido");
    expect(intensidade(5, 10)).toBe(0.5);
    expect(intensidade(0, 0)).toBe(0);
  });
});
