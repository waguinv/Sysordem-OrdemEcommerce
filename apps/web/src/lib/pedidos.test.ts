import { describe, expect, it } from "vitest";

import {
  cancelarDevolveEstoque,
  linhaEndereco,
  nomeSituacao,
  podeDevolver,
  podeSerCancelado,
  proximosPassos,
  quantidade,
  tomSituacao,
  vencido,
} from "./pedidos";

describe("próximos passos da entrega", () => {
  it("segue só para a frente na entrega no endereço", () => {
    expect(proximosPassos("confirmado", "entrega").map((p) => p.para)).toEqual(["em_separacao"]);
    expect(proximosPassos("em_separacao", "entrega").map((p) => p.para)).toEqual(["embalado"]);
    expect(proximosPassos("embalado", "entrega").map((p) => p.para)).toEqual(["despachado"]);
    expect(proximosPassos("despachado", "entrega").map((p) => p.para)).toEqual(["entregue"]);
  });

  it("retirada pode ir direto para entregue", () => {
    expect(proximosPassos("confirmado", "retirada").map((p) => p.para)).toEqual(["entregue", "em_separacao"]);
    expect(proximosPassos("embalado", "retirada").map((p) => p.para)).toEqual(["entregue"]);
  });

  it("não oferece passo antes do pagamento nem depois do fim", () => {
    for (const s of ["rascunho", "aguardando_pagamento", "entregue", "cancelado"]) {
      expect(proximosPassos(s, "entrega")).toEqual([]);
    }
  });
});

describe("cancelar e devolver", () => {
  it("cancela até embalado; despachado e entregue não", () => {
    expect(["rascunho", "aguardando_pagamento", "confirmado", "em_separacao", "embalado"].every(podeSerCancelado)).toBe(true);
    expect(["despachado", "entregue", "cancelado"].some(podeSerCancelado)).toBe(false);
  });

  it("avisa que o estoque volta só depois de pago", () => {
    expect(cancelarDevolveEstoque("aguardando_pagamento")).toBe(false);
    expect(cancelarDevolveEstoque("confirmado")).toBe(true);
  });

  it("devolução só de pedido cancelado com pagamento aprovado ou devolução que falhou", () => {
    expect(podeDevolver("cancelado", "aprovado")).toBe(true);
    expect(podeDevolver("cancelado", "estorno_solicitado")).toBe(true);
    expect(podeDevolver("cancelado", "estornado")).toBe(false);
    expect(podeDevolver("confirmado", "aprovado")).toBe(false);
  });
});

describe("textos", () => {
  it("nomeia situações e cores", () => {
    expect(nomeSituacao("rascunho")).toBe("Orçamento");
    expect(nomeSituacao("outra")).toBe("outra");
    expect(tomSituacao("aguardando_pagamento")).toBe("alerta");
    expect(tomSituacao("entregue")).toBe("ok");
    expect(tomSituacao("cancelado")).toBe("apagado");
  });

  it("monta o endereço e a quantidade", () => {
    const a = { label: null, zip_code: "01310100", street: "Av. Paulista", number: "1000", complement: "ap 5", district: "Bela Vista", city: "São Paulo", state: "SP" as const };
    expect(linhaEndereco(a)).toBe("Av. Paulista, 1000 (ap 5) · Bela Vista · São Paulo/SP · CEP 01310-100");
    expect(quantidade("2.000")).toBe("2");
    expect(quantidade("1.500")).toBe("1,5");
  });

  it("pedido aguardando com prazo passado está vencido", () => {
    const agora = Date.parse("2026-12-17T15:00:00Z");
    expect(vencido({ status: "aguardando_pagamento", expires_at: "2026-12-17T14:59:00Z" }, agora)).toBe(true);
    expect(vencido({ status: "aguardando_pagamento", expires_at: "2026-12-17T15:30:00Z" }, agora)).toBe(false);
    expect(vencido({ status: "confirmado", expires_at: "2026-12-17T14:00:00Z" }, agora)).toBe(false);
  });
});
