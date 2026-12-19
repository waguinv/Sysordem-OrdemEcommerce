import { describe, expect, it } from "vitest";

import { ErroApi } from "./api";
import { codigoMfa, emailValido, faltaMfa, papeisQuePodeDar, podeMexerEm, segredoEmGrupos, situacaoPlano, textoLimite, usoLimite } from "./conta";

describe("papéis", () => {
  it("só o dono dá o papel de dono", () => {
    expect(papeisQuePodeDar("dono")).toContain("dono");
    expect(papeisQuePodeDar("administrador")).toEqual(["equipe", "administrador"]);
    expect(papeisQuePodeDar("equipe")).toEqual([]);
    expect(papeisQuePodeDar(null)).toEqual([]);
  });
  it("administrador não mexe em dono", () => {
    expect(podeMexerEm("administrador", "dono")).toBe(false);
    expect(podeMexerEm("administrador", "equipe")).toBe(true);
    expect(podeMexerEm("dono", "dono")).toBe(true);
    expect(podeMexerEm("equipe", "equipe")).toBe(false);
  });
});

describe("verificação em duas etapas", () => {
  it("aceita código do aplicativo ou de recuperação", () => {
    expect(codigoMfa(" 123 456 ")).toBe("123456");
    expect(codigoMfa("ABCDE-12345")).toBe("ABCDE-12345");
    expect(codigoMfa("12345")).toBeNull();
    expect(codigoMfa("abc")).toBeNull();
  });
  it("mostra o segredo em grupos", () => {
    expect(segredoEmGrupos("JBSWY3DPEHPK3PXP")).toBe("JBSW Y3DP EHPK 3PXP");
  });
  it("reconhece a recusa por falta da verificação", () => {
    expect(faltaMfa(new ErroApi(403, "mfa_obrigatorio", "x", null, { acao: "ativar" }))).toBe("ativar");
    expect(faltaMfa(new ErroApi(403, "mfa_obrigatorio", "x", null, { acao: "entrar_de_novo" }))).toBe("entrar_de_novo");
    expect(faltaMfa(new ErroApi(403, "sem_permissao", "x", null))).toBeNull();
    expect(faltaMfa(new Error("x"))).toBeNull();
  });
});

it("e-mail", () => {
  expect(emailValido("ana@loja.com.br")).toBe(true);
  expect(emailValido("ana@loja")).toBe(false);
});

describe("plano", () => {
  it("limites", () => {
    expect(textoLimite({ key: "produtos", used: 12, max: 100 })).toBe("12 produtos de 100");
    expect(textoLimite({ key: "usuarios", used: 1, max: null })).toBe("1 pessoa · sem limite");
    expect(usoLimite({ key: "produtos", used: 150, max: 100 })).toBe(100);
    expect(usoLimite({ key: "produtos", used: 25, max: 100 })).toBe(25);
    expect(usoLimite({ key: "produtos", used: 1, max: null })).toBeNull();
  });
  it("situação", () => {
    const base = { features: [], limits: [], plan_code: "padrao", plan_name: "Padrão", trial: false, situation: "ACTIVE" as const };
    expect(situacaoPlano(base).tom).toBe("ok");
    expect(situacaoPlano({ ...base, situation: "BLOCKED" }).tom).toBe("erro");
    expect(situacaoPlano({ ...base, trial: true, days_left: 2 })).toEqual({ texto: "Período de teste. Faltam 2 dias.", tom: "alerta" });
    expect(situacaoPlano({ ...base, situation: "GRACE", days_left: 1 }).texto).toContain("Faltam 1 dia.");
  });
});
