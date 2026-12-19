import { describe, expect, it } from "vitest";

import { chamadoParaApi, telaDeOrigem, textoEntrega, textoRemoto } from "./suporte";

const form = { aconteceu: "O pedido não salva", fezOQue: "", esperava: "", urgente: false };

describe("tela de origem do chamado", () => {
  it("leva o código e a rota modelo, nunca o id do registro", () => {
    const t = telaDeOrigem("/app/pedidos/7b0c1d2e-aaaa-bbbb-cccc-123456789012");
    expect(t).toEqual({ screen_code: "ECO-PED-02", screen_name: "Pedido", screen_path: "/app/pedidos/[id]" });
    expect(JSON.stringify(t)).not.toContain("7b0c1d2e");
  });
  it("ignora endereço fora do painel, desconhecido ou a própria ajuda", () => {
    expect(telaDeOrigem("https://evil.example/app")).toBeNull();
    expect(telaDeOrigem("/minha-loja")).toBeNull();
    expect(telaDeOrigem("/app/nao-existe/1/2")).toBeNull();
    expect(telaDeOrigem("/app/ajuda")).toBeNull();
    expect(telaDeOrigem(null)).toBeNull();
  });
});

describe("chamado para a API", () => {
  it("exige o relato", () => {
    expect(chamadoParaApi({ ...form, aconteceu: "  oi " }, null, null)).toEqual({ erro: "Conte o que aconteceu (pelo menos 5 letras)." });
    expect("erro" in chamadoParaApi({ ...form, esperava: "x".repeat(4001) }, null, null)).toBe(true);
  });
  it("monta urgência, tela e versão", () => {
    const r = chamadoParaApi({ ...form, urgente: true }, telaDeOrigem("/app/estoque"), "d8aab15");
    expect(r).toMatchObject({ ok: { happened: "O pedido não salva", urgency: "urgente", screen_code: "ECO-EST-01", app_version: "d8aab15" } });
  });
  it("descarta versão fora do padrão", () => {
    const r = chamadoParaApi(form, null, "versão local!");
    expect("ok" in r && r.ok.app_version).toBe("");
  });
});

const r = { open: false, authorization_pending: false, device_registered: false };

describe("avisos", () => {
  it("entrega à Central", () => {
    expect(textoEntrega("enviado")).toBeNull();
    expect(textoEntrega("falhou")).toContain("WhatsApp");
  });
  it("suporte remoto", () => {
    expect(textoRemoto(null)).toBeNull();
    expect(textoRemoto({ ...r, open: false })).toBeNull();
    expect(textoRemoto({ ...r, open: true, authorization_pending: true })).toContain("autorize");
    expect(textoRemoto({ ...r, open: true, ticket_number: 12 })).toContain("chamado 12");
  });
});
