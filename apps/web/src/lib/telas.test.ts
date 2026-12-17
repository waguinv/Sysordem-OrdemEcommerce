import { readdirSync, statSync } from "node:fs";
import { join, relative, sep } from "node:path";

import { describe, expect, it } from "vitest";

import { codigoCompleto, informacoesSuporte, TELAS, telaDoEndereco } from "./telas";

const APP = join(__dirname, "..", "app");

/** Rotas de todas as `page.tsx` (grupos "(x)" não entram na rota). */
function rotas(dir = APP): string[] {
  return readdirSync(dir).flatMap((nome) => {
    const caminho = join(dir, nome);
    if (statSync(caminho).isDirectory()) return rotas(caminho);
    if (nome !== "page.tsx") return [];
    const partes = relative(APP, dir).split(sep).filter((p) => p && !p.startsWith("("));
    return [`/${partes.join("/")}`];
  });
}

describe("catálogo de telas", () => {
  it("toda página tem código (menos a raiz, que só redireciona)", () => {
    const semCodigo = rotas().filter((r) => r !== "/" && !TELAS.some((t) => t.rota === r));
    expect(semCodigo).toEqual([]);
  });
  it("códigos no padrão e sem repetição", () => {
    const codigos = TELAS.map((t) => t.codigo);
    expect(new Set(codigos).size).toBe(codigos.length);
    for (const c of codigos) expect(c).toMatch(/^[A-Z]{3}-\d{2}$/);
    expect(new Set(TELAS.map((t) => t.rota)).size).toBe(TELAS.length);
  });
  it("acha a tela pelo endereço, sem o id do registro", () => {
    expect(telaDoEndereco("/app/")?.codigo).toBe("INI-01");
    expect(telaDoEndereco("/entrar?voltar=/app")?.codigo).toBe("ACE-01");
    expect(telaDoEndereco("/app/marca")?.codigo).toBe("MAR-01"); // rota fixa ganha da loja
    expect(telaDoEndereco("/atelie-da-ana")?.codigo).toBe("LOJ-01");
    expect(telaDoEndereco("/atelie-da-ana/p/12")?.codigo).toBe("LOJ-02");
    expect(telaDoEndereco("/atelie-da-ana/sacola")?.codigo).toBe("LOJ-03");
    expect(telaDoEndereco("/atelie-da-ana/finalizar")?.codigo).toBe("LOJ-04");
    expect(telaDoEndereco(`/atelie-da-ana/pedido/${"x".repeat(43)}`)?.codigo).toBe("LOJ-05");
    expect(telaDoEndereco("/atelie-da-ana/privacidade")?.codigo).toBe("LOJ-06");
    expect(telaDoEndereco("/privacidade")?.codigo).toBe("SIT-03"); // a do Ordem+, não uma loja
    expect(telaDoEndereco("/termos")?.codigo).toBe("SIT-02");
    expect(telaDoEndereco("/a/b/c/d")).toBeNull();
  });
  it("texto do suporte só com identificadores técnicos", () => {
    const t = informacoesSuporte({ tela: telaDoEndereco("/app"), versao: "abc1234", empresa: "atelie-a", quando: new Date(0), erro: "E7K2" });
    expect(t).toContain(`Tela: ${codigoCompleto(TELAS.find((x) => x.rota === "/app")!)}`);
    expect(t).toContain("Código do erro: E7K2");
    expect(t).not.toMatch(/@|senha|token/i);
  });
});
