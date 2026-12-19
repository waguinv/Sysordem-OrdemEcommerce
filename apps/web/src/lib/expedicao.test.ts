import { describe, expect, it } from "vitest";

import {
  codigoLido,
  codigoRetirada,
  codigoVolume,
  faltaLer,
  type ItemTarefa,
  passosComTarefa,
  posse,
  progresso,
  quantidadeLeitura,
  romaneioPronto,
  volumesFaltando,
  volumesParaApi,
  volumeVazio,
} from "./expedicao";
import { proximosPassos } from "./pedidos";

const item = (q: string, picked = "0", checked = "0", short = "0"): ItemTarefa => ({
  id: "i",
  variant_id: "v",
  internal_code: "P0001",
  barcode: null,
  sku: null,
  product_name: "Vestido",
  options: "M",
  quantity: q,
  picked,
  checked,
  short,
});

describe("expedição: progresso da etapa", () => {
  it("na separação, a falta registrada conta como resolvida", () => {
    const t = { status: "separando" as const, items: [item("3.000", "1.000", "0", "1.000"), item("2.000", "2.000")] };
    expect(faltaLer(t.items[0]!, t.status)).toBe(1);
    expect(progresso(t)).toEqual({ feito: 4, total: 5, completo: false });
  });

  it("na conferência, conta só o conferido", () => {
    const t = { status: "conferindo" as const, items: [item("2.000", "2.000", "2.000"), item("1.000", "1.000", "0")] };
    expect(progresso(t)).toEqual({ feito: 2, total: 3, completo: false });
    t.items[1] = item("1.000", "1.000", "1.000");
    expect(progresso(t).completo).toBe(true);
  });
});

describe("expedição: quem está com a tarefa", () => {
  const base = { picker_id: "ana", packer_id: null };
  it("separando: comigo ou com outra pessoa", () => {
    expect(posse({ ...base, status: "separando" }, "ana")).toBe("comigo");
    expect(posse({ ...base, status: "separando" }, "bia")).toBe("outra");
  });
  it("na fila: livre; embalado: sem leitura", () => {
    expect(posse({ ...base, status: "a_conferir" }, "bia")).toBe("livre");
    expect(posse({ ...base, status: "embalado" }, "ana")).toBeNull();
  });
  it("conferindo olha quem confere, não quem separou", () => {
    expect(posse({ picker_id: "ana", packer_id: "bia", status: "conferindo" }, "ana")).toBe("outra");
  });
});

describe("expedição: códigos digitados ou lidos", () => {
  it("código do item: 1 a 40 caracteres, sem espaços nas pontas", () => {
    expect(codigoLido("  7891234567890 ")).toBe("7891234567890");
    expect(codigoLido("   ")).toBeNull();
    expect(codigoLido("x".repeat(41))).toBeNull();
  });
  it("quantidade: positiva, vírgula vale ponto", () => {
    expect(quantidadeLeitura("2")).toBe("2");
    expect(quantidadeLeitura("1,5")).toBe("1.5");
    expect(quantidadeLeitura("0")).toBeNull();
    expect(quantidadeLeitura("-1")).toBeNull();
    expect(quantidadeLeitura("abc")).toBeNull();
  });
  it("retirada: 6 dígitos, aceita espaço e traço", () => {
    expect(codigoRetirada("123 456")).toBe("123456");
    expect(codigoRetirada("123-456")).toBe("123456");
    expect(codigoRetirada("12345")).toBeNull();
    expect(codigoRetirada("12345a")).toBeNull();
  });
  it("volume: número do pedido, traço e volume", () => {
    expect(codigoVolume(" 1042-2 ")).toBe("1042-2");
    expect(codigoVolume("1042")).toBeNull();
    expect(codigoVolume("1042-")).toBeNull();
  });
});

describe("expedição: fechar volumes", () => {
  it("medidas e peso opcionais, inteiros e dentro do limite", () => {
    const ok = volumesParaApi([{ peso: "350", altura: "10", largura: "", comprimento: "30" }, volumeVazio()]);
    expect(ok).toEqual({
      ok: [
        { weight_grams: 350, height_cm: 10, width_cm: null, length_cm: 30 },
        { weight_grams: null, height_cm: null, width_cm: null, length_cm: null },
      ],
    });
    expect(volumesParaApi([{ ...volumeVazio(), peso: "1,5" }])).toHaveProperty("erro");
    expect(volumesParaApi([{ ...volumeVazio(), altura: "501" }])).toHaveProperty("erro");
    expect(volumesParaApi([])).toHaveProperty("erro");
    expect(volumesParaApi(Array.from({ length: 21 }, volumeVazio))).toHaveProperty("erro");
  });
});

describe("expedição: romaneio", () => {
  it("lista os volumes que faltam ler", () => {
    expect(volumesFaltando({ packages_scanned: [1], packages_total: 3 })).toEqual([2, 3]);
    expect(volumesFaltando({ packages_scanned: [1, 2], packages_total: 2 })).toEqual([]);
  });
  it("só sai com pedido e todos os volumes lidos", () => {
    const p = (complete: boolean) => ({ complete, order_id: "o", order_number: 1, customer_name: null, packages_scanned: [], packages_total: 1 });
    expect(romaneioPronto({ orders: [] })).toBe(false);
    expect(romaneioPronto({ orders: [p(true), p(false)] })).toBe(false);
    expect(romaneioPronto({ orders: [p(true)] })).toBe(true);
  });
});

describe("pedido com tarefa de expedição", () => {
  it("não oferece separar, embalar nem despachar à mão", () => {
    expect(passosComTarefa(proximosPassos("confirmado", "entrega"), "confirmado")).toEqual([]);
    expect(passosComTarefa(proximosPassos("em_separacao", "entrega"), "em_separacao")).toEqual([]);
    expect(passosComTarefa(proximosPassos("embalado", "entrega"), "embalado")).toEqual([]);
    expect(passosComTarefa(proximosPassos("embalado", "retirada"), "embalado")).toEqual([]);
  });
  it("mantém a retirada no balcão antes de separar e a confirmação de entrega", () => {
    expect(passosComTarefa(proximosPassos("confirmado", "retirada"), "confirmado").map((p) => p.para)).toEqual(["entregue"]);
    expect(passosComTarefa(proximosPassos("despachado", "entrega"), "despachado").map((p) => p.para)).toEqual(["entregue"]);
  });
});
