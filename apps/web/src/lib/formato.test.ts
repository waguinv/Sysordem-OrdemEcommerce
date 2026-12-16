import { describe, expect, it } from "vitest";

import { formatarData, sugerirEndereco, tokenDoFragmento } from "./formato";

describe("formato", () => {
  it("data pura não muda de dia pelo fuso", () => {
    expect(formatarData("2026-12-01")).toBe("01/12/2026");
  });
  it("token só do fragmento e com tamanho mínimo", () => {
    expect(tokenDoFragmento("#token=abcdefghijklmnopqrstuvwxyz")).toBe("abcdefghijklmnopqrstuvwxyz");
    expect(tokenDoFragmento("#token=curto")).toBeNull();
    expect(tokenDoFragmento("")).toBeNull();
  });
  it("endereço sugerido", () => {
    expect(sugerirEndereco("Ateliê da Ana!")).toBe("atelie-da-ana");
  });
});
