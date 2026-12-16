import { describe, expect, it } from "vitest";

import { politicaSeguranca } from "./csp";

describe("politicaSeguranca", () => {
  const p = politicaSeguranca("abc123");

  it("só libera scripts com o código da página", () => {
    expect(p).toContain("script-src 'self' 'nonce-abc123' 'strict-dynamic'");
    expect(p).not.toMatch(/script-src[^;]*'unsafe-inline'/);
    expect(p).not.toContain("unsafe-eval");
  });

  it("bloqueia moldura, plugins e envio para fora", () => {
    for (const regra of ["frame-ancestors 'none'", "object-src 'none'", "form-action 'self'", "connect-src 'self'"]) {
      expect(p).toContain(regra);
    }
  });

  it("começa pelo padrão restrito", () => {
    expect(p.startsWith("default-src 'self'")).toBe(true);
  });

  it("eval só em desenvolvimento", () => {
    expect(politicaSeguranca("x", true)).toContain("'unsafe-eval'");
  });
});
