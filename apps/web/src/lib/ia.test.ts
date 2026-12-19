import { describe, expect, it } from "vitest";

import { type Esquemas, ErroApi } from "./api";
import { aplicarRascunho, erroDaFoto, fotosAcabaram, juntarEscolhas, medidaReduzida, norm, type Rascunho, textoUsoIa } from "./ia";

type Atributo = Esquemas["AttributeOut"];

const valor = (id: string, value: string, position = 0) => ({ id, value, position, swatch: null });
const ATRIBUTOS: Atributo[] = [
  { id: "cor", name: "Cor", values: [valor("azul", "Azul-marinho"), valor("preto", "Preto", 1)] },
  { id: "tam", name: "Tamanho", values: [valor("p", "P"), valor("m", "M", 1)] },
] as Atributo[];

function rascunho(attributes: Rascunho["attributes"]): Rascunho {
  return {
    name: "Vestido",
    description: "",
    unit: "un",
    attributes,
    notes: [],
    usage: { kind: "foto_produto", used: 1, max: 30, available: true },
  } as Rascunho;
}

describe("rascunho da IA na grade da empresa", () => {
  it("marca o que a grade tem e separa o que falta", () => {
    const r = rascunho([
      { name: "Cor", attribute_id: "cor", values: ["azul-marinho", "Rosa", "rosa"] },
      { name: "tamanho", attribute_id: null, values: ["P", "GG"] },
      { name: "Estampa", attribute_id: null, values: ["Floral"] },
    ]);
    expect(aplicarRascunho(r, ATRIBUTOS)).toEqual({
      escolhidos: { cor: ["azul"], tam: ["p"] },
      foraDaGrade: [
        { attribute_id: "cor", nome: "Cor", valores: ["Rosa"] },
        { attribute_id: "tam", nome: "Tamanho", valores: ["GG"] },
        { attribute_id: null, nome: "Estampa", valores: ["Floral"] },
      ],
    });
  });

  it("sem atributos sugeridos, nada marcado", () => {
    expect(aplicarRascunho(rascunho([]), ATRIBUTOS)).toEqual({ escolhidos: {}, foraDaGrade: [] });
  });

  it("junta com o que a pessoa já marcou, sem repetir", () => {
    expect(juntarEscolhas({ cor: ["preto"], tam: ["m"] }, { cor: ["azul", "preto"] })).toEqual({ cor: ["preto", "azul"], tam: ["m"] });
  });

  it("compara nomes sem acento, maiúsculas e espaços", () => {
    expect(norm("  Calçados   Femininos ")).toBe(norm("CALCADOS femininos"));
  });
});

describe("uso da IA no mês", () => {
  it("texto e fim das fotos", () => {
    expect(textoUsoIa({ kind: "foto_produto", used: 3, max: 30, available: true })).toBe("3 fotos de 30 neste mês");
    expect(textoUsoIa({ kind: "foto_produto", used: 1, max: null, available: true })).toBe("1 foto neste mês");
    expect(fotosAcabaram({ kind: "foto_produto", used: 30, max: 30, available: true })).toBe(true);
    expect(fotosAcabaram({ kind: "foto_produto", used: 29, max: 30, available: true })).toBe(false);
    expect(fotosAcabaram({ kind: "foto_produto", used: 900, max: null, available: true })).toBe(false);
  });
});

describe("foto reduzida antes de enviar", () => {
  it("reduz o lado maior para 1568 sem distorcer", () => {
    expect(medidaReduzida(4000, 3000)).toEqual({ largura: 1568, altura: 1176 });
    expect(medidaReduzida(3000, 4000)).toEqual({ largura: 1176, altura: 1568 });
  });
  it("não aumenta foto pequena", () => {
    expect(medidaReduzida(800, 600)).toEqual({ largura: 800, altura: 600 });
  });
});

describe("erros da foto", () => {
  it("limite do plano e cobrança mostram o caminho do plano", () => {
    expect(erroDaFoto(new ErroApi(402, "limite_do_plano", "Seu plano permite até 30.", null)).plano).toBe(true);
    expect(erroDaFoto(new ErroApi(402, "assinatura_bloqueada", "Em atraso.", null)).plano).toBe(true);
    expect(erroDaFoto(new ErroApi(503, "ia_indisponivel", "Indisponível.", null)).plano).toBe(false);
  });
  it("foto sem produto traz os avisos da IA", () => {
    const e = new ErroApi(422, "ia_sem_resultado", "Não reconheci.", null, { avisos: ["Paisagem", 3, "Escura", "a", "b"] });
    expect(erroDaFoto(e)).toEqual({ texto: "Não reconheci.", plano: false, avisos: ["Paisagem", "Escura", "a"] });
  });
  it("erro que não é da API usa a mensagem padrão", () => {
    expect(erroDaFoto(new Error("x")).texto).toMatch(/Tente de novo/);
  });
});
