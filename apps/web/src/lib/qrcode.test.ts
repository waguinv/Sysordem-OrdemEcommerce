import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { caminhoQr, gerarQr } from "./qrcode";

interface Fixture { texto: string; versao: number; mascara: number; auto?: boolean; linhas: string[] }
const FIX: Fixture[] = JSON.parse(readFileSync(new URL("./qrcode.fixtures.json", import.meta.url), "utf-8"));
const linhas = (m: boolean[][]) => m.map((l) => l.map((c) => (c ? "1" : "0")).join(""));

describe("QR Code (conferido contra a biblioteca qrcode (python-qrcode 8))", () => {
  for (const f of FIX.filter((x) => !x.auto)) {
    it(`v${f.versao} máscara ${f.mascara}: ${f.texto.slice(0, 24)}`, () => {
      const q = gerarQr(f.texto, { mascara: f.mascara });
      expect(q.versao).toBe(f.versao);
      expect(linhas(q.modulos)).toEqual(f.linhas);
    });
  }
  it("escolhe a menor versão que cabe", () => {
    for (const f of FIX.filter((x) => x.auto)) expect(gerarQr(f.texto).versao).toBe(f.versao);
  });
  it("recusa texto grande demais", () => {
    expect(() => gerarQr("x".repeat(3000))).toThrow();
  });
  it("desenha com margem de 4 módulos", () => {
    const q = gerarQr("HELLO");
    const { lado, d } = caminhoQr(q);
    expect(lado).toBe(21 + 8);
    expect(d.startsWith("M4 4h1v1h-1z")).toBe(true);
  });
});
