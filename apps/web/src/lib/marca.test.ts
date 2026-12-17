import { describe, expect, it } from "vitest";

import { descreverAjuste, normalizarHex, urlImagem } from "./marca";

describe("normalizarHex", () => {
  it.each([
    ["#1F6FEB", "#1f6feb"],
    ["1f6feb", "#1f6feb"],
    ["  #abc ", "#aabbcc"],
    ["FFF", "#ffffff"],
  ])("%j → %s", (e, s) => expect(normalizarHex(e)).toBe(s));

  it.each(["", "#12345", "#gggggg", "azul", "#1f6feb0", "rgb(0,0,0)"])("recusa %j", (e) =>
    expect(normalizarHex(e)).toBeNull(),
  );
});

it("descreverAjuste fala em português com vírgula decimal", () => {
  const t = descreverAjuste({
    token: "primary",
    chosen: "#ffe066",
    used: "#7a6200",
    against: "#ffffff",
    ratio_chosen: 1.26,
    ratio_used: 5.6,
    minimum: 4.5,
  });
  expect(t).toContain("cor principal");
  expect(t).toContain("1,3:1");
  expect(t).toContain("4,5:1");
  expect(t).toContain("#7a6200");
});

it("urlImagem escapa o id", () => {
  expect(urlImagem("a/b")).toBe("/api/v1/brand/assets/a%2Fb");
});
