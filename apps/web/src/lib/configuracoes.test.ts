import { describe, expect, it } from "vitest";

import {
  type Automacoes,
  automacoesParaForm,
  cepParaApi,
  type Entrega,
  entregaParaForm,
  faixaParaForm,
  faixaVazia,
  formParaAutomacoes,
  formParaEntrega,
  formParaFaixa,
  opcoesPrazo,
  percentualParaApi,
  prazoDias,
  retornoConexao,
  textoMinutos,
} from "./configuracoes";

const nunca: Entrega = {
  carrier: { enabled: false, services: [], extra_days: 0, extra_fee: "0.00" },
  default_package: null,
  free_shipping: { min_amount: null, applies_to: [] },
  local_delivery: { enabled: false },
  pickup: { enabled: false, instructions: null, ready_in_days: 0 },
  updated_at: null,
  updated_by: null,
};

describe("conexões", () => {
  it("explica a volta do site do provedor", () => {
    expect(retornoConexao("conectado", null)).toEqual({ ok: true, texto: "Conta conectada." });
    expect(retornoConexao("erro", "estado_invalido")?.texto).toMatch(/venceu/);
    expect(retornoConexao("erro", "desconhecido")?.texto).toBe("Não foi possível conectar. Tente de novo.");
    expect(retornoConexao(null, null)).toBeNull();
  });

  it("CEP só com 8 números", () => {
    expect(cepParaApi("01310-100")).toBe("01310100");
    expect(cepParaApi("0131010")).toBeNull();
  });
});

describe("formas de entrega", () => {
  it("exige pelo menos uma forma ligada", () => {
    expect(formParaEntrega(entregaParaForm(nunca))).toEqual({ problema: "Ligue pelo menos uma forma de entrega para a loja poder vender." });
  });

  it("monta a configuração inteira e volta igual para a tela", () => {
    const f = {
      ...entregaParaForm(nunca),
      retirada: true,
      retiradaInstrucoes: " Rua A, 10, das 9h às 18h ",
      transportadora: true,
      servicos: ["1", "2"],
      taxaExtra: "3,50",
      freteGratis: true,
      freteMinimo: "199,90",
      gratisTransportadora: true,
      pacote: true,
      peso: "300",
      altura: "4",
      largura: "20",
      comprimento: "30",
    };
    const r = formParaEntrega(f);
    expect(r).toEqual({
      corpo: {
        pickup: { enabled: true, instructions: "Rua A, 10, das 9h às 18h", ready_in_days: 0 },
        local_delivery: { enabled: false },
        carrier: { enabled: true, services: ["1", "2"], extra_days: 0, extra_fee: "3.50" },
        free_shipping: { min_amount: "199.90", applies_to: ["entrega_propria", "transportadora"] },
        default_package: { weight_grams: 300, height_cm: 4, width_cm: 20, length_cm: 30 },
      },
    });
    if (!("corpo" in r)) throw new Error();
    const volta = entregaParaForm({ ...nunca, ...r.corpo, updated_at: "x", updated_by: null } as Entrega);
    expect(volta.freteMinimo).toBe("199,90");
    expect(volta.taxaExtra).toBe("3,50");
    expect(volta.peso).toBe("300");
  });

  it("aponta o campo com problema", () => {
    const base = { ...entregaParaForm(nunca), propria: true };
    expect(formParaEntrega({ ...base, freteGratis: true, freteMinimo: "" })).toEqual({ problema: "Frete grátis: informe o valor mínimo da compra." });
    expect(formParaEntrega({ ...base, freteGratis: true, freteMinimo: "100", gratisPropria: false })).toEqual({
      problema: "Frete grátis: escolha em qual entrega ele vale.",
    });
    expect(formParaEntrega({ ...base, pacote: true, peso: "0", altura: "1", largura: "1", comprimento: "1" })).toEqual({
      problema: "Pacote padrão: peso em gramas, de 1 a 30000.",
    });
  });
});

describe("faixas de CEP", () => {
  it("valida e converte", () => {
    const f = { ...faixaVazia(), nome: "Centro", cepInicio: "01000-000", cepFim: "01099-999", taxa: "8", diasMin: "0", diasMax: "1" };
    expect(formParaFaixa(f)).toEqual({
      corpo: { name: "Centro", zip_start: "01000000", zip_end: "01099999", fee: "8.00", days_min: 0, days_max: 1, active: true },
    });
    expect(formParaFaixa({ ...f, cepInicio: "02000-000" })).toEqual({ problema: "O CEP inicial precisa ser menor ou igual ao final." });
    expect(formParaFaixa({ ...f, taxa: "" })).toEqual({ problema: "Informe a taxa de entrega (0 para grátis)." });
    expect(formParaFaixa({ ...f, diasMin: "3", diasMax: "1" })).toEqual({ problema: "O prazo mínimo não pode passar do máximo." });
    const z = { id: "z", name: "Centro", zip_start: "01000000", zip_end: "01099999", fee: "8.00", days_min: 0, days_max: 1, active: true, updated_at: "" };
    expect(faixaParaForm(z).cepInicio).toBe("01000-000");
    expect(prazoDias(0, 0)).toBe("no mesmo dia");
    expect(prazoDias(1, 1)).toBe("1 dia");
    expect(prazoDias(1, 3)).toBe("1 a 3 dias");
  });
});

describe("prazos e desconto", () => {
  it("mostra minutos de um jeito legível e mantém o valor atual nas opções", () => {
    expect(textoMinutos(30)).toBe("30 min");
    expect(textoMinutos(60)).toBe("1 hora");
    expect(textoMinutos(1440)).toBe("1 dia");
    expect(textoMinutos(4320)).toBe("3 dias");
    expect(textoMinutos(90)).toBe("1 h 30 min");
    expect(opcoesPrazo(45)).toContain(45);
    expect(opcoesPrazo(30).filter((n) => n === 30)).toHaveLength(1);
    expect(percentualParaApi("7,5")).toBe("7.5");
    expect(percentualParaApi("10%")).toBe("10");
    expect(percentualParaApi("150")).toBeNull();
  });
});

describe("automações", () => {
  const a: Automacoes = {
    enabled: false, events: [], notify_email: null, low_stock_threshold: 2, daily_summary_hour: 20,
    platform_ready: true, updated_at: null, updated_by: null,
  };
  it("para ligar exige e-mail e pelo menos um aviso", () => {
    const f = automacoesParaForm(a);
    expect(formParaAutomacoes({ ...f, ligado: true })).toEqual({ problema: "Para ligar, informe o e-mail que recebe os avisos." });
    expect(formParaAutomacoes({ ...f, ligado: true, email: "loja@exemplo.com" })).toEqual({ problema: "Para ligar, escolha pelo menos um aviso." });
    expect(formParaAutomacoes({ ...f, ligado: true, email: "loja@exemplo.com", eventos: ["pedido.novo"] })).toEqual({
      corpo: { enabled: true, notify_email: "loja@exemplo.com", events: ["pedido.novo"], low_stock_threshold: 2, daily_summary_hour: 20 },
    });
    expect(formParaAutomacoes({ ...f, hora: "24" })).toEqual({ problema: "Hora do resumo: de 0 a 23." });
  });
});
